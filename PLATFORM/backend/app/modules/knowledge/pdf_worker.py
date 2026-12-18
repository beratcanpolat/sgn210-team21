"""Resource-bounded PDF text/OCR worker. Invoked as a child process by the API."""
import json
import os
import sys


def _limits() -> None:
    if os.name != "nt":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (45, 45))
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))


def _native_text(page) -> str:
    text = page.get_text("text", sort=False) or ""
    if len(text.strip()) < 30 or len(text) > 500_000 or page.rotation:
        return text

    # Promote a detached heading only. Sorting every line can interleave
    # columns, drawing labels, numbered instructions and safety warnings.
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if len(blocks) < 2:
        return text
    top = min(blocks, key=lambda b: b[1])
    heading = top[4]
    if (
        top is blocks[0] or top[3] > page.rect.height * 0.25
        or len(heading.strip().splitlines()) != 1 or not any(c.isalpha() for c in heading)
        or len(heading) > 120 or text.count(heading) != 1
    ):
        return text
    body = [b for b in blocks if b is not top]
    if any(b[1] < top[3] for b in body) or max(b[0] for b in body) >= min(b[2] for b in body):
        return text
    before, _, after = text.partition(heading)
    if not before.endswith("\n") or not heading.endswith("\n"):
        return text
    return heading + before + after


_TROUBLESHOOTING_HEADERS = ("No.", "Description of the problem", "Possible causes")


def _valid_troubleshooting(grid) -> bool:
    return (
        len(grid) == 11
        and tuple(" ".join(cell.split()) for cell in grid[0]) == _TROUBLESHOOTING_HEADERS
        and all(len(row) == 3 and row[0].strip() == str(i) and row[1].strip() and row[2].strip()
                for i, row in enumerate(grid[1:], 1))
    )


def _troubleshooting_grid(page):
    # Ignore short illustration strokes and off-page paths. The filled header
    # rectangle supplies the top boundary missing from the stroked grid.
    width, height = page.rect.width, page.rect.height
    xs, ys = set(), set()
    for path in page.get_cdrawings():
        for item in path["items"]:
            if item[0] == "re":
                x0, y0, x1, y1 = item[1]
                if x1 - x0 > 0.8 * width and 0 <= y0 < y1 <= height:
                    ys.add(round(y0, 3))
            elif item[0] == "l":
                (x0, y0), (x1, y1) = item[1:3]
                if not (0 <= min(x0, x1) <= max(x0, x1) <= width
                        and 0 <= min(y0, y1) <= max(y0, y1) <= height):
                    continue
                if abs(x1 - x0) < 0.01 and abs(y1 - y0) > 0.75 * height:
                    xs.add(round(x0, 3))
                if abs(y1 - y0) < 0.01 and abs(x1 - x0) > 0.8 * width:
                    ys.add(round(y0, 3))
    if len(xs) != 4 or len(ys) != 12:
        return []
    tables = page.find_tables(
        clip=(min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1),
        vertical_strategy="explicit", horizontal_strategy="explicit",
        vertical_lines=sorted(xs), horizontal_lines=sorted(ys),
    ).tables
    return tables if len(tables) == 1 else []


def _extract_tables(page, native_text, flags):
    def cells(table):
        return [[str(value or "") for value in row] for row in (table.extract() or [])]

    text = " ".join(native_text.split())
    troubleshooting = "5.4 Troubleshooting" in text and all(h in text for h in _TROUBLESHOOTING_HEADERS)
    grids = [cells(table) for table in page.find_tables().tables]
    if troubleshooting:
        if len(grids) != 1 or not _valid_troubleshooting(grids[0]):
            grids = [cells(table) for table in _troubleshooting_grid(page)]
        if len(grids) != 1 or not _valid_troubleshooting(grids[0]):
            flags.append("table_detection_needs_review:troubleshooting_structure")
            return []

    tables = []
    for i, grid in enumerate(grids, 1):
        if not grid:
            continue
        if len(grid) < 2 or not any(c.strip() for c in grid[0]) or any(len(r) != len(grid[0]) for r in grid):
            flags.append(f"table_detection_needs_review:structure_{i}")
        tables.append({"table_number": i, "title": f"Detected table {i}", "headers": grid[0], "rows": grid[1:]})
    return tables


def extract(path: str, language: str) -> dict:
    import fitz
    import pytesseract
    from PIL import Image

    document = fitz.open(path)
    if document.is_encrypted or document.page_count < 1 or document.page_count > 1000:
        raise ValueError("PDF is encrypted, empty, or exceeds the page limit")
    pages = []
    total_chars = 0
    lang = "tur" if language == "tr" else "eng"
    for index, page in enumerate(document, start=1):
        native_text = _native_text(page)
        if len(native_text) > 500_000:
            raise ValueError(f"PDF page {index} exceeds the extracted-text limit")
        total_chars += len(native_text)
        if total_chars > 20_000_000:
            raise ValueError("PDF exceeds the total extracted-text limit")
        ocr_text = None
        confidence = None
        ocr_state = "not_required" if len(native_text.strip()) >= 30 else "needs_review"
        flags = []
        if ocr_state == "needs_review":
            try:
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                if pixmap.width * pixmap.height > 25_000_000:
                    flags.append("ocr_render_pixel_limit")
                else:
                    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                    data = pytesseract.image_to_data(
                        image, lang=lang, output_type=pytesseract.Output.DICT, timeout=12
                    )
                    words = [word for word in data["text"] if word.strip()]
                    ocr_text = " ".join(words) if words else ""
                    scores = [float(value) for value, word in zip(data["conf"], data["text"]) if word.strip() and float(value) >= 0]
                    confidence = sum(scores) / len(scores) if scores else None
                    ocr_state = "completed" if ocr_text else "needs_review"
                    if confidence is None or confidence < 70:
                        flags.append("low_ocr_confidence")
            except Exception as exc:
                ocr_state = "failed"
                flags.append(f"ocr_failed:{type(exc).__name__}")
        tables = []
        try:
            tables = _extract_tables(page, native_text, flags)
        except Exception as exc:
            flags.append(f"table_detection_needs_review:{type(exc).__name__}")
        pages.append({
            "physical_page_number": index,
            "native_text": native_text,
            "ocr_text": ocr_text,
            "ocr_state": ocr_state,
            "ocr_confidence": confidence,
            "review_flags": flags,
            "tables": tables,
        })
    return {
        "page_count": document.page_count,
        "pages": pages,
        "tool_manifest": {
            "pymupdf": getattr(fitz, "VersionBind", "unknown"),
            "tesseract": pytesseract.get_tesseract_version().__str__(),
            "language": lang,
            "pipeline": "sandboxed-child-resource-limited-v1",
        },
    }


if __name__ == "__main__":
    _limits()
    try:
        payload = extract(sys.argv[1], sys.argv[2])
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    except Exception as error:
        sys.stderr.write(f"PDF extraction failed: {type(error).__name__}\n")
        raise SystemExit(2)

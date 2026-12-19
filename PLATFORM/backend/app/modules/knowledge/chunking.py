"""Deterministic, source-linked previews built from reviewed pages and rows."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
import re
import unicodedata

from app.modules.identity.errors import APIError

MAX_CHARS = 2400


@dataclass(frozen=True)
class Preview:
    page_id: object
    locator: str
    text: str
    row_id: object = None
    title: str = ""


def _check(ok):
    if not ok:
        raise APIError("knowledge_gates_incomplete", 409)


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _without_complete_table(source, cells):
    # PDF text may put row numbers and headers after their cells. Only remove
    # whole lines when all table words, including repetitions, were accounted for.
    remaining = Counter(_key(" ".join(cells)).split())
    if not remaining:
        return source
    kept = []
    for line in source.splitlines(keepends=True):
        words = Counter(_key(line).split())
        if words and all(count <= remaining[word] for word, count in words.items()):
            remaining.subtract(words)
        else:
            kept.append(line)
    return source if any(remaining.values()) else "".join(kept)


def _split(text):
    start = 0
    while len(text) - start > MAX_CHARS:
        end = start + MAX_CHARS
        cut = max(text.rfind(c, start + MAX_CHARS // 2, end) for c in (" ", "\n", "\t"))
        end = cut + 1 if cut >= 0 else end
        yield text[start:end]
        start = end
    if text[start:]:
        yield text[start:]


def previews(pages, rows, page_count):
    _check([p.physical_page_number for p in pages] == list(range(1, page_count + 1)))
    by_page = defaultdict(list)
    for row, table in rows:
        by_page[table.document_page_id].append((row, table))
    result = []
    for page in pages:
        _check(page.review_status == "approved")
        native_clean = (page.native_text or "").strip()
        ocr = bool((page.ocr_text or "").strip()) and len(native_clean) < 30
        source = (page.ocr_text if ocr else page.native_text) or ""
        if source:
            _check(_digest(source) == (page.ocr_text_sha256 if ocr else page.native_text_sha256))
        base = f"physical-page:{page.physical_page_number}"
        structured = []
        covered = set()
        table_cells = {}
        for row, table in by_page.pop(page.id, []):
            headers = table.column_headers
            _check(row.review_status == table.review_status == "approved")
            _check(len(headers) == len(row.cells) > 0 and any(c.strip() for c in row.cells))
            _check(_digest(row.source_text) == row.content_sha256 and
                   json.loads(row.source_text) == {"headers": headers, "cells": row.cells})
            lines = [f"{h}: {c}" for h, c in zip(headers, row.cells)]
            text = "\n".join(lines)
            _check(len(text) <= MAX_CHARS)
            locator = f"{base};table:{table.table_number};row:{row.row_number}"
            structured.append(Preview(page.id, locator, text, row.id, table.title))
            table_cells.setdefault(table.table_number, list(headers)).extend(row.cells)
            # Never discard a partial match or a single shared word.
            for group in (headers, row.cells):
                if len(group) >= 2:
                    covered.add(_key(" ".join(group)))
        for cells in table_cells.values():
            source = _without_complete_table(source, cells)
        seen = set()
        locator = base + (";ocr" if ocr else "")
        for paragraph in re.split(r"\r?\n[ \t]*\r?\n", source):
            paragraph = "\n".join(line for line in paragraph.split("\n") if _key(line) not in covered).strip()
            key = _key(paragraph)
            if not key or key in covered or paragraph in seen:
                continue
            seen.add(paragraph)
            result.extend(Preview(page.id, locator, part) for part in _split(paragraph) if part.strip())
        result.extend(structured)
    _check(result and not by_page)
    return result

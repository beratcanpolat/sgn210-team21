import hashlib
from types import SimpleNamespace
from uuid import uuid4

from app.modules.knowledge.chunking import previews


def _sha(text: str | None) -> str | None:
    if text is None:
        return None
    return hashlib.sha256(text.encode()).hexdigest()


def _page(num: int, native_text: str | None, ocr_text: str | None = None):
    return SimpleNamespace(
        id=uuid4(),
        physical_page_number=num,
        review_status="approved",
        native_text=native_text,
        native_text_sha256=_sha(native_text),
        ocr_text=ocr_text,
        ocr_text_sha256=_sha(ocr_text),
    )


def test_sparse_native_page_uses_ocr_text_for_chunks():
    ocr_body = "First layer troubleshooting: check bed leveling and keep 0.1 mm nozzle gap."
    page = _page(1, native_text="15", ocr_text=ocr_body)
    result = previews([page], [], page_count=1)
    assert len(result) == 1
    assert result[0].text == ocr_body
    assert result[0].locator == "physical-page:1;ocr"


def test_full_native_page_keeps_native_text():
    native_body = "Creality Ender-3 V3 SE user manual: verify filament diameter is 1.75 mm before printing."
    page = _page(1, native_text=native_body, ocr_text=None)
    result = previews([page], [], page_count=1)
    assert len(result) == 1
    assert result[0].text == native_body
    assert result[0].locator == "physical-page:1"


def test_empty_native_page_uses_ocr_text():
    ocr_body = "Scanned manual page content describing nozzle cleaning steps."
    page = _page(1, native_text="", ocr_text=ocr_body)
    result = previews([page], [], page_count=1)
    assert len(result) == 1
    assert result[0].text == ocr_body
    assert result[0].locator == "physical-page:1;ocr"

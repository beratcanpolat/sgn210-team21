"""Private, network-isolated PDF processing service; intentionally has no DB credentials."""
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

MAX_BYTES = int(os.getenv("KNOWLEDGE_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
_worker_lock = threading.BoundedSemaphore(1)
app = FastAPI(title="Private PDF extraction worker", docs_url=None, redoc_url=None, openapi_url=None)


def _bounded_extract(path: Path, language: str) -> dict:
    environment = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": "/srv"}
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().with_name("pdf_worker.py")), str(path), language],
            capture_output=True, text=True, timeout=90, check=False, env=environment,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=422, detail="PDF processing time limit exceeded") from None
    if result.returncode != 0 or len(result.stdout) > 64 * 1024 * 1024:
        safe_reason = result.stderr.strip().replace("\n", " ")[:160] or "worker output limit exceeded"
        raise HTTPException(status_code=422, detail=safe_reason)
    output = result.stdout.lstrip()
    worker_warnings = []
    if output.lower().startswith("warning:"):
        object_start = output.find("{")
        if object_start >= 0:
            worker_warnings.append(output[:object_start].strip()[:500])
            output = output[object_start:]
    try:
        payload = json.loads(output)
        if worker_warnings:
            payload.setdefault("tool_manifest", {})["worker_warnings"] = worker_warnings
        return payload
    except json.JSONDecodeError as error:
        prefix = output.encode("utf-8", errors="replace")[:12].hex()
        raise HTTPException(status_code=422, detail=f"Invalid worker output (position={error.pos}, prefix_hex={prefix})") from None


@app.get("/health")
def health():
    return {"status": "ready"}


@app.post("/extract")
async def extract_pdf(request: Request, language: str = "en"):
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/pdf":
        raise HTTPException(status_code=415, detail="Unsupported media type")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds configured limit")
    if not _worker_lock.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="PDF worker is busy")
    data = bytearray()
    path = None
    try:
        async for block in request.stream():
            data.extend(block)
            if len(data) > MAX_BYTES:
                raise HTTPException(status_code=413, detail="PDF exceeds configured limit")
        if len(data) < 8 or b"%PDF-" not in data[:1024]:
            raise HTTPException(status_code=415, detail="Invalid PDF signature")
        with tempfile.NamedTemporaryFile(prefix="pdf-", suffix=".pdf", dir="/tmp", delete=False) as stream:
            path = Path(stream.name)
            stream.write(data)
        from starlette.concurrency import run_in_threadpool
        result = await run_in_threadpool(_bounded_extract, path, language if language in {"en", "tr"} else "en")
        return result
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=422, detail=f"PDF extraction failed: {type(error).__name__}") from None
    finally:
        if path:
            path.unlink(missing_ok=True)
        data.clear()
        _worker_lock.release()

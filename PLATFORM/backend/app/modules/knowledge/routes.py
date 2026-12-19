import uuid
import hashlib
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import insert, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as DbSession
import httpx

from app.db import get_db
from app.models import (
    DocumentChunk, DocumentChunkPage, DocumentChunkTableRow, DocumentExtractionArtifact,
    DocumentPage, DocumentReviewItem, DocumentTable, DocumentTableRow, DocumentVersion,
    KnowledgeDocument,
)
from app.modules.identity.dependencies import AuthContext
from app.modules.identity.errors import APIError
from app.modules.identity.support import audit
from .dependencies import require_knowledge_roles
from .chunking import previews
from .schemas import ApprovalDecisionInput, ReviewDecisionInput, WithdrawalInput


router = APIRouter(prefix="/api/v1/admin", tags=["knowledge-administration"])
logger = logging.getLogger("platform.knowledge")
MAX_UPLOAD_BYTES = int(os.getenv("KNOWLEDGE_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
STORAGE_ROOT = Path(os.getenv("KNOWLEDGE_STORAGE_ROOT", "/tmp/platform-knowledge-quarantine")).resolve()

APPROVAL_ROLES = {
    "license_use": "knowledge_license_reviewer",
    "safety": "knowledge_safety_reviewer",
    "security_privacy": "knowledge_security_approver",
    "publication": "knowledge_publication_approver",
}


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _audit_read(db: DbSession, request: Request, auth: AuthContext, version_id: uuid.UUID | None, artifact: str) -> None:
    audit(db, request, actor_user_id=auth.user.id, action="knowledge_artifact_read", resource_type="document_version", resource_id=version_id, outcome="success", metadata={"artifact": artifact})
    db.commit()


def _chunk_preview_gates_pass(version: DocumentVersion, unresolved_review_item: bool) -> bool:
    return (
        version.publication_status == "quarantined"
        and version.processing_status == "extracted"
        and version.transcription_review_status == "approved"
        and version.license_use_status == "approved_for_internal_use"
        and version.safety_approval_status == "approved"
        and version.security_privacy_approval_status == "approved"
        and not unresolved_review_item
    )


def _storage_path(storage_key: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}\.pdf", storage_key):
        raise APIError("resource_not_found", 404)
    root = STORAGE_ROOT.resolve()
    candidate = (root / storage_key).resolve()
    if candidate.parent != root:
        raise APIError("resource_not_found", 404)
    return candidate


def _has_blob_table(db: DbSession) -> bool:
    return bool(db.execute(text("SELECT to_regclass('public.document_source_blobs')")).scalar())


def _store_pdf_blob(db: DbSession, version_id: uuid.UUID, pdf_bytes: bytes, source_hash: str) -> None:
    if not _has_blob_table(db):
        return
    db.execute(
        text(
            "INSERT INTO document_source_blobs (document_version_id, content, content_sha256) "
            "VALUES (:vid, :content, :sha) ON CONFLICT (document_version_id) DO NOTHING"
        ),
        {"vid": version_id, "content": pdf_bytes, "sha": source_hash},
    )


def _source_pdf_available(db: DbSession, version: DocumentVersion) -> bool:
    try:
        path = _storage_path(version.storage_key or "")
    except APIError:
        return False
    if path.is_file() and path.stat().st_size == version.byte_size:
        return True
    if not _has_blob_table(db):
        return False
    row = db.execute(
        text("SELECT content_sha256 FROM document_source_blobs WHERE document_version_id = :vid"),
        {"vid": version.id},
    ).scalar_one_or_none()
    return row == version.source_sha256


def _resolve_source_pdf(db: DbSession, version: DocumentVersion) -> Path:
    path = _storage_path(version.storage_key or "")
    if path.is_file() and path.stat().st_size == version.byte_size and _sha256(path.read_bytes()) == version.source_sha256:
        return path
    if _has_blob_table(db):
        blob = db.execute(
            text("SELECT content FROM document_source_blobs WHERE document_version_id = :vid"),
            {"vid": version.id},
        ).scalar_one_or_none()
        if blob is not None:
            raw = bytes(blob)
            if len(raw) == version.byte_size and _sha256(raw) == version.source_sha256:
                STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
                return path
    raise APIError("knowledge_source_integrity_failed", 409)


def _run_pdf_worker(path: Path, language: str) -> dict:
    # The sidecar has no database/provider secrets, no internet route and a
    # read-only filesystem; only this API can reach its internal network.
    worker_url = os.getenv("KNOWLEDGE_WORKER_URL", "http://document-worker:8090")
    try:
        with path.open("rb") as source:
            response = httpx.post(
                f"{worker_url}/extract", params={"language": language},
                content=source, headers={"Content-Type": "application/pdf"}, timeout=100,
            )
    except httpx.HTTPError:
        raise APIError("knowledge_extraction_failed", 422) from None
    if response.status_code != 200 or len(response.content) > 64 * 1024 * 1024:
        logger.warning("Isolated PDF worker rejected extraction (status=%s)", response.status_code)
        raise APIError("knowledge_extraction_failed", 422)
    try:
        return response.json()
    except (ValueError, TypeError):
        raise APIError("knowledge_extraction_failed", 422) from None


def _execute_guarded_operation(
    db: DbSession,
    request: Request,
    auth: AuthContext,
    statement: str,
    parameters: dict,
    *,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID,
):
    try:
        return db.execute(text(statement), parameters)
    except DBAPIError as exc:
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate not in {"40001", "42501", "55000", "22023"}:
            raise
        db.rollback()
        audit(
            db,
            request,
            actor_user_id=auth.user.id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome="denied",
            metadata={"database_error_state": sqlstate},
        )
        db.commit()
        raise APIError("access_denied" if sqlstate == "42501" else "knowledge_version_not_reviewable", 403 if sqlstate == "42501" else 409) from None


@router.get("/knowledge-documents")
def list_knowledge_documents(
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    rows = db.execute(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()).limit(200)).scalars().all()
    _audit_read(db, request, auth, None, "document_registry")
    return {"data": [{"id": str(row.id), "title": row.title, "manufacturer": row.manufacturer, "model": row.printer_model_code, "status": row.status, "created_at": row.created_at.isoformat()} for row in rows]}


@router.get("/knowledge-documents/{document_id}")
def get_knowledge_document(
    document_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    document = db.get(KnowledgeDocument, document_id)
    if document is None:
        raise APIError("resource_not_found", 404)
    versions = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == document_id).order_by(DocumentVersion.created_at.desc())).scalars().all()
    _audit_read(db, request, auth, versions[0].id if versions else None, "document_versions")
    return {"data": {"id": str(document.id), "title": document.title, "manufacturer": document.manufacturer, "model": document.printer_model_code, "versions": [{
        "id": str(version.id), "source_sha256": version.source_sha256, "byte_size": version.byte_size,
        "page_count": version.page_count, "processing_status": version.processing_status,
        "publication_status": version.publication_status, "transcription_review_status": version.transcription_review_status,
        "license_use_status": version.license_use_status, "safety_approval_status": version.safety_approval_status,
        "security_privacy_approval_status": version.security_privacy_approval_status,
        "publication_approval_status": version.publication_approval_status,
        "release_manifest_sha256": version.release_manifest_sha256,
        "source_pdf_available": _source_pdf_available(db, version),
    } for version in versions]}}


@router.post("/knowledge-documents/upload", status_code=201)
async def upload_knowledge_document(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=240),
    manufacturer: str = Form("Creality", min_length=1, max_length=160),
    document_language: str = Form("en", pattern="^(en|tr)$"),
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:manage", "admin")),
):
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES + 1024 * 1024:
        raise APIError("knowledge_pdf_too_large", 413)
    if file.content_type != "application/pdf":
        raise APIError("knowledge_pdf_mime_invalid", 415)
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    stored_path: Path | None = None
    digest = hashlib.sha256()
    size = 0
    prefix = b""
    try:
        with tempfile.NamedTemporaryFile(prefix="upload-", suffix=".part", dir=STORAGE_ROOT, delete=False) as handle:
            temp_path = Path(handle.name)
            while block := await file.read(1024 * 1024):
                size += len(block)
                if size > MAX_UPLOAD_BYTES:
                    raise APIError("knowledge_pdf_too_large", 413)
                if len(prefix) < 1024:
                    prefix += block[: 1024 - len(prefix)]
                digest.update(block)
                handle.write(block)
        if size < 8 or b"%PDF-" not in prefix:
            raise APIError("knowledge_pdf_signature_invalid", 415)
        source_hash = digest.hexdigest()
        duplicate = db.execute(select(DocumentVersion.id).where(DocumentVersion.source_sha256 == source_hash)).scalar_one_or_none()
        if duplicate:
            raise APIError("knowledge_duplicate_source", 409)
        key = f"{source_hash}.pdf"
        final_path = _storage_path(key)
        try:
            os.link(temp_path, final_path)
        except FileExistsError:
            raise APIError("knowledge_duplicate_source", 409)
        stored_path = final_path
        temp_path.unlink(missing_ok=True)
        temp_path = None
        document_id = db.execute(insert(KnowledgeDocument).values(
            title=title.strip(), manufacturer=manufacturer.strip(), printer_model_code="ender-3-v3-se",
            document_type="manufacturer_manual", original_language=document_language,
            source_classification="manufacturer", created_by=auth.user.id,
        ).returning(KnowledgeDocument.id)).scalar_one()
        version_id = db.execute(insert(DocumentVersion).values(
            document_id=document_id, version_label=f"sha256-{source_hash[:12]}",
            storage_key=key, source_sha256=source_hash, byte_size=size,
            document_language=document_language, page_count=0, created_by=auth.user.id,
        ).returning(DocumentVersion.id)).scalar_one()
        version = db.get(DocumentVersion, version_id)
        _store_pdf_blob(db, version_id, final_path.read_bytes(), source_hash)
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_source_quarantined", resource_type="document_version", resource_id=version_id, outcome="success", metadata={"source_sha256": source_hash, "byte_size": size})
        db.commit()
        stored_path = None
        return {"data": {"document_id": str(document_id), "version_id": str(version_id), "source_sha256": source_hash, "byte_size": size, "publication_status": version.publication_status, "processing_status": version.processing_status}}
    except APIError:
        db.rollback()
        if temp_path:
            temp_path.unlink(missing_ok=True)
        if stored_path:
            stored_path.unlink(missing_ok=True)
        raise
    except Exception:
        db.rollback()
        if temp_path:
            temp_path.unlink(missing_ok=True)
        if stored_path:
            stored_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.post("/knowledge-versions/{version_id}/extraction-jobs", status_code=202)
def extract_knowledge_version(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:ingest", "admin")),
):
    version = db.execute(select(DocumentVersion).where(DocumentVersion.id == version_id).with_for_update()).scalar_one_or_none()
    if version is None:
        raise APIError("resource_not_found", 404)
    if version.publication_status != "quarantined" or version.processing_status not in {"not_started", "failed"}:
        raise APIError("knowledge_version_not_extractable", 409)
    path = _resolve_source_pdf(db, version)
    version.processing_status = "extracting"
    db.commit()
    try:
        result = _run_pdf_worker(path, version.document_language)
        if result["page_count"] != len(result["pages"]) or not result["pages"]:
            raise APIError("knowledge_extraction_failed", 422)
        next_table_number = 1
        for extracted in result["pages"]:
            native_text = extracted["native_text"]
            ocr_text = extracted["ocr_text"]
            native_hash = _sha256(native_text.encode("utf-8"))
            ocr_hash = _sha256(ocr_text.encode("utf-8")) if ocr_text is not None else None
            page = DocumentPage(
                document_version_id=version.id,
                physical_page_number=extracted["physical_page_number"],
                native_text=native_text,
                native_text_sha256=native_hash,
                ocr_text=ocr_text,
                ocr_text_sha256=ocr_hash,
                ocr_state=extracted["ocr_state"],
                ocr_confidence=extracted["ocr_confidence"],
                review_flags=extracted["review_flags"],
            )
            db.add(page)
            db.flush()
            native_artifact = DocumentExtractionArtifact(
                document_version_id=version.id, document_page_id=page.id,
                artifact_type="extraction", parser_name="PyMuPDF", parser_version=result["tool_manifest"]["pymupdf"],
                input_sha256=version.source_sha256, output_sha256=native_hash,
                warnings={"review_flags": extracted["review_flags"]}, tool_manifest=result["tool_manifest"],
            )
            db.add(native_artifact)
            page_hash = _sha256((native_text + "\0" + (ocr_text or "")).encode("utf-8"))
            db.add(DocumentReviewItem(document_version_id=version.id, document_page_id=page.id, item_type="page_transcription", content_sha256=page_hash))
            if ocr_text is not None:
                db.add(DocumentExtractionArtifact(
                    document_version_id=version.id, document_page_id=page.id,
                    artifact_type="ocr", parser_name="Tesseract", parser_version=result["tool_manifest"]["tesseract"],
                    input_sha256=version.source_sha256, output_sha256=ocr_hash,
                    warnings={"confidence": extracted["ocr_confidence"], "review_flags": extracted["review_flags"]},
                    tool_manifest=result["tool_manifest"],
                ))
                if ocr_text:
                    db.add(DocumentReviewItem(document_version_id=version.id, document_page_id=page.id, item_type="ocr_transcription", content_sha256=ocr_hash))
            for table_data in extracted["tables"]:
                table_hash = _sha256(json.dumps({"headers": table_data["headers"], "rows": table_data["rows"]}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                table = DocumentTable(
                    document_version_id=version.id, document_page_id=page.id, table_number=next_table_number,
                    title="Detected table (source title not extracted)", column_headers=table_data["headers"], content_sha256=table_hash,
                )
                next_table_number += 1
                db.add(table)
                db.flush()
                db.add(DocumentReviewItem(document_version_id=version.id, document_table_id=table.id, item_type="table_structure", content_sha256=table_hash))
                for row_number, cells in enumerate(table_data["rows"], start=1):
                    row_text = json.dumps({"headers": table_data["headers"], "cells": cells}, ensure_ascii=False, separators=(",", ":"))
                    row_hash = _sha256(row_text.encode("utf-8"))
                    row = DocumentTableRow(document_table_id=table.id, document_version_id=version.id, row_number=row_number, cells=cells, source_text=row_text, content_sha256=row_hash)
                    db.add(row)
                    db.flush()
                    db.add(DocumentReviewItem(document_version_id=version.id, document_table_row_id=row.id, item_type="table_row", content_sha256=row_hash))
        version.page_count = result["page_count"]
        version.processing_status = "extracted"
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_extraction_completed", resource_type="document_version", resource_id=version.id, outcome="success", metadata={"page_count": result["page_count"], "tool_manifest": result["tool_manifest"]})
        db.commit()
        return {"data": {"version_id": str(version.id), "page_count": result["page_count"], "processing_status": "extracted", "review_status": "pending_review", "ocr_pages": [page["physical_page_number"] for page in result["pages"] if page["ocr_text"] is not None]}}
    except Exception:
        db.rollback()
        current = db.get(DocumentVersion, version_id)
        if current and current.publication_status == "quarantined":
            current.processing_status = "failed"
            audit(db, request, actor_user_id=auth.user.id, action="knowledge_extraction_failed", resource_type="document_version", resource_id=version_id, outcome="failed", metadata={"reason": "worker_or_persistence_error"})
            db.commit()
        raise


@router.get("/knowledge-versions/{version_id}/source.pdf")
def get_quarantined_pdf(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    version = db.get(DocumentVersion, version_id)
    if not version:
        raise APIError("resource_not_found", 404)
    path = _resolve_source_pdf(db, version)
    _audit_read(db, request, auth, version_id, "source_pdf")
    return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.get("/knowledge-versions/{version_id}/pages")
def list_version_pages(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    pages = db.execute(select(DocumentPage).where(DocumentPage.document_version_id == version_id).order_by(DocumentPage.physical_page_number)).scalars().all()
    _audit_read(db, request, auth, version_id, "extracted_pages")
    return {"data": [{"id": str(page.id), "physical_page_number": page.physical_page_number, "printed_page_label": page.printed_page_label, "native_text": page.native_text, "ocr_text": page.ocr_text, "ocr_state": page.ocr_state, "ocr_confidence": page.ocr_confidence, "review_flags": page.review_flags, "review_status": page.review_status} for page in pages]}


@router.get("/knowledge-versions/{version_id}/review-items")
def list_version_review_items(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    items = db.execute(select(DocumentReviewItem).where(DocumentReviewItem.document_version_id == version_id).order_by(DocumentReviewItem.created_at, DocumentReviewItem.id)).scalars().all()
    _audit_read(db, request, auth, version_id, "review_items")
    return {"data": [{"id": str(item.id), "item_type": item.item_type, "content_sha256": item.content_sha256, "review_status": item.review_status, "document_page_id": str(item.document_page_id) if item.document_page_id else None, "document_table_id": str(item.document_table_id) if item.document_table_id else None, "document_table_row_id": str(item.document_table_row_id) if item.document_table_row_id else None, "document_chunk_id": str(item.document_chunk_id) if item.document_chunk_id else None} for item in items]}


@router.get("/knowledge-versions/{version_id}/tables")
def list_version_tables(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    tables = db.execute(select(DocumentTable).where(DocumentTable.document_version_id == version_id).order_by(DocumentTable.table_number)).scalars().all()
    result = []
    for table in tables:
        table_item = db.execute(select(DocumentReviewItem).where(DocumentReviewItem.document_table_id == table.id)).scalar_one_or_none()
        rows = db.execute(select(DocumentTableRow).where(DocumentTableRow.document_table_id == table.id).order_by(DocumentTableRow.row_number)).scalars().all()
        row_data = []
        for row in rows:
            item = db.execute(select(DocumentReviewItem).where(DocumentReviewItem.document_table_row_id == row.id)).scalar_one_or_none()
            row_data.append({"id": str(row.id), "row_number": row.row_number, "cells": row.cells, "source_text": row.source_text, "content_sha256": row.content_sha256, "review_status": row.review_status, "review_item_id": str(item.id) if item else None})
        result.append({"id": str(table.id), "page_id": str(table.document_page_id), "table_number": table.table_number, "title": table.title, "headers": table.column_headers, "review_status": table.review_status, "review_item_id": str(table_item.id) if table_item else None, "rows": row_data})
    _audit_read(db, request, auth, version_id, "tables_and_rows")
    return {"data": result}


@router.post("/knowledge-versions/{version_id}/chunk-previews", status_code=201)
def create_chunk_preview(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    version = db.execute(select(DocumentVersion).where(DocumentVersion.id == version_id).with_for_update()).scalar_one_or_none()
    if version is None:
        raise APIError("resource_not_found", 404)
    unresolved = db.execute(select(DocumentReviewItem.id).where(
        DocumentReviewItem.document_version_id == version_id,
        DocumentReviewItem.review_status != "approved",
    ).limit(1)).scalar_one_or_none()
    if version.publication_status != "quarantined" or version.processing_status != "extracted":
        raise APIError("knowledge_version_not_reviewable", 409)
    if not _chunk_preview_gates_pass(version, unresolved is not None):
        raise APIError("knowledge_gates_incomplete", 409)
    existing = db.execute(select(DocumentChunk).where(DocumentChunk.document_version_id == version_id).order_by(DocumentChunk.sequence_number)).scalars().all()
    if existing:
        return {"data": {"version_id": str(version_id), "chunk_count": len(existing), "status": "pending_review", "idempotent": True}}

    pages = db.execute(select(DocumentPage).where(DocumentPage.document_version_id == version_id).order_by(DocumentPage.physical_page_number)).scalars().all()
    rows = db.execute(
        select(DocumentTableRow, DocumentTable)
        .join(DocumentTable, DocumentTable.id == DocumentTableRow.document_table_id)
        .where(DocumentTableRow.document_version_id == version_id)
        .order_by(DocumentTable.table_number, DocumentTableRow.row_number)
    ).all()
    planned = previews(pages, rows, version.page_count)
    for sequence, part in enumerate(planned, 1):
        digest = _sha256(part.text.encode("utf-8"))
        chunk = DocumentChunk(document_version_id=version_id, sequence_number=sequence,
                              chunk_type="table_row" if part.row_id else "paragraph",
                              section_path=[part.title] if part.title else [],
                              source_text=part.text, content_sha256=digest)
        db.add(chunk)
        db.flush()
        db.add(DocumentChunkPage(chunk_id=chunk.id, document_version_id=version_id,
                                 document_page_id=part.page_id, source_order=1, source_locator=part.locator))
        if part.row_id:
            db.add(DocumentChunkTableRow(chunk_id=chunk.id, document_version_id=version_id,
                                         document_table_row_id=part.row_id))
        db.add(DocumentReviewItem(document_version_id=version_id, document_chunk_id=chunk.id,
                                  item_type="chunk", content_sha256=digest))
    chunk_count = len(planned)
    audit(db, request, actor_user_id=auth.user.id, action="knowledge_chunk_preview_created", resource_type="document_version", resource_id=version_id, outcome="success", metadata={"chunk_count": chunk_count})
    db.commit()
    return {"data": {"version_id": str(version_id), "chunk_count": chunk_count, "status": "pending_review", "idempotent": False}}


@router.get("/knowledge-versions/{version_id}/chunk-previews")
def list_chunk_previews(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer", "admin")),
):
    chunks = db.execute(select(DocumentChunk).where(DocumentChunk.document_version_id == version_id).order_by(DocumentChunk.sequence_number)).scalars().all()
    data = []
    for chunk in chunks:
        links = db.execute(select(DocumentChunkPage, DocumentPage).join(DocumentPage, DocumentPage.id == DocumentChunkPage.document_page_id).where(DocumentChunkPage.chunk_id == chunk.id).order_by(DocumentChunkPage.source_order)).all()
        review = db.execute(select(DocumentReviewItem).where(DocumentReviewItem.document_chunk_id == chunk.id)).scalar_one_or_none()
        data.append({
            "id": str(chunk.id), "sequence_number": chunk.sequence_number, "chunk_type": chunk.chunk_type,
            "source_text": chunk.source_text, "content_sha256": chunk.content_sha256,
            "review_status": chunk.review_status, "review_item_id": str(review.id) if review else None,
            "source_pages": [{"physical_page_number": page.physical_page_number, "printed_page_label": page.printed_page_label,
                              "source_locator": link.source_locator, "native_text": page.native_text,
                              "ocr_text": page.ocr_text if (link.source_locator or "").endswith(";ocr") else None}
                             for link, page in links],
        })
    _audit_read(db, request, auth, version_id, "chunk_previews")
    return {"data": data}


@router.post("/knowledge-review-items/{item_id}/decisions", status_code=201)
def record_review_decision(
    item_id: uuid.UUID,
    body: ReviewDecisionInput,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:review", "knowledge_reviewer")),
):
    # The guarded function locks the item and rechecks its hash. Runtime has no UPDATE here.
    item = db.get(DocumentReviewItem, item_id)
    if item is None:
        raise APIError("resource_not_found", 404)
    version = db.get(DocumentVersion, item.document_version_id, with_for_update=True)
    if version is None or version.created_by == auth.user.id:
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_review_decision_failed",
              resource_type="document_review_item", resource_id=item_id, outcome="denied",
              metadata={"reason": "self_review_forbidden"})
        db.commit()
        raise APIError("access_denied", 403)
    if item.content_sha256 != body.content_sha256:
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_review_decision_failed", resource_type="document_review_item", resource_id=item_id, outcome="denied", metadata={"reason": "content_hash_mismatch"})
        db.commit()
        raise APIError("knowledge_hash_stale", 409)
    result = _execute_guarded_operation(
        db, request, auth,
        "SELECT record_knowledge_review_decision(:item_id, :actor_id, :decision, :content_hash, :rationale, :checklist, :request_id)",
        {
            "item_id": item_id,
            "actor_id": auth.user.id,
            "decision": body.decision,
            "content_hash": body.content_sha256,
            "rationale": body.rationale,
            "checklist": body.checklist_version,
            "request_id": getattr(request.state, "request_id", None),
        },
        action="knowledge_review_decision_failed",
        resource_type="document_review_item",
        resource_id=item_id,
    )
    decision_id = result.scalar_one()
    db.commit()
    return {"data": {"decision_id": str(decision_id), "status": body.decision}}


@router.post("/knowledge-versions/{version_id}/approvals/{approval_type}", status_code=201)
def record_version_approval(
    version_id: uuid.UUID,
    approval_type: Literal["license_use", "safety", "security_privacy", "publication"],
    body: ApprovalDecisionInput,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:approve", "knowledge_license_reviewer", "knowledge_safety_reviewer", "knowledge_security_approver", "knowledge_publication_approver")),
):
    required_role = APPROVAL_ROLES[approval_type]
    if required_role not in auth.roles:
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_authorization_denied", resource_type="document_version", resource_id=version_id, outcome="denied", metadata={"approval_type": approval_type, "required_role": required_role})
        db.commit()
        raise APIError("access_denied", 403)
    version = db.execute(select(DocumentVersion).where(DocumentVersion.id == version_id).with_for_update()).scalar_one_or_none()
    if version is None:
        raise APIError("resource_not_found", 404)
    if version.publication_status != "quarantined":
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_approval_decision_failed", resource_type="document_version", resource_id=version_id, outcome="denied", metadata={"reason": "version_not_reviewable", "approval_type": approval_type})
        db.commit()
        raise APIError("knowledge_version_not_reviewable", 409)
    if body.decision == "restricted" and approval_type != "license_use":
        raise APIError("request_invalid", 422)
    if version.created_by == auth.user.id:
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_approval_decision_failed",
              resource_type="document_version", resource_id=version_id, outcome="denied",
              metadata={"reason": "self_approval_forbidden"})
        db.commit()
        raise APIError("access_denied", 403)
    subject = version.release_manifest_sha256 if approval_type == "publication" else version.source_sha256
    if not subject or body.subject_sha256 != subject:
        audit(db, request, actor_user_id=auth.user.id, action="knowledge_approval_decision_failed", resource_type="document_version", resource_id=version_id, outcome="denied", metadata={"reason": "content_hash_mismatch", "approval_type": approval_type})
        db.commit()
        raise APIError("knowledge_hash_stale", 409)
    result = _execute_guarded_operation(
        db, request, auth,
        "SELECT record_knowledge_approval(:version_id, :actor_id, :approval_type, :decision, :subject_hash, :rationale, :policy, :expires_at, :request_id)",
        {
            "version_id": version_id,
            "actor_id": auth.user.id,
            "approval_type": approval_type,
            "decision": body.decision,
            "subject_hash": body.subject_sha256,
            "rationale": body.rationale,
            "policy": body.policy_version,
            "expires_at": body.expires_at,
            "request_id": getattr(request.state, "request_id", None),
        },
        action="knowledge_approval_decision_failed",
        resource_type="document_version",
        resource_id=version_id,
    )
    decision_id = result.scalar_one()
    db.commit()
    return {"data": {"decision_id": str(decision_id), "approval_type": approval_type, "status": body.decision}}


@router.post("/knowledge-versions/{version_id}/publish")
def publish_version(
    version_id: uuid.UUID,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:publish", "knowledge_publisher")),
):
    _execute_guarded_operation(
        db, request, auth,
        "SELECT publish_knowledge_version(:version_id, :actor_id, :request_id)",
        {"version_id": version_id, "actor_id": auth.user.id, "request_id": getattr(request.state, "request_id", None)},
        action="knowledge_publish_failed",
        resource_type="document_version",
        resource_id=version_id,
    )
    db.commit()
    return {"data": {"version_id": str(version_id), "publication_status": "published"}}


@router.post("/knowledge-versions/{version_id}/withdraw")
def withdraw_version(
    version_id: uuid.UUID,
    body: WithdrawalInput,
    request: Request,
    db: DbSession = Depends(get_db),
    auth: AuthContext = Depends(require_knowledge_roles("knowledge:withdraw", "admin")),
):
    _execute_guarded_operation(
        db, request, auth,
        "SELECT withdraw_knowledge_version(:version_id, :actor_id, :reason, :request_id)",
        {"version_id": version_id, "actor_id": auth.user.id, "reason": body.reason, "request_id": getattr(request.state, "request_id", None)},
        action="knowledge_withdraw_failed",
        resource_type="document_version",
        resource_id=version_id,
    )
    db.commit()
    return {"data": {"version_id": str(version_id), "publication_status": "withdrawn"}}


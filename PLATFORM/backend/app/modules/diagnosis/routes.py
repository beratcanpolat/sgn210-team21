import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.models import DiagnosisRecord
from app.modules.identity.dependencies import AuthContext, require_csrf, get_auth_context
from app.modules.identity.rate_limit import enforce_limit
from .service import diagnose_fault, run_live_qa_checks

router = APIRouter(prefix="/api/v1/diagnoses", tags=["diagnosis"])


@router.post("")
def submit_diagnosis(body: dict, request: Request, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    fault = body.get("fault_description")
    if not isinstance(fault, str) or not fault.strip() or len(fault) > 4000:
        from app.modules.identity.errors import APIError
        raise APIError("request_invalid", 422)

    client_ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    enforce_limit(db, action="diagnosis:ip", key=client_ip, maximum=30, window_seconds=60)

    dify_user_id = (
        f"teacher-demo-{uuid.uuid4()}"
        if "teacher" in auth.roles
        else str(auth.user.id)
    )
    locale = "tr" if request.headers.get("X-User-Locale", "en").lower().startswith("tr") else "en"
    result = diagnose_fault(
        db, fault, body.get("printer_model_code"), user_id=dify_user_id, locale=locale
    )
    if "teacher" in auth.roles:
        # This is a shared account: never persist one visitor's input or show it
        # in a later visitor's history.
        return {"data": {"id": str(uuid.uuid4()), "fault_description": fault.strip(), **result, "created_at": datetime.now(timezone.utc).isoformat()}}
    row = DiagnosisRecord(user_id=auth.user.id, fault_description=fault.strip(), status=result["status"], answer=result["answer"], evidence=result["evidence"], escalation_reason=result["escalation_reason"])
    db.add(row)
    db.commit()
    return {"data": {"id": str(row.id), "fault_description": row.fault_description, **result, "created_at": row.created_at.isoformat()}}


@router.get("")
def list_diagnoses(request: Request, db: DbSession = Depends(get_db), auth: AuthContext = Depends(get_auth_context)):
    if "teacher" in auth.roles:
        return {"data": {"items": []}}
    rows = db.scalars(select(DiagnosisRecord).where(DiagnosisRecord.user_id == auth.user.id).order_by(DiagnosisRecord.created_at.desc()).limit(50)).all()
    return {"data": {"items": [{"id": str(row.id), "fault_description": row.fault_description, "status": row.status, "answer": row.answer, "evidence": row.evidence, "escalation_reason": row.escalation_reason, "created_at": row.created_at.isoformat()} for row in rows]}}


@router.delete("")
def clear_diagnoses(request: Request, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    if "teacher" in auth.roles:
        return {"data": {"deleted_count": 0}}
    res = db.execute(delete(DiagnosisRecord).where(DiagnosisRecord.user_id == auth.user.id))
    db.commit()
    return {"data": {"deleted_count": int(res.rowcount or 0)}}


@router.get("/audit")
def diagnosis_qa_audit(request: Request):
    return {"data": run_live_qa_checks(app=request.app)}




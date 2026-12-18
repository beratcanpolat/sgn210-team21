from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.modules.identity.dependencies import AuthContext, get_auth_context, require_csrf
from app.modules.identity.errors import APIError
from app.modules.identity.support import audit

ROLE_CAPABILITIES = {
    "knowledge_reviewer": {"knowledge:review"},
    "knowledge_license_reviewer": {"knowledge:approve"},
    "knowledge_safety_reviewer": {"knowledge:approve"},
    "knowledge_security_approver": {"knowledge:approve"},
    "knowledge_publication_approver": {"knowledge:approve"},
    "knowledge_publisher": {"knowledge:publish"},
    "admin": {"knowledge:manage", "knowledge:withdraw", "knowledge:review", "knowledge:ingest"},
}


def require_knowledge_roles(capability: str, *allowed_roles: str) -> Callable:
    def dependency(
        request: Request,
        db: DbSession = Depends(get_db),
        auth: AuthContext = Depends(get_auth_context),
    ) -> AuthContext:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_csrf(request, auth)
        if not any(role in auth.roles and capability in ROLE_CAPABILITIES.get(role, set()) for role in allowed_roles):
            audit(
                db,
                request,
                actor_user_id=auth.user.id,
                action="knowledge_authorization_denied",
                resource_type="knowledge_operation",
                outcome="denied",
                metadata={"required_roles": sorted(allowed_roles), "required_capability": capability},
            )
            db.commit()
            raise APIError("access_denied", 403)
        return auth

    return dependency

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, field_validator

from app.modules.identity.schemas import StrictInput


class ReviewDecisionInput(StrictInput):
    decision: Literal["approved", "rejected", "changes_requested"]
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    rationale: str = Field(min_length=8, max_length=2000)
    checklist_version: str = Field(min_length=1, max_length=80)


class ApprovalDecisionInput(StrictInput):
    decision: Literal["approved", "rejected", "changes_requested", "restricted"]
    subject_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    rationale: str = Field(min_length=8, max_length=2000)
    policy_version: str = Field(min_length=1, max_length=80)
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def expiry_must_be_future(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value <= datetime.now(timezone.utc):
                raise ValueError("expires_at must be a future timezone-aware timestamp")
        return value


class WithdrawalInput(StrictInput):
    reason: str = Field(min_length=8, max_length=2000)

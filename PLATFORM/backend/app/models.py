import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Float, Integer, LargeBinary, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("preferred_locale IN ('en', 'tr')", name="ck_users_preferred_locale"),
        CheckConstraint("status IN ('pending_email', 'active', 'suspended', 'closed')", name="ck_users_status"),
        Index("ix_users_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    preferred_locale: Mapped[str] = mapped_column(String(2), nullable=False, server_default="en")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_email")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base, TimestampMixin):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        Index("uq_user_roles_active", "user_id", "role_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
        Index("ix_user_roles_role_revoked", "role_id", "revoked_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)


class EmailVerification(Base):
    __tablename__ = "email_verifications"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="ck_email_verifications_attempt_count"),
        Index("uq_email_verifications_active", "user_id", unique=True, postgresql_where=text("is_active")),
        Index("ix_email_verifications_expiry", "expires_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resend_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="ck_password_reset_attempt_count"),
        Index("uq_password_reset_active_user", "user_id", unique=True, postgresql_where=text("is_active")),
        Index("ix_password_reset_expiry", "expires_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("ix_sessions_user_active_expiry", "user_id", "revoked_at", "expires_at"),
        Index("ix_sessions_expiry", "expires_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_prefix: Mapped[str | None] = mapped_column(String(64))
    user_agent_hash: Mapped[str | None] = mapped_column(String(64))


class PrivacyNotice(Base):
    __tablename__ = "privacy_notices"
    __table_args__ = (
        UniqueConstraint("notice_type", "locale", "version", name="uq_privacy_notice_version"),
        CheckConstraint("locale IN ('en', 'tr')", name="ck_privacy_notices_locale"),
        Index("ix_privacy_notice_current", "notice_type", "locale", "published_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    locale: Mapped[str] = mapped_column(String(2), nullable=False)
    notice_type: Mapped[str] = mapped_column(String(48), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_uri: Mapped[str] = mapped_column(String(240), nullable=False)


class UserNoticeRecord(Base):
    __tablename__ = "user_notice_records"
    __table_args__ = (Index("ix_user_notice_user_time", "user_id", "presented_at"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    privacy_notice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("privacy_notices.id", ondelete="RESTRICT"), nullable=False)
    locale: Mapped[str] = mapped_column(String(2), nullable=False)
    presented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    notice_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint("decision IN ('granted', 'withdrawn')", name="ck_consent_decision"),
        Index("ix_consent_user_purpose_time", "user_id", "purpose_code", "recorded_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    purpose_code: Mapped[str] = mapped_column(String(80), nullable=False)
    notice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("privacy_notices.id", ondelete="RESTRICT"))
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_occurred", "occurred_at"),
        Index("ix_audit_actor_occurred", "actor_user_id", "occurred_at"),
        Index("ix_audit_resource", "resource_type", "resource_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class EmailOutbox(Base, TimestampMixin):
    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint("locale IN ('en', 'tr')", name="ck_email_outbox_locale"),
        CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed')", name="ck_email_outbox_status"),
        CheckConstraint("attempt_count >= 0", name="ck_email_outbox_attempts"),
        Index("ix_email_outbox_dispatch", "status", "available_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    template_code: Mapped[str] = mapped_column(String(64), nullable=False)
    locale: Mapped[str] = mapped_column(String(2), nullable=False)
    payload_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(48))


class PrivacyRequest(Base):
    __tablename__ = "privacy_requests"
    __table_args__ = (
        CheckConstraint("request_type IN ('access', 'correction', 'deletion', 'account_closure', 'other')", name="ck_privacy_request_type"),
        CheckConstraint("status IN ('received', 'in_review', 'completed', 'declined')", name="ck_privacy_request_status"),
        Index("ix_privacy_request_status_received", "status", "requested_at"),
        Index("ix_privacy_request_user_received", "user_id", "requested_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    request_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="received")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"
    __table_args__ = (
        UniqueConstraint("action", "key_hash", name="uq_rate_limit_action_key"),
        Index("ix_rate_limit_window", "window_started_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class KnowledgeDocument(Base, TimestampMixin):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("printer_model_code = 'ender-3-v3-se'", name="ck_knowledge_documents_model_scope"),
        CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_knowledge_documents_status"),
        Index("ix_knowledge_documents_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(160), nullable=False)
    printer_model_code: Mapped[str] = mapped_column(String(80), nullable=False, server_default="ender-3-v3-se")
    document_type: Mapped[str] = mapped_column(String(48), nullable=False, server_default="manufacturer_manual")
    original_language: Mapped[str] = mapped_column(String(8), nullable=False)
    source_classification: Mapped[str] = mapped_column(String(48), nullable=False, server_default="manufacturer")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version_label", name="uq_document_versions_document_label"),
        UniqueConstraint("document_id", "source_sha256", name="uq_document_versions_document_source_hash"),
        Index("uq_document_versions_source_hash_global", "source_sha256", unique=True),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_versions_sha256"),
        CheckConstraint("release_manifest_sha256 IS NULL OR release_manifest_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_versions_manifest_hash"),
        CheckConstraint("byte_size > 0", name="ck_document_versions_byte_size"),
        CheckConstraint("page_count >= 0", name="ck_document_versions_page_count"),
        CheckConstraint("processing_status IN ('not_started', 'queued', 'extracting', 'extracted', 'failed')", name="ck_document_versions_processing_status"),
        CheckConstraint("transcription_review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_transcription_status"),
        CheckConstraint("license_use_status IN ('unknown', 'pending_review', 'approved_for_internal_use', 'restricted', 'rejected', 'stale')", name="ck_document_versions_license_status"),
        CheckConstraint("safety_approval_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_safety_status"),
        CheckConstraint("security_privacy_approval_status IN ('unknown', 'pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_security_status"),
        CheckConstraint("publication_approval_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_publication_approval_status"),
        CheckConstraint("publication_status IN ('quarantined', 'published', 'withdrawn')", name="ck_document_versions_publication_status"),
        Index("ix_document_versions_document_created", "document_id", "created_at"),
        Index("ix_document_versions_publication", "publication_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False)
    version_label: Mapped[str] = mapped_column(String(80), nullable=False)
    source_uri: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(String(512))
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    release_manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    release_manifest: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    document_number: Mapped[str | None] = mapped_column(String(160))
    document_date: Mapped[str | None] = mapped_column(String(80))
    document_language: Mapped[str] = mapped_column(String(8), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="not_started")
    transcription_review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    license_use_status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="unknown")
    safety_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    security_privacy_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="unknown")
    publication_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    publication_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="quarantined")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint("document_version_id", "physical_page_number", name="uq_document_pages_version_physical_page"),
        CheckConstraint("physical_page_number > 0", name="ck_document_pages_physical_page_positive"),
        CheckConstraint("native_text_sha256 IS NULL OR native_text_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_pages_native_hash"),
        CheckConstraint("ocr_text_sha256 IS NULL OR ocr_text_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_pages_ocr_hash"),
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_pages_review_status"),
        Index("ix_document_pages_version", "document_version_id"),
        UniqueConstraint("id", "document_version_id", name="uq_document_pages_id_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    physical_page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    printed_page_label: Mapped[str | None] = mapped_column(String(40))
    native_text: Mapped[str | None] = mapped_column(Text)
    native_text_sha256: Mapped[str | None] = mapped_column(String(64))
    ocr_text: Mapped[str | None] = mapped_column(Text)
    ocr_text_sha256: Mapped[str | None] = mapped_column(String(64))
    ocr_state: Mapped[str] = mapped_column(String(24), nullable=False, server_default="not_run")
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    review_flags: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentExtractionArtifact(Base):
    __tablename__ = "document_extraction_artifacts"
    __table_args__ = (
        CheckConstraint("artifact_type IN ('extraction', 'ocr', 'page_render', 'manifest')", name="ck_extraction_artifact_type"),
        CheckConstraint("input_sha256 ~ '^[0-9a-f]{64}$'", name="ck_extraction_artifact_input_hash"),
        CheckConstraint("output_sha256 ~ '^[0-9a-f]{64}$'", name="ck_extraction_artifact_output_hash"),
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_extraction_artifact_review_status"),
        Index("ix_extraction_artifacts_version", "document_version_id", "created_at"),
        ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_extraction_artifacts_page_version"),
        UniqueConstraint("id", "document_version_id", name="uq_extraction_artifacts_id_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    document_page_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_pages.id", ondelete="RESTRICT"))
    artifact_type: Mapped[str] = mapped_column(String(24), nullable=False)
    parser_name: Mapped[str] = mapped_column(String(120), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(80), nullable=False)
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    output_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512))
    warnings: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    tool_manifest: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentTable(Base):
    __tablename__ = "document_tables"
    __table_args__ = (
        UniqueConstraint("document_version_id", "table_number", name="uq_document_tables_version_number"),
        CheckConstraint("table_number > 0", name="ck_document_tables_number_positive"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_tables_hash"),
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_tables_review_status"),
        Index("ix_document_tables_page", "document_page_id"),
        ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_document_tables_page_version"),
        UniqueConstraint("id", "document_version_id", name="uq_document_tables_id_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    document_page_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_pages.id", ondelete="RESTRICT"), nullable=False)
    table_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    column_headers: Mapped[list] = mapped_column(JSONB, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentTableRow(Base):
    __tablename__ = "document_table_rows"
    __table_args__ = (
        UniqueConstraint("document_table_id", "row_number", name="uq_document_table_rows_table_number"),
        CheckConstraint("row_number > 0", name="ck_document_table_rows_number_positive"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_table_rows_hash"),
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_table_rows_review_status"),
        Index("ix_document_table_rows_review", "review_status"),
        ForeignKeyConstraint(["document_table_id", "document_version_id"], ["document_tables.id", "document_tables.document_version_id"], name="fk_document_table_rows_table_version"),
        UniqueConstraint("id", "document_version_id", name="uq_document_table_rows_id_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_table_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_tables.id", ondelete="RESTRICT"), nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    cells: Mapped[list] = mapped_column(JSONB, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentReviewItem(Base):
    __tablename__ = "document_review_items"
    __table_args__ = (
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_review_items_status"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_review_items_hash"),
        CheckConstraint("num_nonnulls(document_page_id, document_table_id, document_table_row_id, extraction_artifact_id, document_chunk_id) = 1", name="ck_document_review_items_one_target"),
        Index("ix_document_review_items_version_status", "document_version_id", "review_status"),
        ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_review_items_page_version"),
        ForeignKeyConstraint(["document_table_id", "document_version_id"], ["document_tables.id", "document_tables.document_version_id"], name="fk_review_items_table_version"),
        ForeignKeyConstraint(["document_table_row_id", "document_version_id"], ["document_table_rows.id", "document_table_rows.document_version_id"], name="fk_review_items_row_version"),
        ForeignKeyConstraint(["extraction_artifact_id", "document_version_id"], ["document_extraction_artifacts.id", "document_extraction_artifacts.document_version_id"], name="fk_review_items_artifact_version"),
        ForeignKeyConstraint(["document_chunk_id", "document_version_id"], ["document_chunks.id", "document_chunks.document_version_id"], name="fk_review_items_chunk_version", ondelete="RESTRICT"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    document_page_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_pages.id", ondelete="RESTRICT"))
    document_table_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_tables.id", ondelete="RESTRICT"))
    document_table_row_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_table_rows.id", ondelete="RESTRICT"))
    extraction_artifact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_extraction_artifacts.id", ondelete="RESTRICT"))
    document_chunk_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint("chunk_type IN ('section', 'paragraph', 'list', 'table_row', 'figure_caption')", name="ck_document_chunks_type"),
        CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_chunks_review_status"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_chunks_hash"),
        UniqueConstraint("document_version_id", "sequence_number", name="uq_document_chunks_version_sequence"),
        UniqueConstraint("id", "document_version_id", name="uq_document_chunks_id_version"),
        Index("ix_document_chunks_version_review", "document_version_id", "review_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_type: Mapped[str] = mapped_column(String(32), nullable=False)
    section_path: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentChunkPage(Base):
    __tablename__ = "document_chunk_pages"
    __table_args__ = (
        CheckConstraint("source_order > 0", name="ck_document_chunk_pages_source_order"),
        ForeignKeyConstraint(["chunk_id", "document_version_id"], ["document_chunks.id", "document_chunks.document_version_id"], name="fk_chunk_pages_chunk_version", ondelete="RESTRICT"),
        ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_chunk_pages_page_version", ondelete="RESTRICT"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_page_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_order: Mapped[int] = mapped_column(Integer, nullable=False)
    source_locator: Mapped[str | None] = mapped_column(String(240))


class DocumentChunkTableRow(Base):
    __tablename__ = "document_chunk_table_rows"
    __table_args__ = (
        ForeignKeyConstraint(["chunk_id", "document_version_id"], ["document_chunks.id", "document_chunks.document_version_id"], name="fk_chunk_table_rows_chunk_version", ondelete="RESTRICT"),
        ForeignKeyConstraint(["document_table_row_id", "document_version_id"], ["document_table_rows.id", "document_table_rows.document_version_id"], name="fk_chunk_table_rows_row_version", ondelete="RESTRICT"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_table_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)


class DocumentReviewDecision(Base):
    __tablename__ = "document_review_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('approved', 'rejected', 'changes_requested')", name="ck_document_review_decisions_decision"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_review_decisions_hash"),
        Index("ix_document_review_decisions_item_time", "review_item_id", "decided_at"),
        Index("ix_document_review_decisions_reviewer_time", "reviewer_user_id", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    review_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_review_items.id", ondelete="RESTRICT"), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(48), nullable=False, server_default="knowledge_reviewer")
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    checklist_version: Mapped[str] = mapped_column(String(80), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DocumentApprovalDecision(Base):
    __tablename__ = "document_approval_decisions"
    __table_args__ = (
        CheckConstraint("approval_type IN ('license_use', 'safety', 'security_privacy', 'publication')", name="ck_document_approval_type"),
        CheckConstraint("decision IN ('approved', 'rejected', 'changes_requested', 'restricted')", name="ck_document_approval_decision"),
        CheckConstraint("subject_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_approval_hash"),
        Index("ix_document_approval_version_type_time", "document_version_id", "approval_type", "decided_at"),
        Index("ix_document_approval_actor_time", "approver_user_id", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False)
    approval_type: Mapped[str] = mapped_column(String(32), nullable=False)
    approver_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approver_role: Mapped[str] = mapped_column(String(48), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    subject_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(80), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DiagnosisRecord(Base):
    __tablename__ = "diagnosis_records"
    __table_args__ = (Index("ix_diagnosis_records_user_created", "user_id", "created_at"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    fault_description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    escalation_reason: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

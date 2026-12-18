"""Identity, authentication, privacy evidence and email outbox foundation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import hashlib

revision = "0002_identity_auth"
down_revision = "0001_initial_baseline"
branch_labels = None
depends_on = None

NOTICE_VERSION = "dev-1"
NOTICES = {
    "en": "Development privacy notice (version dev-1). This local prototype stores your account email, display name, password hash, verification state, session records and your acknowledgement. Verification and password-reset email messages are delivered to the local Mailpit inbox. Do not enter real personal data. This informational notice is not legal advice and does not claim KVKK compliance. A legally reviewed notice and approved processing terms are required before real-user onboarding.",
    "tr": "Geliştirme gizlilik bildirimi (dev-1 sürümü). Bu yerel prototip hesap e-posta adresinizi, adınızı, parola özetinizi, doğrulama durumunuzu, oturum kayıtlarınızı ve bildirimi okuduğunuza ilişkin kaydı saklar. Doğrulama ve parola sıfırlama e-postaları yerel Mailpit gelen kutusuna iletilir. Gerçek kişisel verileri girmeyin. Bu bilgilendirme hukuki danışmanlık değildir ve KVKK uyumluluğu iddiası taşımaz. Gerçek kullanıcılar alınmadan önce hukuken incelenmiş bir bildirim ve onaylanmış veri işleme koşulları gerekir.",
}


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email_normalized", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("preferred_locale", sa.String(length=2), server_default="en", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending_email", nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("preferred_locale IN ('en', 'tr')", name="ck_users_preferred_locale"),
        sa.CheckConstraint("status IN ('pending_email', 'active', 'suspended', 'closed')", name="ck_users_status"),
        sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("email_normalized", name="uq_users_email_normalized"),
    )
    op.create_index("ix_users_status_created", "users", ["status", "created_at"])

    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False), sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=True), sa.Column("is_system", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("code", name="uq_roles_code"),
    )
    op.create_table(
        "user_roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("granted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True), sa.Column("reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], ondelete="RESTRICT"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_user_roles_active", "user_roles", ["user_id", "role_id"], unique=True, postgresql_where=sa.text("revoked_at IS NULL"))
    op.create_index("ix_user_roles_role_revoked", "user_roles", ["role_id", "revoked_at"])

    op.create_table(
        "email_verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False), sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resend_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("attempt_count >= 0", name="ck_email_verifications_attempt_count"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_email_verifications_active", "email_verifications", ["user_id"], unique=True, postgresql_where=sa.text("is_active"))
    op.create_index("ix_email_verifications_expiry", "email_verifications", ["expires_at"])

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("attempt_count >= 0", name="ck_password_reset_attempt_count"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_token_hash"),
    )
    op.create_index("uq_password_reset_active_user", "password_reset_tokens", ["user_id"], unique=True, postgresql_where=sa.text("is_active"))
    op.create_index("ix_password_reset_expiry", "password_reset_tokens", ["expires_at"])

    op.create_table(
        "sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True), sa.Column("ip_prefix", sa.String(length=64), nullable=True),
        sa.Column("user_agent_hash", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_user_active_expiry", "sessions", ["user_id", "revoked_at", "expires_at"])
    op.create_index("ix_sessions_expiry", "sessions", ["expires_at"])

    op.create_table(
        "privacy_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False), sa.Column("locale", sa.String(length=2), nullable=False),
        sa.Column("notice_type", sa.String(length=48), nullable=False), sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True), sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_uri", sa.String(length=240), nullable=False),
        sa.CheckConstraint("locale IN ('en', 'tr')", name="ck_privacy_notices_locale"), sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("notice_type", "locale", "version", name="uq_privacy_notice_version"),
    )
    op.create_index("ix_privacy_notice_current", "privacy_notices", ["notice_type", "locale", "published_at"])

    op.create_table(
        "user_notice_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("privacy_notice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("locale", sa.String(length=2), nullable=False), sa.Column("presented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False), sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("notice_hash", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["privacy_notice_id"], ["privacy_notices.id"], ondelete="RESTRICT"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_notice_user_time", "user_notice_records", ["user_id", "presented_at"])

    op.create_table(
        "consent_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("purpose_code", sa.String(length=80), nullable=False),
        sa.Column("notice_id", postgresql.UUID(as_uuid=True), nullable=True), sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.CheckConstraint("decision IN ('granted', 'withdrawn')", name="ck_consent_decision"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["notice_id"], ["privacy_notices.id"], ondelete="RESTRICT"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_consent_user_purpose_time", "consent_records", ["user_id", "purpose_code", "recorded_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True), sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=80), nullable=False), sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True), sa.Column("outcome", sa.String(length=24), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_occurred", "audit_logs", ["occurred_at"])
    op.create_index("ix_audit_actor_occurred", "audit_logs", ["actor_user_id", "occurred_at"])
    op.create_index("ix_audit_resource", "audit_logs", ["resource_type", "resource_id"])

    op.create_table(
        "email_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True), sa.Column("template_code", sa.String(length=64), nullable=False),
        sa.Column("locale", sa.String(length=2), nullable=False), sa.Column("payload_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="queued", nullable=False), sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True), sa.Column("last_error_code", sa.String(length=48), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("locale IN ('en', 'tr')", name="ck_email_outbox_locale"),
        sa.CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed')", name="ck_email_outbox_status"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_email_outbox_attempts"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_outbox_dispatch", "email_outbox", ["status", "available_at"])

    op.create_table(
        "privacy_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("request_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="received", nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True), sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True), sa.Column("assigned_to", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("request_type IN ('access', 'correction', 'deletion', 'account_closure', 'other')", name="ck_privacy_request_type"),
        sa.CheckConstraint("status IN ('received', 'in_review', 'completed', 'declined')", name="ck_privacy_request_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], ondelete="RESTRICT"), sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_privacy_request_status_received", "privacy_requests", ["status", "requested_at"])
    op.create_index("ix_privacy_request_user_received", "privacy_requests", ["user_id", "requested_at"])

    op.create_table(
        "rate_limit_buckets",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False), sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False), sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("count", sa.Integer(), server_default="0", nullable=False), sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("action", "key_hash", name="uq_rate_limit_action_key"),
    )
    op.create_index("ix_rate_limit_window", "rate_limit_buckets", ["window_started_at"])

    op.execute("INSERT INTO roles (code, name, description, is_system) VALUES ('user', 'User', 'Standard verified account', true), ('teacher', 'Teacher', 'Restricted synthetic demo access', true), ('admin', 'Administrator', 'Privileged platform operations', true) ON CONFLICT (code) DO NOTHING")
    for locale, content in NOTICES.items():
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        uri = f"bundled://development/privacy-notice/{locale}/{NOTICE_VERSION}"
        op.execute(sa.text("INSERT INTO privacy_notices (version, locale, notice_type, content_sha256, published_at, content_uri) VALUES (:version, :locale, 'account', :digest, now(), :uri) ON CONFLICT (notice_type, locale, version) DO NOTHING").bindparams(version=NOTICE_VERSION, locale=locale, digest=digest, uri=uri))

    bind = op.get_bind()
    current_db = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    runtime_role = "platform_demo_runtime" if current_db == "platform_demo" else "platform_app_runtime"
    op.execute(sa.text(f'REVOKE UPDATE, DELETE ON TABLE audit_logs FROM "{runtime_role}"'))


def downgrade():
    for table in ("rate_limit_buckets", "privacy_requests", "email_outbox", "audit_logs", "consent_records", "user_notice_records", "privacy_notices", "sessions", "password_reset_tokens", "email_verifications", "user_roles", "roles", "users"):
        op.drop_table(table)

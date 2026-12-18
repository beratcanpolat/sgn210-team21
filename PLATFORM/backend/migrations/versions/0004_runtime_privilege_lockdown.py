"""Reconcile runtime privileges with the knowledge foundation boundary.

The repeatable bootstrap used to grant blanket DML on every table, undoing
the narrower grants applied by the knowledge migration. This revision resets
runtime ACLs to an explicit allowlist and constrains future table defaults.
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_runtime_privilege_lockdown"
down_revision = "0003_knowledge_foundation"
branch_labels = None
depends_on = None


APP_RUNTIME_TABLES = (
    "users",
    "user_roles",
    "email_verifications",
    "password_reset_tokens",
    "sessions",
    "privacy_notices",
    "user_notice_records",
    "consent_records",
    "email_outbox",
    "privacy_requests",
    "rate_limit_buckets",
)


def upgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database == "platform_app":
        runtime = "platform_app_runtime"
    elif database == "platform_demo":
        runtime = "platform_demo_runtime"
    else:
        raise RuntimeError(f"Privilege migration refused unexpected database: {database}")

    # Existing grants from a previously executed bootstrap are reset first.
    op.execute(sa.text(
        f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER '
        f'ON ALL TABLES IN SCHEMA public FROM "{runtime}"'
    ))
    op.execute(sa.text(
        f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{runtime}"'
    ))
    op.execute(sa.text(
        f'REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM "{runtime}"'
    ))

    # Remove the old blanket default DML grant. New tables are readable only
    # until their owning migration explicitly grants required operations.
    op.execute(sa.text(
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{database}_migrator" IN SCHEMA public '
        f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM "{runtime}"'
    ))
    op.execute(sa.text(
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{database}_migrator" IN SCHEMA public '
        f'GRANT SELECT ON TABLES TO "{runtime}"'
    ))
    op.execute(sa.text(
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{database}_migrator" IN SCHEMA public '
        f'REVOKE ALL ON SEQUENCES FROM "{runtime}"'
    ))

    if database == "platform_app":
        for table in APP_RUNTIME_TABLES:
            op.execute(sa.text(
                f'GRANT INSERT, UPDATE, DELETE ON TABLE "{table}" TO "{runtime}"'
            ))
    # Both API processes can append audit events, but cannot rewrite them.
    op.execute(sa.text(f'GRANT INSERT ON TABLE audit_logs TO "{runtime}"'))


def downgrade():
    # Reintroducing blanket DML would reopen the knowledge write boundary.
    raise RuntimeError("Privilege lockdown is intentionally irreversible; restore access only through a reviewed forward migration.")

"""Allow runtime users to clear their own diagnosis history records."""
from alembic import op
import sqlalchemy as sa

revision = "0011_diagnosis_history_delete"
down_revision = "0010_persist_source_pdf"
branch_labels = depends_on = None


def upgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database not in {"platform_app", "platform_demo"}:
        raise RuntimeError(f"Unexpected database for diagnosis delete grant migration: {database}")
    if database == "platform_app":
        op.execute(sa.text('GRANT DELETE ON TABLE diagnosis_records TO "platform_app_runtime"'))


def downgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database == "platform_app":
        op.execute(sa.text('REVOKE DELETE ON TABLE diagnosis_records FROM "platform_app_runtime"'))

"""Persist user-scoped synthetic Round 1 diagnoses."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_diagnosis_history"
down_revision = "0005_document_ingestion_chunks"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database not in {"platform_app", "platform_demo"}:
        raise RuntimeError("Diagnosis migration refused unexpected database")
    runtime = "platform_app_runtime" if database == "platform_app" else "platform_demo_runtime"
    op.create_table(
        "diagnosis_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fault_description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("escalation_reason", sa.String(48)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('answered', 'needs_human_review')", name="ck_diagnosis_records_status"),
    )
    op.create_index("ix_diagnosis_records_user_created", "diagnosis_records", ["user_id", "created_at"])
    if database == "platform_app":
        op.execute(sa.text(f'GRANT SELECT, INSERT ON TABLE diagnosis_records TO "{runtime}"'))


def downgrade():
    bind = op.get_bind()
    count = bind.execute(sa.text("SELECT count(*) FROM public.diagnosis_records")).scalar_one()
    if count:
        raise RuntimeError(
            f"Refusing to drop populated diagnosis_records ({count} rows); "
            "preserve/export diagnosis history before a reviewed recovery."
        )
    op.drop_index("ix_diagnosis_records_user_created", table_name="diagnosis_records")
    op.drop_table("diagnosis_records")

"""Persist uploaded source PDFs in PostgreSQL so previews survive ephemeral container restarts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010_persist_source_pdf"
down_revision = "0009_privacy_notice_v2"
branch_labels = depends_on = None


def upgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database == "platform_app":
        runtime = "platform_app_runtime"
    elif database == "platform_demo":
        runtime = "platform_demo_runtime"
    else:
        raise RuntimeError(f"Unexpected database for PDF persistence migration: {database}")

    op.create_table(
        "document_source_blobs",
        sa.Column(
            "document_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("document_versions.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("content_sha256 ~ '^[a-f0-9]{64}$'", name="ck_document_source_blobs_sha256"),
    )
    op.execute(sa.text(f'GRANT SELECT, INSERT ON TABLE document_source_blobs TO "{runtime}"'))


def downgrade():
    op.drop_table("document_source_blobs")

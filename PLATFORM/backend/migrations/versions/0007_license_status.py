"""Align the license field with the model and the 25-character approval state."""
from alembic import op
import sqlalchemy as sa

revision = "0007_license_status"
down_revision = "0006_diagnosis_history"
branch_labels = depends_on = None


def _check_target():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT current_database()")) not in {"platform_app", "platform_demo"}:
        raise RuntimeError("Unexpected knowledge database")
    return bind


def upgrade():
    _check_target()
    op.alter_column("document_versions", "license_use_status", existing_type=sa.String(24), type_=sa.String(32))


def downgrade():
    bind = _check_target()
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM document_versions WHERE length(license_use_status) > 24)")):
        raise RuntimeError("Cannot truncate existing license decisions")
    op.alter_column("document_versions", "license_use_status", existing_type=sa.String(32), type_=sa.String(24))

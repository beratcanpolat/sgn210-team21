"""Add a quarantined knowledge/document review foundation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0003_knowledge_foundation"
down_revision = "0002_identity_auth"
branch_labels = None
depends_on = None


def _runtime_role() -> str:
    database = op.get_bind().execute(sa.text("SELECT current_database()")).scalar_one()
    if database == "platform_app":
        return "platform_app_runtime"
    if database == "platform_demo":
        return "platform_demo_runtime"
    raise RuntimeError(f"Knowledge migration refused unexpected database: {database}")


def upgrade():
    op.create_table(
        "knowledge_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("manufacturer", sa.String(160), nullable=False),
        sa.Column("printer_model_code", sa.String(80), server_default="ender-3-v3-se", nullable=False),
        sa.Column("document_type", sa.String(48), server_default="manufacturer_manual", nullable=False),
        sa.Column("original_language", sa.String(8), nullable=False),
        sa.Column("source_classification", sa.String(48), server_default="manufacturer", nullable=False),
        sa.Column("status", sa.String(24), server_default="draft", nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("printer_model_code = 'ender-3-v3-se'", name="ck_knowledge_documents_model_scope"),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_knowledge_documents_status"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_knowledge_documents_status", "knowledge_documents", ["status"])

    op.create_table(
        "document_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_label", sa.String(80), nullable=False),
        sa.Column("source_uri", sa.Text()), sa.Column("storage_key", sa.String(512)),
        sa.Column("source_sha256", sa.String(64), nullable=False), sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("release_manifest_sha256", sa.String(64)),
        sa.Column("acquired_at", sa.DateTime(timezone=True)), sa.Column("document_number", sa.String(160)),
        sa.Column("document_date", sa.String(80)), sa.Column("document_language", sa.String(8), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("processing_status", sa.String(24), server_default="not_started", nullable=False),
        sa.Column("transcription_review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("license_use_status", sa.String(24), server_default="unknown", nullable=False),
        sa.Column("safety_approval_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("security_privacy_approval_status", sa.String(24), server_default="unknown", nullable=False),
        sa.Column("publication_approval_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("publication_status", sa.String(24), server_default="quarantined", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)), sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawn_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_versions_sha256"),
        sa.CheckConstraint("release_manifest_sha256 IS NULL OR release_manifest_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_versions_manifest_hash"),
        sa.CheckConstraint("byte_size > 0", name="ck_document_versions_byte_size"),
        sa.CheckConstraint("page_count > 0", name="ck_document_versions_page_count"),
        sa.CheckConstraint("processing_status IN ('not_started', 'queued', 'extracting', 'extracted', 'failed')", name="ck_document_versions_processing_status"),
        sa.CheckConstraint("transcription_review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_transcription_status"),
        sa.CheckConstraint("license_use_status IN ('unknown', 'pending_review', 'approved_for_internal_use', 'restricted', 'rejected', 'stale')", name="ck_document_versions_license_status"),
        sa.CheckConstraint("safety_approval_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_safety_status"),
        sa.CheckConstraint("security_privacy_approval_status IN ('unknown', 'pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_security_status"),
        sa.CheckConstraint("publication_approval_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_versions_publication_approval_status"),
        sa.CheckConstraint("publication_status IN ('quarantined', 'published', 'withdrawn')", name="ck_document_versions_publication_status"),
        sa.UniqueConstraint("document_id", "version_label", name="uq_document_versions_document_label"),
        sa.UniqueConstraint("document_id", "source_sha256", name="uq_document_versions_document_source_hash"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_versions_document_created", "document_versions", ["document_id", "created_at"])
    op.create_index("ix_document_versions_publication", "document_versions", ["publication_status"])

    op.create_table(
        "document_pages",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("physical_page_number", sa.Integer(), nullable=False), sa.Column("printed_page_label", sa.String(40)),
        sa.Column("native_text", sa.Text()), sa.Column("native_text_sha256", sa.String(64)),
        sa.Column("ocr_text", sa.Text()), sa.Column("ocr_text_sha256", sa.String(64)),
        sa.Column("ocr_state", sa.String(24), server_default="not_run", nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("physical_page_number > 0", name="ck_document_pages_physical_page_positive"),
        sa.CheckConstraint("native_text_sha256 IS NULL OR native_text_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_pages_native_hash"),
        sa.CheckConstraint("ocr_text_sha256 IS NULL OR ocr_text_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_pages_ocr_hash"),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_pages_review_status"),
        sa.UniqueConstraint("document_version_id", "physical_page_number", name="uq_document_pages_version_physical_page"),
        sa.UniqueConstraint("id", "document_version_id", name="uq_document_pages_id_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_pages_version", "document_pages", ["document_version_id"])

    op.create_table(
        "document_extraction_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_page_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_pages.id", ondelete="RESTRICT")),
        sa.Column("artifact_type", sa.String(24), nullable=False), sa.Column("parser_name", sa.String(120), nullable=False),
        sa.Column("parser_version", sa.String(80), nullable=False), sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("output_sha256", sa.String(64), nullable=False), sa.Column("storage_key", sa.String(512)),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("artifact_type IN ('extraction', 'ocr', 'page_render', 'manifest')", name="ck_extraction_artifact_type"),
        sa.CheckConstraint("input_sha256 ~ '^[0-9a-f]{64}$'", name="ck_extraction_artifact_input_hash"),
        sa.CheckConstraint("output_sha256 ~ '^[0-9a-f]{64}$'", name="ck_extraction_artifact_output_hash"),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_extraction_artifact_review_status"),
        sa.ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_extraction_artifacts_page_version"),
        sa.UniqueConstraint("id", "document_version_id", name="uq_extraction_artifacts_id_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extraction_artifacts_version", "document_extraction_artifacts", ["document_version_id", "created_at"])

    op.create_table(
        "document_tables",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_page_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_pages.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("table_number", sa.Integer(), nullable=False), sa.Column("title", sa.String(240), nullable=False),
        sa.Column("column_headers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("table_number > 0", name="ck_document_tables_number_positive"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_tables_hash"),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_tables_review_status"),
        sa.ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_document_tables_page_version"),
        sa.UniqueConstraint("document_version_id", "table_number", name="uq_document_tables_version_number"),
        sa.UniqueConstraint("id", "document_version_id", name="uq_document_tables_id_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_tables_page", "document_tables", ["document_page_id"])

    op.create_table(
        "document_table_rows",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_table_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_tables.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False), sa.Column("cells", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False), sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("row_number > 0", name="ck_document_table_rows_number_positive"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_table_rows_hash"),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_table_rows_review_status"),
        sa.ForeignKeyConstraint(["document_table_id", "document_version_id"], ["document_tables.id", "document_tables.document_version_id"], name="fk_document_table_rows_table_version"),
        sa.UniqueConstraint("document_table_id", "row_number", name="uq_document_table_rows_table_number"),
        sa.UniqueConstraint("id", "document_version_id", name="uq_document_table_rows_id_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_table_rows_review", "document_table_rows", ["review_status"])

    op.create_table(
        "document_review_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_page_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_pages.id", ondelete="RESTRICT")),
        sa.Column("document_table_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_tables.id", ondelete="RESTRICT")),
        sa.Column("document_table_row_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_table_rows.id", ondelete="RESTRICT")),
        sa.Column("extraction_artifact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_extraction_artifacts.id", ondelete="RESTRICT")),
        sa.Column("item_type", sa.String(32), nullable=False), sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_review_items_status"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_review_items_hash"),
        sa.CheckConstraint("num_nonnulls(document_page_id, document_table_id, document_table_row_id, extraction_artifact_id) = 1", name="ck_document_review_items_one_target"),
        sa.ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_review_items_page_version"),
        sa.ForeignKeyConstraint(["document_table_id", "document_version_id"], ["document_tables.id", "document_tables.document_version_id"], name="fk_review_items_table_version"),
        sa.ForeignKeyConstraint(["document_table_row_id", "document_version_id"], ["document_table_rows.id", "document_table_rows.document_version_id"], name="fk_review_items_row_version"),
        sa.ForeignKeyConstraint(["extraction_artifact_id", "document_version_id"], ["document_extraction_artifacts.id", "document_extraction_artifacts.document_version_id"], name="fk_review_items_artifact_version"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_review_items_version_status", "document_review_items", ["document_version_id", "review_status"])

    op.create_table(
        "document_review_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("review_item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_review_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewer_role", sa.String(48), server_default="knowledge_reviewer", nullable=False),
        sa.Column("decision", sa.String(24), nullable=False), sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False), sa.Column("checklist_version", sa.String(80), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'rejected', 'changes_requested')", name="ck_document_review_decisions_decision"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_review_decisions_hash"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_review_decisions_item_time", "document_review_decisions", ["review_item_id", "decided_at"])
    op.create_index("ix_document_review_decisions_reviewer_time", "document_review_decisions", ["reviewer_user_id", "decided_at"])

    op.create_table(
        "document_approval_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approval_type", sa.String(32), nullable=False),
        sa.Column("approver_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approver_role", sa.String(48), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False), sa.Column("subject_sha256", sa.String(64), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False), sa.Column("policy_version", sa.String(80), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)), sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("approval_type IN ('license_use', 'safety', 'security_privacy', 'publication')", name="ck_document_approval_type"),
        sa.CheckConstraint("decision IN ('approved', 'rejected', 'changes_requested', 'restricted')", name="ck_document_approval_decision"),
        sa.CheckConstraint("subject_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_approval_hash"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_approval_version_type_time", "document_approval_decisions", ["document_version_id", "approval_type", "decided_at"])
    op.create_index("ix_document_approval_actor_time", "document_approval_decisions", ["approver_user_id", "decided_at"])

    op.execute("""
        INSERT INTO roles (code, name, description, is_system) VALUES
          ('knowledge_reviewer', 'Knowledge Reviewer', 'Reviews source transcription and extraction artifacts', true),
          ('knowledge_license_reviewer', 'Knowledge License Reviewer', 'Reviews license and permitted use', true),
          ('knowledge_safety_reviewer', 'Knowledge Safety Reviewer', 'Reviews safety-sensitive source content', true),
          ('knowledge_security_approver', 'Knowledge Security Approver', 'Approves security and privacy processing configuration', true),
          ('knowledge_publication_approver', 'Knowledge Publication Approver', 'Approves an immutable release manifest for publication', true),
          ('knowledge_publisher', 'Knowledge Publisher', 'Publishes approved knowledge releases', true)
        ON CONFLICT (code) DO NOTHING
    """)

    op.execute("""
    CREATE FUNCTION record_knowledge_review_decision(
        p_item_id uuid, p_actor_id uuid, p_decision text, p_content_sha256 text,
        p_rationale text, p_checklist_version text, p_request_id text
    ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, public AS $$
    DECLARE item_row document_review_items%ROWTYPE; decision_id uuid;
    BEGIN
        SELECT * INTO item_row FROM public.document_review_items WHERE id = p_item_id FOR UPDATE;
        IF NOT FOUND OR item_row.content_sha256 <> p_content_sha256 THEN
            RAISE EXCEPTION 'review_item_missing_or_stale' USING ERRCODE = '40001';
        END IF;
        IF item_row.review_status = 'stale' OR EXISTS (
            SELECT 1 FROM public.document_versions v WHERE v.id = item_row.document_version_id
              AND v.publication_status <> 'quarantined'
        ) THEN RAISE EXCEPTION 'review_item_not_reviewable' USING ERRCODE = '55000'; END IF;
        IF NOT EXISTS (
            SELECT 1 FROM public.users u JOIN public.user_roles ur ON ur.user_id = u.id
            JOIN public.roles r ON r.id = ur.role_id
            WHERE u.id = p_actor_id AND u.status = 'active' AND u.email_verified_at IS NOT NULL
              AND ur.revoked_at IS NULL AND r.code = 'knowledge_reviewer'
        ) THEN RAISE EXCEPTION 'reviewer_role_required' USING ERRCODE = '42501'; END IF;
        IF EXISTS (SELECT 1 FROM public.document_versions v WHERE v.id = item_row.document_version_id AND v.created_by = p_actor_id)
          THEN RAISE EXCEPTION 'self_review_forbidden' USING ERRCODE = '42501'; END IF;
        INSERT INTO public.document_review_decisions
          (review_item_id, reviewer_user_id, reviewer_role, decision, content_sha256, rationale, checklist_version)
        VALUES (p_item_id, p_actor_id, 'knowledge_reviewer', p_decision, p_content_sha256, p_rationale, p_checklist_version)
        RETURNING id INTO decision_id;
        UPDATE public.document_review_items SET review_status =
          CASE WHEN p_decision = 'approved' THEN 'approved'
               WHEN p_decision = 'rejected' THEN 'rejected' ELSE 'pending_review' END
          WHERE id = p_item_id;
        UPDATE public.document_pages p SET review_status = CASE
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_page_id = p.id AND i.review_status = 'rejected') THEN 'rejected'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_page_id = p.id AND i.review_status = 'stale') THEN 'stale'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_page_id = p.id AND i.review_status = 'pending_review') THEN 'pending_review'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_page_id = p.id) THEN 'approved' ELSE 'pending_review' END
          WHERE p.id = item_row.document_page_id;
        UPDATE public.document_table_rows r SET review_status = CASE
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_table_row_id = r.id AND i.review_status = 'rejected') THEN 'rejected'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_table_row_id = r.id AND i.review_status = 'stale') THEN 'stale'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_table_row_id = r.id AND i.review_status = 'pending_review') THEN 'pending_review'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_table_row_id = r.id) THEN 'approved' ELSE 'pending_review' END
          WHERE r.id = item_row.document_table_row_id;
        UPDATE public.document_tables t SET review_status = CASE
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE (i.document_table_id = t.id OR i.document_table_row_id IN (SELECT r.id FROM public.document_table_rows r WHERE r.document_table_id = t.id)) AND i.review_status = 'rejected') THEN 'rejected'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE (i.document_table_id = t.id OR i.document_table_row_id IN (SELECT r.id FROM public.document_table_rows r WHERE r.document_table_id = t.id)) AND i.review_status = 'stale') THEN 'stale'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE (i.document_table_id = t.id OR i.document_table_row_id IN (SELECT r.id FROM public.document_table_rows r WHERE r.document_table_id = t.id)) AND i.review_status = 'pending_review') THEN 'pending_review'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_table_id = t.id OR i.document_table_row_id IN (SELECT r.id FROM public.document_table_rows r WHERE r.document_table_id = t.id)) THEN 'approved' ELSE 'pending_review' END
          WHERE t.id = item_row.document_table_id OR t.id = (SELECT r.document_table_id FROM public.document_table_rows r WHERE r.id = item_row.document_table_row_id);
        UPDATE public.document_extraction_artifacts a SET review_status = CASE
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.extraction_artifact_id = a.id AND i.review_status = 'rejected') THEN 'rejected'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.extraction_artifact_id = a.id AND i.review_status = 'stale') THEN 'stale'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.extraction_artifact_id = a.id AND i.review_status = 'pending_review') THEN 'pending_review'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.extraction_artifact_id = a.id) THEN 'approved' ELSE 'pending_review' END
          WHERE a.id = item_row.extraction_artifact_id;
        UPDATE public.document_versions v SET transcription_review_status = CASE
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_version_id = v.id AND i.review_status = 'rejected') THEN 'rejected'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_version_id = v.id AND i.review_status = 'stale') THEN 'stale'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_version_id = v.id AND i.review_status = 'pending_review') THEN 'pending_review'
          WHEN EXISTS (SELECT 1 FROM public.document_review_items i WHERE i.document_version_id = v.id) THEN 'approved'
          ELSE 'pending_review' END
          WHERE v.id = item_row.document_version_id;
        INSERT INTO public.audit_logs(actor_user_id, action, resource_type, resource_id, request_id, outcome, metadata)
        VALUES (p_actor_id, 'knowledge_review_decision', 'document_review_item', p_item_id, p_request_id, 'success',
          jsonb_build_object('decision_id', decision_id, 'decision', p_decision, 'content_sha256', p_content_sha256));
        RETURN decision_id;
    END $$
    """)

    op.execute("""
    CREATE FUNCTION record_knowledge_approval(
        p_version_id uuid, p_actor_id uuid, p_approval_type text, p_decision text,
        p_subject_sha256 text, p_rationale text, p_policy_version text,
        p_expires_at timestamptz, p_request_id text
    ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, public AS $$
    DECLARE version_row public.document_versions%ROWTYPE; required_role text; decision_id uuid;
    BEGIN
        SELECT * INTO version_row FROM public.document_versions WHERE id = p_version_id FOR UPDATE;
        IF NOT FOUND OR version_row.publication_status <> 'quarantined' THEN
            RAISE EXCEPTION 'version_missing_or_not_reviewable' USING ERRCODE = '55000';
        END IF;
        required_role := CASE p_approval_type
          WHEN 'license_use' THEN 'knowledge_license_reviewer'
          WHEN 'safety' THEN 'knowledge_safety_reviewer'
          WHEN 'security_privacy' THEN 'knowledge_security_approver'
          WHEN 'publication' THEN 'knowledge_publication_approver'
          ELSE NULL END;
        IF required_role IS NULL THEN RAISE EXCEPTION 'approval_type_invalid' USING ERRCODE = '22023'; END IF;
        IF p_decision = 'restricted' AND p_approval_type <> 'license_use' THEN
            RAISE EXCEPTION 'restricted_decision_only_valid_for_license' USING ERRCODE = '22023';
        END IF;
        IF version_row.created_by = p_actor_id THEN RAISE EXCEPTION 'self_approval_forbidden' USING ERRCODE = '42501'; END IF;
        IF NOT EXISTS (
            SELECT 1 FROM public.users u JOIN public.user_roles ur ON ur.user_id = u.id
            JOIN public.roles r ON r.id = ur.role_id
            WHERE u.id = p_actor_id AND u.status = 'active' AND u.email_verified_at IS NOT NULL
              AND ur.revoked_at IS NULL AND r.code = required_role
        ) THEN RAISE EXCEPTION 'approver_role_required' USING ERRCODE = '42501'; END IF;
        IF p_approval_type IN ('license_use', 'safety') AND p_subject_sha256 <> version_row.source_sha256 THEN
            RAISE EXCEPTION 'approval_hash_stale' USING ERRCODE = '40001';
        END IF;
        IF p_decision = 'approved' AND p_expires_at IS NOT NULL AND p_expires_at <= now() THEN
            RAISE EXCEPTION 'approval_expiry_invalid' USING ERRCODE = '22023';
        END IF;
        IF p_approval_type = 'publication' AND
           (version_row.release_manifest_sha256 IS NULL OR p_subject_sha256 <> version_row.release_manifest_sha256) THEN
            RAISE EXCEPTION 'publication_manifest_stale' USING ERRCODE = '40001';
        END IF;
        INSERT INTO public.document_approval_decisions
          (document_version_id, approval_type, approver_user_id, approver_role, decision, subject_sha256, rationale, policy_version, expires_at)
        VALUES (p_version_id, p_approval_type, p_actor_id, required_role, p_decision, p_subject_sha256, p_rationale, p_policy_version, p_expires_at)
        RETURNING id INTO decision_id;
        IF p_approval_type = 'license_use' THEN
          UPDATE public.document_versions SET license_use_status = CASE WHEN p_decision = 'approved' THEN 'approved_for_internal_use' WHEN p_decision = 'rejected' THEN 'rejected' WHEN p_decision = 'restricted' THEN 'restricted' ELSE 'pending_review' END WHERE id = p_version_id;
        ELSIF p_approval_type = 'safety' THEN
          UPDATE public.document_versions SET safety_approval_status = CASE WHEN p_decision = 'approved' THEN 'approved' WHEN p_decision = 'rejected' THEN 'rejected' ELSE 'pending_review' END WHERE id = p_version_id;
        ELSIF p_approval_type = 'security_privacy' THEN
          UPDATE public.document_versions SET security_privacy_approval_status = CASE WHEN p_decision = 'approved' THEN 'approved' WHEN p_decision = 'rejected' THEN 'rejected' ELSE 'pending_review' END WHERE id = p_version_id;
        ELSE
          UPDATE public.document_versions SET publication_approval_status = CASE WHEN p_decision = 'approved' THEN 'approved' WHEN p_decision = 'rejected' THEN 'rejected' ELSE 'pending_review' END WHERE id = p_version_id;
        END IF;
        INSERT INTO public.audit_logs(actor_user_id, action, resource_type, resource_id, request_id, outcome, metadata)
        VALUES (p_actor_id, 'knowledge_approval_decision', 'document_version', p_version_id, p_request_id, 'success',
          jsonb_build_object('decision_id', decision_id, 'approval_type', p_approval_type, 'decision', p_decision, 'subject_sha256', p_subject_sha256));
        RETURN decision_id;
    END $$
    """)

    op.execute("""
    CREATE FUNCTION publish_knowledge_version(p_version_id uuid, p_actor_id uuid, p_request_id text)
    RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE v public.document_versions%ROWTYPE;
    BEGIN
        IF current_database() <> 'platform_app' THEN RAISE EXCEPTION 'publishing_not_available_in_demo' USING ERRCODE = '42501'; END IF;
        SELECT * INTO v FROM public.document_versions WHERE id = p_version_id FOR UPDATE;
        IF NOT FOUND OR v.publication_status <> 'quarantined' THEN RAISE EXCEPTION 'version_not_publishable' USING ERRCODE = '55000'; END IF;
        IF NOT EXISTS (
          SELECT 1 FROM public.users u JOIN public.user_roles ur ON ur.user_id = u.id JOIN public.roles r ON r.id = ur.role_id
          WHERE u.id = p_actor_id AND u.status = 'active' AND u.email_verified_at IS NOT NULL AND ur.revoked_at IS NULL AND r.code = 'knowledge_publisher'
        ) THEN RAISE EXCEPTION 'publisher_role_required' USING ERRCODE = '42501'; END IF;
        IF v.transcription_review_status <> 'approved' OR v.license_use_status <> 'approved_for_internal_use'
          OR v.safety_approval_status <> 'approved' OR v.security_privacy_approval_status <> 'approved'
          OR v.publication_approval_status <> 'approved' OR v.release_manifest_sha256 IS NULL
          OR v.processing_status <> 'extracted' THEN RAISE EXCEPTION 'publication_gate_incomplete' USING ERRCODE = '55000'; END IF;
        IF NOT EXISTS (SELECT 1 FROM public.document_review_items WHERE document_version_id = p_version_id)
          OR EXISTS (SELECT 1 FROM public.document_review_items WHERE document_version_id = p_version_id AND review_status <> 'approved')
          THEN RAISE EXCEPTION 'review_items_incomplete' USING ERRCODE = '55000'; END IF;
        IF EXISTS (
          SELECT 1 FROM public.document_review_items i
          WHERE i.document_version_id = p_version_id AND NOT EXISTS (
            SELECT 1 FROM public.document_review_decisions d
            WHERE d.review_item_id = i.id AND d.content_sha256 = i.content_sha256 AND d.decision = 'approved'
              AND d.id = (SELECT newest.id FROM public.document_review_decisions newest WHERE newest.review_item_id = i.id ORDER BY newest.decided_at DESC, newest.id DESC LIMIT 1)
          )
        ) THEN RAISE EXCEPTION 'review_decision_hash_stale' USING ERRCODE = '40001'; END IF;
        IF EXISTS (SELECT 1 FROM public.document_review_decisions WHERE reviewer_user_id = p_actor_id AND review_item_id IN (SELECT id FROM public.document_review_items WHERE document_version_id = p_version_id))
          OR EXISTS (SELECT 1 FROM public.document_approval_decisions WHERE approver_user_id = p_actor_id AND document_version_id = p_version_id)
          THEN RAISE EXCEPTION 'publisher_must_be_independent' USING ERRCODE = '42501'; END IF;
        IF NOT EXISTS (
          SELECT 1 FROM (
            SELECT DISTINCT ON (approval_type) approval_type, decision, subject_sha256, expires_at, revoked_at
            FROM public.document_approval_decisions
            WHERE document_version_id = p_version_id AND approval_type = 'publication'
            ORDER BY approval_type, decided_at DESC, id DESC
          ) latest_publication
          WHERE latest_publication.decision = 'approved' AND latest_publication.subject_sha256 = v.release_manifest_sha256
            AND latest_publication.revoked_at IS NULL AND (latest_publication.expires_at IS NULL OR latest_publication.expires_at > now())
        )
          THEN RAISE EXCEPTION 'publication_decision_missing_or_stale' USING ERRCODE = '55000'; END IF;
        IF EXISTS (
          SELECT 1 FROM (
            SELECT DISTINCT ON (approval_type) approval_type, decision, subject_sha256, expires_at, revoked_at
            FROM public.document_approval_decisions WHERE document_version_id = p_version_id
            ORDER BY approval_type, decided_at DESC, id DESC
          ) latest
          WHERE latest.approval_type IN ('license_use', 'safety', 'security_privacy')
            AND (latest.decision <> 'approved' OR latest.revoked_at IS NOT NULL OR (latest.expires_at IS NOT NULL AND latest.expires_at <= now())
                 OR (latest.approval_type IN ('license_use', 'safety') AND latest.subject_sha256 <> v.source_sha256))
        ) THEN RAISE EXCEPTION 'approval_expired_or_revoked' USING ERRCODE = '55000'; END IF;
        UPDATE public.document_versions SET publication_status = 'published', published_at = now() WHERE id = p_version_id;
        INSERT INTO public.audit_logs(actor_user_id, action, resource_type, resource_id, request_id, outcome, metadata)
        VALUES (p_actor_id, 'knowledge_published', 'document_version', p_version_id, p_request_id, 'success',
          jsonb_build_object('source_sha256', v.source_sha256, 'release_manifest_sha256', v.release_manifest_sha256));
        RETURN true;
    END $$
    """)

    op.execute("""
    CREATE FUNCTION withdraw_knowledge_version(p_version_id uuid, p_actor_id uuid, p_reason text, p_request_id text)
    RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        IF current_database() <> 'platform_app' THEN RAISE EXCEPTION 'withdrawal_not_available_in_demo' USING ERRCODE = '42501'; END IF;
        IF NOT EXISTS (
          SELECT 1 FROM public.users u JOIN public.user_roles ur ON ur.user_id = u.id JOIN public.roles r ON r.id = ur.role_id
          WHERE u.id = p_actor_id AND u.status = 'active' AND u.email_verified_at IS NOT NULL AND ur.revoked_at IS NULL AND r.code = 'admin'
        ) THEN RAISE EXCEPTION 'admin_role_required' USING ERRCODE = '42501'; END IF;
        UPDATE public.document_versions SET publication_status = 'withdrawn', withdrawn_at = now(), withdrawn_by = p_actor_id
          WHERE id = p_version_id AND publication_status IN ('quarantined', 'published');
        IF NOT FOUND THEN RAISE EXCEPTION 'version_not_withdrawable' USING ERRCODE = '55000'; END IF;
        INSERT INTO public.audit_logs(actor_user_id, action, resource_type, resource_id, request_id, outcome, metadata)
        VALUES (p_actor_id, 'knowledge_withdrawn', 'document_version', p_version_id, p_request_id, 'success', jsonb_build_object('reason', p_reason));
        RETURN true;
    END $$
    """)

    # Keep approval and audit history append-only despite bootstrap default DML grants.
    runtime = _runtime_role()
    for table in ("document_review_decisions", "document_approval_decisions"):
        op.execute(sa.text(f'REVOKE UPDATE, DELETE, TRUNCATE ON TABLE "{table}" FROM "{runtime}"'))
    op.execute(sa.text(f'REVOKE UPDATE, DELETE ON TABLE audit_logs FROM "{runtime}"'))
    # Publication state can only be changed by a separately reviewed, authorized service operation.
    op.execute(sa.text(f'REVOKE UPDATE (publication_status, published_at, withdrawn_at, withdrawn_by) ON TABLE document_versions FROM "{runtime}"'))
    op.execute("REVOKE ALL ON FUNCTION record_knowledge_review_decision(uuid, uuid, text, text, text, text, text) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION record_knowledge_approval(uuid, uuid, text, text, text, text, text, timestamptz, text) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION publish_knowledge_version(uuid, uuid, text) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION withdraw_knowledge_version(uuid, uuid, text, text) FROM PUBLIC")
    if runtime == "platform_app_runtime":
        op.execute(sa.text(f'GRANT EXECUTE ON FUNCTION record_knowledge_review_decision(uuid, uuid, text, text, text, text, text) TO "{runtime}"'))
        op.execute(sa.text(f'GRANT EXECUTE ON FUNCTION record_knowledge_approval(uuid, uuid, text, text, text, text, text, timestamptz, text) TO "{runtime}"'))
        op.execute(sa.text(f'GRANT EXECUTE ON FUNCTION publish_knowledge_version(uuid, uuid, text) TO "{runtime}"'))
        op.execute(sa.text(f'GRANT EXECUTE ON FUNCTION withdraw_knowledge_version(uuid, uuid, text, text) TO "{runtime}"'))
    for table in ("knowledge_documents", "document_versions", "document_pages", "document_extraction_artifacts", "document_tables", "document_table_rows", "document_review_items", "document_review_decisions", "document_approval_decisions"):
        op.execute(sa.text(f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE "{table}" FROM "{runtime}"'))
    op.execute(sa.text(f'GRANT SELECT ON TABLE knowledge_documents, document_versions, document_pages, document_extraction_artifacts, document_tables, document_table_rows, document_review_items, document_review_decisions, document_approval_decisions TO "{runtime}"'))
    if runtime == "platform_demo_runtime":
        # Demo is a consumer boundary; no user/API process can author knowledge content there.
        for table in ("knowledge_documents", "document_versions", "document_pages", "document_extraction_artifacts", "document_tables", "document_table_rows", "document_review_items", "document_review_decisions", "document_approval_decisions"):
            op.execute(sa.text(f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE "{table}" FROM "{runtime}"'))


def downgrade():
    runtime = _runtime_role()
    bind = op.get_bind()
    populated = []
    for table in ("document_approval_decisions", "document_review_decisions", "document_review_items", "document_table_rows", "document_tables", "document_extraction_artifacts", "document_pages", "document_versions", "knowledge_documents"):
        count = bind.execute(sa.text(f'SELECT count(*) FROM public."{table}"')).scalar_one()
        if count:
            populated.append(table)
    if populated:
        raise RuntimeError(f"Refusing destructive knowledge downgrade; populated tables: {', '.join(populated)}. Back up and use a reviewed data-preserving recovery plan.")
    op.execute("DROP FUNCTION IF EXISTS withdraw_knowledge_version(uuid, uuid, text, text)")
    op.execute("DROP FUNCTION IF EXISTS publish_knowledge_version(uuid, uuid, text)")
    op.execute("DROP FUNCTION IF EXISTS record_knowledge_approval(uuid, uuid, text, text, text, text, text, timestamptz, text)")
    op.execute("DROP FUNCTION IF EXISTS record_knowledge_review_decision(uuid, uuid, text, text, text, text, text)")
    if runtime == "platform_app_runtime":
        op.execute(sa.text(f'GRANT UPDATE (publication_status, published_at, withdrawn_at, withdrawn_by) ON TABLE document_versions TO "{runtime}"'))
    for table in ("document_review_decisions", "document_approval_decisions"):
        op.execute(sa.text(f'GRANT UPDATE, DELETE, TRUNCATE ON TABLE "{table}" TO "{runtime}"'))
    for table in ("document_approval_decisions", "document_review_decisions", "document_review_items", "document_table_rows", "document_tables", "document_extraction_artifacts", "document_pages", "document_versions", "knowledge_documents"):
        op.drop_table(table)
    op.execute("DELETE FROM roles r WHERE code IN ('knowledge_reviewer', 'knowledge_license_reviewer', 'knowledge_safety_reviewer', 'knowledge_security_approver', 'knowledge_publication_approver', 'knowledge_publisher') AND NOT EXISTS (SELECT 1 FROM user_roles ur WHERE ur.role_id = r.id)")

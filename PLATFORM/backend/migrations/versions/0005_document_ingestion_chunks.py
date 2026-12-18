"""Add quarantined document ingestion metadata and reviewed chunk lineage."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0005_document_ingestion_chunks"
down_revision = "0004_runtime_privilege_lockdown"
branch_labels = None
depends_on = None


APP_RUNTIME = "platform_app_runtime"


def upgrade():
    bind = op.get_bind()
    database = bind.execute(sa.text("SELECT current_database()")).scalar_one()
    if database not in {"platform_app", "platform_demo"}:
        raise RuntimeError(f"Document ingestion migration refused unexpected database: {database}")
    runtime = "platform_app_runtime" if database == "platform_app" else "platform_demo_runtime"

    # A source blob can exist only once in the canonical registry.
    op.create_index("uq_document_versions_source_hash_global", "document_versions", ["source_sha256"], unique=True)
    op.add_column("document_pages", sa.Column("ocr_confidence", sa.Float(), nullable=True))
    op.add_column("document_pages", sa.Column("review_flags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("document_extraction_artifacts", sa.Column("tool_manifest", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.drop_constraint("ck_document_versions_page_count", "document_versions", type_="check")
    op.create_check_constraint("ck_document_versions_page_count", "document_versions", "page_count >= 0")

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("chunk_type", sa.String(32), nullable=False),
        sa.Column("section_path", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(24), server_default="pending_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("sequence_number > 0", name="ck_document_chunks_sequence_positive"),
        sa.CheckConstraint("chunk_type IN ('section', 'paragraph', 'list', 'table_row', 'figure_caption')", name="ck_document_chunks_type"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_document_chunks_hash"),
        sa.CheckConstraint("review_status IN ('pending_review', 'approved', 'rejected', 'stale')", name="ck_document_chunks_review_status"),
        sa.ForeignKeyConstraint(["document_version_id"], ["document_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_version_id", "sequence_number", name="uq_document_chunks_version_sequence"),
        sa.UniqueConstraint("id", "document_version_id", name="uq_document_chunks_id_version"),
    )
    op.create_index("ix_document_chunks_version_review", "document_chunks", ["document_version_id", "review_status"])
    op.create_table(
        "document_chunk_pages",
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_page_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_order", sa.Integer(), nullable=False),
        sa.Column("source_locator", sa.String(240), nullable=True),
        sa.ForeignKeyConstraint(["chunk_id", "document_version_id"], ["document_chunks.id", "document_chunks.document_version_id"], name="fk_chunk_pages_chunk_version", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_page_id", "document_version_id"], ["document_pages.id", "document_pages.document_version_id"], name="fk_chunk_pages_page_version", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("chunk_id", "document_page_id"),
        sa.CheckConstraint("source_order > 0", name="ck_document_chunk_pages_source_order"),
    )
    op.create_table(
        "document_chunk_table_rows",
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_table_row_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["chunk_id", "document_version_id"], ["document_chunks.id", "document_chunks.document_version_id"], name="fk_chunk_table_rows_chunk_version", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_table_row_id", "document_version_id"], ["document_table_rows.id", "document_table_rows.document_version_id"], name="fk_chunk_table_rows_row_version", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("chunk_id", "document_table_row_id"),
    )

    op.add_column("document_review_items", sa.Column("document_chunk_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_review_items_chunk_version", "document_review_items", "document_chunks", ["document_chunk_id", "document_version_id"], ["id", "document_version_id"], ondelete="RESTRICT")
    op.drop_constraint("ck_document_review_items_one_target", "document_review_items", type_="check")
    op.create_check_constraint(
        "ck_document_review_items_one_target",
        "document_review_items",
        "num_nonnulls(document_page_id, document_table_id, document_table_row_id, extraction_artifact_id, document_chunk_id) = 1",
    )
    op.execute("""
    CREATE FUNCTION sync_document_chunk_review_status() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
      IF NEW.document_chunk_id IS NOT NULL THEN
        UPDATE public.document_chunks SET review_status = NEW.review_status WHERE id = NEW.document_chunk_id;
      END IF;
      RETURN NEW;
    END $$
    """)
    op.execute("""
    CREATE TRIGGER trg_sync_document_chunk_review_status
    AFTER UPDATE OF review_status ON document_review_items
    FOR EACH ROW EXECUTE FUNCTION sync_document_chunk_review_status()
    """)

    # Defaults remain visible but cannot be forged via a runtime INSERT.
    # Ingestion tables are append-only through runtime credentials; review
    # state, approval history and publication remain controlled by DB functions.
    # Only the canonical user-api may append quarantined source/extraction
    # records. The teacher-api database remains read-only to its runtime role.
    column_grants = {
        "knowledge_documents": "title, manufacturer, printer_model_code, document_type, original_language, source_classification, created_by",
        "document_versions": "document_id, version_label, source_uri, storage_key, source_sha256, byte_size, acquired_at, document_number, document_date, document_language, page_count, created_by",
        "document_pages": "document_version_id, physical_page_number, printed_page_label, native_text, native_text_sha256, ocr_text, ocr_text_sha256, ocr_state, ocr_confidence, review_flags",
        "document_extraction_artifacts": "document_version_id, document_page_id, artifact_type, parser_name, parser_version, input_sha256, output_sha256, storage_key, warnings, tool_manifest",
        "document_tables": "document_version_id, document_page_id, table_number, title, column_headers, content_sha256",
        "document_table_rows": "document_table_id, document_version_id, row_number, cells, source_text, content_sha256",
        "document_review_items": "document_version_id, document_page_id, document_table_id, document_table_row_id, extraction_artifact_id, document_chunk_id, item_type, content_sha256",
        "document_chunks": "document_version_id, sequence_number, chunk_type, section_path, source_text, content_sha256",
        "document_chunk_pages": "chunk_id, document_version_id, document_page_id, source_order, source_locator",
        "document_chunk_table_rows": "chunk_id, document_version_id, document_table_row_id",
    }
    if database == "platform_app":
        for table, columns in column_grants.items():
            op.execute(sa.text(f'GRANT INSERT ({columns}) ON TABLE "{table}" TO "{runtime}"'))
        op.execute(sa.text(f'GRANT UPDATE (page_count, processing_status) ON TABLE document_versions TO "{runtime}"'))

    # New review items cannot be altered by the API credential; the existing
    # hash-bound SECURITY DEFINER review operation is the only state writer.
    op.execute(sa.text('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE document_review_decisions, document_approval_decisions FROM "' + runtime + '"'))


def downgrade():
    bind = op.get_bind()
    for table in ("document_chunk_table_rows", "document_chunk_pages", "document_chunks"):
        count = bind.execute(sa.text(f'SELECT count(*) FROM public."{table}"')).scalar_one()
        if count:
            raise RuntimeError(f"Refusing destructive document-ingestion downgrade; {table} contains rows")
    op.execute("DROP TRIGGER IF EXISTS trg_sync_document_chunk_review_status ON document_review_items")
    op.execute("DROP FUNCTION IF EXISTS sync_document_chunk_review_status()")
    op.drop_constraint("ck_document_review_items_one_target", "document_review_items", type_="check")
    op.drop_constraint("fk_review_items_chunk_version", "document_review_items", type_="foreignkey")
    op.drop_column("document_review_items", "document_chunk_id")
    op.create_check_constraint("ck_document_review_items_one_target", "document_review_items", "num_nonnulls(document_page_id, document_table_id, document_table_row_id, extraction_artifact_id) = 1")
    op.drop_table("document_chunk_table_rows")
    op.drop_table("document_chunk_pages")
    op.drop_index("ix_document_chunks_version_review", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_column("document_extraction_artifacts", "tool_manifest")
    op.drop_column("document_pages", "review_flags")
    op.drop_column("document_pages", "ocr_confidence")
    op.drop_index("uq_document_versions_source_hash_global", table_name="document_versions")
    op.drop_constraint("ck_document_versions_page_count", "document_versions", type_="check")
    op.create_check_constraint("ck_document_versions_page_count", "document_versions", "page_count > 0")

"""Idempotent local database/role bootstrap; app processes never receive this credential."""
import os
import re
from urllib.parse import urlsplit

import psycopg
from psycopg import sql


def safe_password(name: str) -> str:
    value = os.environ[name]
    if len(value) < 32:
        raise RuntimeError(f"{name} must contain at least 32 characters")
    return value


def run() -> None:
    url = os.environ["BOOTSTRAP_DATABASE_URL"]
    passwords = {
        "platform_app_migrator": safe_password("APP_MIGRATION_PASSWORD"),
        "platform_app_runtime": safe_password("APP_RUNTIME_PASSWORD"),
        "platform_demo_migrator": safe_password("DEMO_MIGRATION_PASSWORD"),
        "platform_demo_runtime": safe_password("DEMO_RUNTIME_PASSWORD"),
    }
    parts = urlsplit(url.replace("postgresql+psycopg://", "postgresql://", 1))
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://", 1), autocommit=True) as conn:
        # PostgreSQL grants CONNECT to PUBLIC on template1 by default; revoke it
        # as well as on postgres so runtime roles can connect only to their DB.
        conn.execute("REVOKE CONNECT, CREATE ON DATABASE postgres FROM PUBLIC")
        conn.execute("REVOKE CONNECT, CREATE ON DATABASE template1 FROM PUBLIC")
        for role, password in passwords.items():
            conn.execute(sql.SQL("DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {}) THEN CREATE ROLE {} LOGIN; END IF; END $$").format(sql.Literal(role), sql.Identifier(role)))
            conn.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
        for db, migrator, runtime in [
            ("platform_app", "platform_app_migrator", "platform_app_runtime"),
            ("platform_demo", "platform_demo_migrator", "platform_demo_runtime"),
        ]:
            exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db,)).fetchone()
            if not exists:
                conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(db), sql.Identifier(migrator)))
            conn.execute(sql.SQL("REVOKE CONNECT, CREATE ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db)))
            conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(sql.Identifier(db), sql.Identifier(migrator), sql.Identifier(runtime)))
            with psycopg.connect(parts._replace(path=f"/{db}").geturl().replace("postgresql+psycopg://", "postgresql://", 1), autocommit=True) as target:
                target.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                target.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(migrator)))
                target.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(runtime)))
                # Reconcile to least privilege on every bootstrap. A blanket
                # table grant here would silently undo knowledge-table guards.
                target.execute(sql.SQL("REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM {}").format(sql.Identifier(runtime)))
                target.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(sql.Identifier(runtime)))
                target.execute(sql.SQL("REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {}").format(sql.Identifier(runtime)))
                target.execute(sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM {}").format(sql.Identifier(migrator), sql.Identifier(runtime)))
                target.execute(sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT SELECT ON TABLES TO {}").format(sql.Identifier(migrator), sql.Identifier(runtime)))
                target.execute(sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {}").format(sql.Identifier(migrator), sql.Identifier(runtime)))
                if db == "platform_app":
                    writable_tables = ("users", "user_roles", "email_verifications", "password_reset_tokens", "sessions", "privacy_notices", "user_notice_records", "consent_records", "email_outbox", "privacy_requests", "rate_limit_buckets")
                    for table in writable_tables:
                        exists = target.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0]
                        if exists:
                            target.execute(sql.SQL("GRANT INSERT, UPDATE, DELETE ON TABLE {} TO {}").format(sql.Identifier(table), sql.Identifier(runtime)))
                    diagnosis_table = target.execute(
                        "SELECT to_regclass(%s)", ("public.diagnosis_records",)
                    ).fetchone()[0]
                    if diagnosis_table:
                        target.execute(sql.SQL("GRANT SELECT, INSERT ON TABLE {} TO {}").format(
                            sql.Identifier("diagnosis_records"), sql.Identifier(runtime)
                        ))
                    ingestion_columns = {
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
                    for table, names in ingestion_columns.items():
                        present = target.execute(
                            "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
                            (table,),
                        ).fetchall()
                        available = {row[0] for row in present}
                        columns = [name.strip() for name in names.split(",") if name.strip() in available]
                        if columns:
                            target.execute(sql.SQL("GRANT INSERT ({}) ON TABLE {} TO {}").format(
                                sql.SQL(", ").join(sql.Identifier(column) for column in columns),
                                sql.Identifier(table), sql.Identifier(runtime),
                            ))
                    version_columns = target.execute(
                        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='document_versions'"
                    ).fetchall()
                    if {row[0] for row in version_columns} >= {"page_count", "processing_status"}:
                        target.execute(sql.SQL("GRANT UPDATE (page_count, processing_status) ON TABLE document_versions TO {}").format(sql.Identifier(runtime)))
                # Audit events may be appended by either API, but not rewritten.
                if target.execute("SELECT to_regclass('public.audit_logs')").fetchone()[0]:
                    target.execute(sql.SQL("GRANT INSERT ON TABLE audit_logs TO {}").format(sql.Identifier(runtime)))


if __name__ == "__main__":
    run()

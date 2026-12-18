"""Build and recheck releases inside the existing guarded decision transactions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_release_manifest"
down_revision = "0007_license_status"
branch_labels = depends_on = None


def _target():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT current_database()")) not in {"platform_app", "platform_demo"}:
        raise RuntimeError("Unexpected knowledge database")
    return bind


def upgrade():
    _target()
    op.add_column("document_versions", sa.Column("release_manifest", JSONB()))
    # Only existing guarded functions can update the triggering columns.
    # No new runtime grants or SECURITY DEFINER entry points.
    op.execute("""
    CREATE FUNCTION public.check_knowledge_release() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
    DECLARE
        approvals jsonb;
        reviews jsonb;
        chunks jsonb;
        manifest jsonb;
        fingerprint text;
        publishing boolean := NEW.publication_status = 'published';
    BEGIN
        IF NEW.publication_status = 'withdrawn' THEN
            IF OLD.publication_status = 'published' THEN
                PERFORM 1 FROM public.knowledge_documents WHERE id = NEW.document_id FOR UPDATE;
                UPDATE public.knowledge_documents SET status = 'draft'
                WHERE id = NEW.document_id AND status = 'active' AND NOT EXISTS (
                    SELECT 1 FROM public.document_versions
                    WHERE document_id = NEW.document_id AND id <> NEW.id AND publication_status = 'published'
                );
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.processing_status = 'extracted' AND NEW.transcription_review_status = 'approved'
           AND NEW.license_use_status = 'approved_for_internal_use' AND NEW.safety_approval_status = 'approved'
           AND NEW.security_privacy_approval_status = 'approved' AND NEW.page_count > 0 THEN
            SELECT jsonb_object_agg(a.approval_type, a.id) INTO approvals
            FROM (
                SELECT DISTINCT ON (approval_type) * FROM public.document_approval_decisions
                WHERE document_version_id = NEW.id AND approval_type IN ('license_use','safety','security_privacy')
                ORDER BY approval_type, decided_at DESC, id DESC
            ) a WHERE a.decision = 'approved' AND a.subject_sha256 = NEW.source_sha256
                AND a.revoked_at IS NULL AND (a.expires_at IS NULL OR a.expires_at > now());

            SELECT jsonb_object_agg(i.id, jsonb_build_array(d.id, i.content_sha256)) INTO reviews
            FROM public.document_review_items i
            LEFT JOIN LATERAL (
                SELECT * FROM public.document_review_decisions
                WHERE review_item_id = i.id ORDER BY decided_at DESC, id DESC LIMIT 1
            ) d ON true WHERE i.document_version_id = NEW.id
            HAVING bool_and(i.review_status = 'approved' AND d.id IS NOT NULL
                            AND d.decision = 'approved' AND d.content_sha256 = i.content_sha256);

            SELECT jsonb_object_agg(c.id, jsonb_build_object(
                'hash', c.content_sha256, 'seq', c.sequence_number, 'page', p.id,
                'number', p.physical_page_number, 'locator', cp.source_locator, 'row', r.id
            )) INTO chunks
            FROM public.document_chunks c
            LEFT JOIN public.document_review_items i ON i.document_chunk_id = c.id
            LEFT JOIN public.document_chunk_pages cp ON cp.chunk_id = c.id
            LEFT JOIN public.document_pages p ON p.id = cp.document_page_id
            LEFT JOIN public.document_chunk_table_rows cr ON cr.chunk_id = c.id
            LEFT JOIN public.document_table_rows r ON r.id = cr.document_table_row_id
            LEFT JOIN public.document_tables t ON t.id = r.document_table_id
            WHERE c.document_version_id = NEW.id
            HAVING count(*) = count(DISTINCT c.id) AND count(*) = max(c.sequence_number)
               AND bool_and(c.review_status = 'approved' AND i.id IS NOT NULL AND i.item_type = 'chunk'
                   AND i.review_status = 'approved' AND i.content_sha256 = c.content_sha256
                   AND p.id IS NOT NULL AND p.review_status = 'approved' AND cp.source_locator IS NOT NULL
                   AND length(btrim(c.source_text)) BETWEEN 1 AND 2400
                   AND encode(sha256(convert_to(c.source_text,'UTF8')), 'hex') = c.content_sha256
                   AND ((c.chunk_type = 'table_row' AND r.id IS NOT NULL AND r.review_status = 'approved'
                         AND t.review_status = 'approved' AND t.document_page_id = p.id)
                        OR (c.chunk_type = 'paragraph' AND r.id IS NULL)));

            IF chunks IS NOT NULL AND reviews IS NOT NULL
               AND approvals ?& ARRAY['license_use','safety','security_privacy']
               AND (SELECT count(*) FROM public.document_pages WHERE document_version_id = NEW.id) = NEW.page_count
               AND NOT EXISTS (
                   SELECT 1 FROM public.document_pages p WHERE p.document_version_id = NEW.id AND
                   (p.review_status <> 'approved' OR p.physical_page_number > NEW.page_count OR
                    (coalesce(p.native_text,'') || coalesce(p.ocr_text,'')) ~ '[^[:space:]]'
                    AND NOT EXISTS (SELECT 1 FROM public.document_chunk_pages WHERE document_page_id = p.id))
               ) AND NOT EXISTS (
                   SELECT 1 FROM public.document_table_rows r WHERE r.document_version_id = NEW.id
                   AND NOT EXISTS (SELECT 1 FROM public.document_chunk_table_rows WHERE document_table_row_id = r.id)
               ) THEN
                manifest := jsonb_build_object('version', NEW.id, 'source', NEW.source_sha256,
                    'chunks', chunks, 'reviews', reviews, 'approvals', approvals);
                fingerprint := encode(sha256(convert_to(manifest::text,'UTF8')), 'hex');
            END IF;
        END IF;
        IF TG_NAME = 'verify_publication_decision' AND
           (fingerprint IS NULL OR fingerprint IS DISTINCT FROM OLD.release_manifest_sha256
            OR manifest IS DISTINCT FROM OLD.release_manifest) THEN
            RAISE EXCEPTION 'stale_release' USING ERRCODE = '40001';
        END IF;
        IF publishing THEN
            IF fingerprint IS NULL OR fingerprint IS DISTINCT FROM OLD.release_manifest_sha256
               OR manifest IS DISTINCT FROM OLD.release_manifest OR NEW.publication_approval_status <> 'approved' THEN
                RAISE EXCEPTION 'invalid_release' USING ERRCODE = '55000';
            END IF;
            UPDATE public.knowledge_documents SET status = 'active'
            WHERE id = NEW.document_id AND status IN ('draft','active');
            IF NOT FOUND THEN RAISE EXCEPTION 'inactive_document' USING ERRCODE = '55000'; END IF;
        ELSIF fingerprint IS DISTINCT FROM OLD.release_manifest_sha256 THEN
            NEW.publication_approval_status := 'pending_review';
        END IF;
        NEW.release_manifest := manifest;
        NEW.release_manifest_sha256 := fingerprint;
        RETURN NEW;
    END $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.check_knowledge_release() FROM PUBLIC")
    op.execute("""
    CREATE TRIGGER check_knowledge_release BEFORE UPDATE OF transcription_review_status,
        license_use_status, safety_approval_status, security_privacy_approval_status,
        publication_status ON public.document_versions
    FOR EACH ROW EXECUTE FUNCTION public.check_knowledge_release()
    """)
    op.execute("""
    CREATE TRIGGER verify_publication_decision BEFORE UPDATE OF publication_approval_status
    ON public.document_versions FOR EACH ROW EXECUTE FUNCTION public.check_knowledge_release()
    """)


def downgrade():
    bind = _target()
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM document_versions WHERE release_manifest IS NOT NULL)")):
        raise RuntimeError("Cannot drop release evidence")
    op.execute("DROP TRIGGER verify_publication_decision ON public.document_versions")
    op.execute("DROP TRIGGER check_knowledge_release ON public.document_versions")
    op.execute("DROP FUNCTION public.check_knowledge_release()")
    op.drop_column("document_versions", "release_manifest")

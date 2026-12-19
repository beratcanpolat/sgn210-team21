"""Approved-manual retrieval for Ender-3 V3 SE diagnosis."""
import re
import unicodedata
import uuid
from sqlalchemy import text
from .dify_client import DifyAPIError, call_dify_chatflow


SUPPORTED_PRINTER_MODEL_CODES = frozenset({"ender-3-v3-se"})

_PRIVATE_DATA = re.compile(
    r"""(?:\b(?:api[ _-]?key|access[ _-]?token|password|parola|şifre|api anahtarı)\b["']?\s*(?:[:=]\s*|\s+)|\bbearer\s+)(?:".*?"|'.*?'|[^\r\n]+)"""
    r"|\b(?:app-|sk-|ghp_|github_pat_|AIza)[\w.-]{10,}"
    r"|[\w.%+-]{1,128}@[\w.-]+\.\w+"
    r"|(?<!\w)\+?(?:\d[ ().-]{0,3}){9,14}\d(?!\w)",
    re.IGNORECASE,
)

SAFETY_TERMS = (
    "smoke", "fire", "electric shock", "shock", "spark", "sparking",
    "burning smell", "burning", "burnt", "short circuit", "power supply",
    "mains", "voltage",
    "duman", "yangın", "elektrik çarp", "elektrik arıza", "kıvılcım",
    "yanık kokusu", "yanık", "kısa devre"
)

RETRIEVAL_SQL = text("""
WITH latest_approvals AS (
    SELECT DISTINCT ON (document_version_id, approval_type)
        id, document_version_id, approval_type, decision,
        subject_sha256, expires_at, revoked_at
    FROM document_approval_decisions
    ORDER BY document_version_id, approval_type, decided_at DESC, id DESC
)
SELECT
    c.id AS chunk_id,
    c.source_text AS source_text,
    c.content_sha256 AS chunk_sha256,
    d.title AS document_title,
    d.manufacturer AS manufacturer,
    v.source_sha256 AS source_sha256,
    v.release_manifest_sha256 AS manifest_sha256,
    p.physical_page_number AS physical_page,
    p.printed_page_label AS printed_page,
    cp.source_locator AS source_locator
FROM document_chunks c
JOIN document_versions v
    ON v.id = c.document_version_id
JOIN knowledge_documents d
    ON d.id = v.document_id
JOIN document_review_items ri
    ON ri.document_chunk_id = c.id
   AND ri.document_version_id = c.document_version_id
JOIN document_chunk_pages cp
    ON cp.chunk_id = c.id
   AND cp.document_version_id = c.document_version_id
JOIN document_pages p
    ON p.id = cp.document_page_id
   AND p.document_version_id = cp.document_version_id
JOIN latest_approvals la_license
    ON la_license.document_version_id = v.id
   AND la_license.approval_type = 'license_use'
JOIN latest_approvals la_safety
    ON la_safety.document_version_id = v.id
   AND la_safety.approval_type = 'safety'
JOIN latest_approvals la_security
    ON la_security.document_version_id = v.id
   AND la_security.approval_type = 'security_privacy'
JOIN latest_approvals la_publication
    ON la_publication.document_version_id = v.id
   AND la_publication.approval_type = 'publication'
WHERE d.status = 'active'
  AND d.source_classification = 'manufacturer'
  AND d.document_type = 'manufacturer_manual'
  AND d.printer_model_code = :model_code
  AND v.processing_status = 'extracted'
  AND v.transcription_review_status = 'approved'
  AND v.license_use_status = 'approved_for_internal_use'
  AND v.safety_approval_status = 'approved'
  AND v.security_privacy_approval_status = 'approved'
  AND v.publication_approval_status = 'approved'
  AND v.publication_status = 'published'
  AND v.withdrawn_at IS NULL
  AND v.release_manifest_sha256 IS NOT NULL
  AND encode(sha256(convert_to(v.release_manifest::text, 'UTF8')), 'hex') = v.release_manifest_sha256
  AND v.release_manifest->>'version' = v.id::text
  AND v.release_manifest->>'source' = v.source_sha256
  AND v.release_manifest->'approvals'->>'license_use' = la_license.id::text
  AND v.release_manifest->'approvals'->>'safety' = la_safety.id::text
  AND v.release_manifest->'approvals'->>'security_privacy' = la_security.id::text
  AND v.release_manifest->'chunks'->(c.id::text)->>'hash' = c.content_sha256
  AND v.release_manifest->'chunks'->(c.id::text)->>'page' = p.id::text
  AND v.release_manifest->'chunks'->(c.id::text)->>'number' = p.physical_page_number::text
  AND v.release_manifest->'chunks'->(c.id::text)->>'locator' = cp.source_locator
  AND encode(sha256(convert_to(c.source_text, 'UTF8')), 'hex') = c.content_sha256
  AND ri.item_type = 'chunk'
  AND c.review_status = 'approved'
  AND ri.review_status = 'approved'
  AND ri.content_sha256 = c.content_sha256
  AND p.review_status = 'approved'
  AND EXISTS (
      SELECT 1
      FROM document_review_decisions rd
      WHERE rd.review_item_id = ri.id
        AND rd.decision = 'approved'
        AND rd.content_sha256 = ri.content_sha256
        AND v.release_manifest->'reviews'->(ri.id::text)->>0 = rd.id::text
        AND rd.id = (
            SELECT newest.id
            FROM document_review_decisions newest
            WHERE newest.review_item_id = ri.id
            ORDER BY newest.decided_at DESC, newest.id DESC
            LIMIT 1
        )
  )
  AND la_license.decision = 'approved'
  AND la_license.subject_sha256 = v.source_sha256
  AND la_license.revoked_at IS NULL
  AND (la_license.expires_at IS NULL OR la_license.expires_at > now())
  AND la_safety.decision = 'approved'
  AND la_safety.subject_sha256 = v.source_sha256
  AND la_safety.revoked_at IS NULL
  AND (la_safety.expires_at IS NULL OR la_safety.expires_at > now())
  AND la_security.decision = 'approved'
  AND la_security.subject_sha256 = v.source_sha256
  AND la_security.revoked_at IS NULL
  AND (la_security.expires_at IS NULL OR la_security.expires_at > now())
  AND la_publication.decision = 'approved'
  AND la_publication.subject_sha256 = v.release_manifest_sha256
  AND la_publication.revoked_at IS NULL
  AND (la_publication.expires_at IS NULL OR la_publication.expires_at > now())
ORDER BY d.title, c.sequence_number, p.physical_page_number
""")


def _abstain(reason: str, answer: str) -> dict:
    return {
        "status": "needs_human_review",
        "answer": answer,
        "evidence": [],
        "escalation_reason": reason,
    }


_STOP = set("the and are does how why can for when not with that this printer problem problems "
            "issue ender creality cause causes possible description what using yazıcı yazıcım neden "
            "sorun sorunları nasıl benim için bir oluyor yapıyor var".split())
_TERMS = {
    "filaments": "filament", "ekstrüzyon": "extrusion", "yetersiz": "insufficient",
    "az": "insufficient", "ilk": "first", "katman": "layer", "katmanda": "layer",
    "katmanın": "layer", "tabla": "bed", "tablaya": "bed", "yatak": "bed",
    "yapışmıyor": "adhesion", "adhere": "adhesion", "çarpılma": "warping",
    "kalkıyor": "warping", "kıvrılıyor": "warping", "üst": "top", "üstünde": "top",
    "boşluklar": "gaps", "boşluk": "gaps", "delik": "holes", "delikler": "holes",
    "hafıza": "memory", "bellek": "memory", "kart": "card", "kartı": "card",
    "kartını": "card", "kayış": "belts", "kayışlar": "belts", "belt": "belts",
    "gevşek": "loose", "sıcaklık": "temperature", "temperatures": "temperature",
    "nozul": "nozzle", "stringing": "draping", "ipliklenme": "draping",
    "stick": "adhesion", "sticks": "adhesion", "stuck": "adhesion",
    "adhere": "adhesion", "adheres": "adhesion", "adhesion": "adhesion",
    "gap": "leveling", "uneven": "leveling", "bed": "leveling",
    "clog": "jamming", "clogged": "jamming", "jam": "jamming", "jammed": "jamming",
    "insuficient": "insufficient", "extrude": "extrusion", "extruding": "extrusion",
}


def _tokens(value: str) -> set[str]:
    value = unicodedata.normalize("NFKC", value).casefold().replace("\u0307", "")
    value = re.sub(
        r"\b(?:no extrusion|filament(?:s)? (?:\u00e7\u0131km\u0131yor|\u00e7\u0131karm\u0131yor|gelmiyor|not coming out))\b",
        "noextrusion filament extrusion",
        value,
    )
    value = re.sub(r"\b(?:first layer|build surface|bed adhesion|not stick\w*)\b", "adhesion leveling", value)
    words = (_TERMS.get(w, w) for w in re.findall(r"[a-z0-9\u011f\u00fc\u015f\u00f6\u00e7\u0131]+", value))
    return {w for w in words if len(w) > 2 and w not in _STOP and not w.isdigit()}


def _score(query, source):
    terms = _tokens(source)
    common = query & terms
    if not common:
        return 0
    strong = common & {"warping", "draping", "noextrusion", "leveling", "jamming", "adhesion", "extrusion", "nozzle"}
    if len(common) * 3 < len(query) and not strong:
        return 0
    symptom = source.casefold().partition("possible causes:")[0]
    return len(common) * 2 + len(query & _tokens(symptom)) + 3 * int("noextrusion" in common) + 2 * int(bool(strong))


def _context(evidence):
    parts, sent = [], []
    for item in evidence:
        page = item["physical_page"]
        if not isinstance(page, int) or page < 1 or not item["excerpt"].strip():
            continue
        part = (f"Source ID: {item['source_id']}\nPage: {page}\n"
                f"Approved excerpt:\n{item['excerpt']}")
        if len("\n\n---\n\n".join([*parts, part])) <= 18000:
            parts.append(part)
            sent.append(item)
    return "\n\n---\n\n".join(parts), sent


def _verified_answer(result, sent):
    if result.get("resources"):
        return None
    raw_answer = (result.get("answer") or "").strip()
    cleaned = re.sub(r"^`+|`+$", "", raw_answer).strip()
    cleaned = re.sub(r"^source\s*id\s*:\s*", "", cleaned, flags=re.IGNORECASE).strip()
    for item in sent:
        source = item["excerpt"]
        sid = str(item["source_id"]).strip()
        if cleaned == sid or cleaned.lower() == sid.lower():
            return source, item
        if " ".join(cleaned.split()) == " ".join(source.split()):
            return source, item
    return None


def diagnose_fault(db, text_input: str, printer_model_code: object = None, user_id: str | None = None) -> dict:
    if not isinstance(printer_model_code, str) or printer_model_code not in SUPPORTED_PRINTER_MODEL_CODES:
        return _abstain(
            "unsupported_printer_model",
            "This printer model is not supported. No diagnosis was produced; request human review."
        )

    normalized = re.sub(r"\s+", " ", text_input.casefold()).strip()
    if any(term in normalized for term in SAFETY_TERMS):
        return _abstain(
            "safety_sensitive",
            "Safety-sensitive issue detected. Stop using the printer, keep away from exposed electrical parts, and request qualified human assistance. No repair action has been taken."
        )

    safe_query = _PRIVATE_DATA.sub(" ", unicodedata.normalize("NFKC", text_input)).strip()
    query_tokens = _tokens(safe_query)
    if not query_tokens:
        return _abstain(
            "insufficient_evidence",
            "I do not have sufficient approved evidence to diagnose this fault. Please provide more details or request human review."
        )

    rows = db.execute(
        RETRIEVAL_SQL, {"model_code": printer_model_code}
    ).mappings().all()

    ranked = []
    for row in rows:
        source_text = row["source_text"] or ""
        score = _score(query_tokens, source_text)
        if score:
            ranked.append((score, row))

    ranked.sort(key=lambda item: (-item[0], str(item[1]["chunk_id"])))

    if not ranked:
        return _abstain(
            "insufficient_evidence",
            "I do not have sufficient approved manufacturer evidence to diagnose this fault. Please provide more details or request human review."
        )

    evidence = []
    seen = set()
    for _, row in ranked:
        chunk_id = str(row["chunk_id"])
        excerpt = row["source_text"].strip()
        # Never alter an approved excerpt or its provenance.
        if _PRIVATE_DATA.search(unicodedata.normalize("NFKC", excerpt)):
            continue
        if chunk_id in seen or any(item["excerpt"] == excerpt for item in evidence):
            continue
        seen.add(chunk_id)
        evidence.append({
            "source_id": chunk_id,
            "title": f'{row["manufacturer"]} — {row["document_title"]}',
            "physical_page": row["physical_page"],
            "printed_page": row.get("printed_page"),
            "source_locator": row["source_locator"],
            "source_sha256": row["source_sha256"],
            "manifest_sha256": row["manifest_sha256"],
            "chunk_sha256": row["chunk_sha256"],
            "label": "Approved manufacturer knowledge",
            "excerpt": excerpt,
        })
        if len(evidence) == 3:
            break

    approved_context, sent = _context(evidence)
    if not sent:
        return _abstain("insufficient_evidence", "No complete approved evidence is available.")

    try:
        dify_result = call_dify_chatflow(
            query=(safe_query + "\n\nSelect one relevant approved source. Return only its Source ID, "
                   "or NONE if the evidence is insufficient."),
            user_id=f"platform-{uuid.uuid4()}",
            approved_context=approved_context,
        )
    except DifyAPIError:
        return _abstain(
            "dify_unavailable",
            "The approved evidence was found, but the diagnosis service is currently unavailable. Please try again or request human review."
        )

    verified = _verified_answer(dify_result, sent)
    if not verified:
        return _abstain("insufficient_evidence", "The answer could not be verified. Request human review.")
    answer, cited = verified
    if any(term in answer.casefold() for term in SAFETY_TERMS):
        return _abstain("safety_sensitive", "Safety-sensitive evidence requires qualified human review.")
    return {
        "status": "answered",
        "answer": answer,
        "evidence": [cited],
        "escalation_reason": None,
    }

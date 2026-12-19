from types import SimpleNamespace
from uuid import uuid4

from app.modules.diagnosis.service import diagnose_fault
import app.modules.diagnosis.service as diagnosis_service


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


class FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = False

    def execute(self, statement, params):
        self.executed = True
        assert params["model_code"] == "ender-3-v3-se"
        return FakeResult(self.rows)


def fake_dify(query, user_id, approved_context):
    assert query
    assert user_id
    assert approved_context
    assert approved_context.startswith("Source ID: ")
    return {"answer": approved_context.splitlines()[0]}


def approved_chunk(text="First layer adhesion. Inspect the bed surface using the approved manual."):
    return {
        "chunk_id": uuid4(),
        "source_text": text,
        "chunk_sha256": "a" * 64,
        "document_title": "Test manual fixture",
        "manufacturer": "Test fixture only",
        "source_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
        "physical_page": 12,
        "source_locator": "page 12",
    }


def test_approved_manual_evidence_has_provenance(monkeypatch):
    monkeypatch.setattr(diagnosis_service, "call_dify_chatflow", fake_dify)
    db = FakeDB([approved_chunk()])
    result = diagnose_fault(
        db, "My first layer will not adhere to the bed", "ender-3-v3-se"
    )
    assert result["status"] == "answered"
    assert result["evidence"]
    assert result["evidence"][0]["physical_page"] == 12
    assert result["evidence"][0]["label"] == "Approved manufacturer knowledge"
    assert result["evidence"][0]["source_id"]
    assert "Inspect the bed surface" in result["answer"]
    assert result["answer"] == result["evidence"][0]["excerpt"]
    assert db.executed


def test_dify_unavailable(monkeypatch):
    def unavailable(**kwargs):
        raise diagnosis_service.DifyAPIError("simulated outage")

    monkeypatch.setattr(diagnosis_service, "call_dify_chatflow", unavailable)
    result = diagnose_fault(FakeDB([approved_chunk()]), "first layer adhesion", "ender-3-v3-se")
    assert result["status"] == "needs_human_review"
    assert result["escalation_reason"] == "dify_unavailable"
    assert result["evidence"] == []


def test_private_data_is_not_sent_to_dify(monkeypatch):
    def checked(**payload):
        assert payload["query"].splitlines()[0] == "first layer adhesion"
        assert "example.invalid" not in str(payload)
        return fake_dify(**payload)

    monkeypatch.setattr(diagnosis_service, "call_dify_chatflow", checked)
    for private in ("test@example.invalid", "+90 (555) 000 00 00", "12345678901",
                    "app-synthetic0000", "sk-synthetic0000", "Bearer dummy",
                    "API_KEY=synthetic", "şifre: dummy"):
        db = FakeDB([approved_chunk("first layer adhesion test@example.invalid"), approved_chunk()])
        result = diagnose_fault(db, "first layer adhesion " + private, "ender-3-v3-se",
                                user_id="user@example.invalid")
        assert result["status"] == "answered"


def test_heading_does_not_authorize_an_invented_instruction(monkeypatch):
    monkeypatch.setattr(diagnosis_service, "call_dify_chatflow", lambda **kw: {
        "answer": "Inspect the bed surface using the approved manual."})
    db = FakeDB([approved_chunk("First layer adhesion and bed surface inspection")])
    result = diagnose_fault(db, "My first layer will not adhere to the bed", "ender-3-v3-se")
    assert result["status"] == "needs_human_review" and not result["evidence"]


def test_unsupported_fault_abstains_without_evidence():
    db = FakeDB([approved_chunk()])
    result = diagnose_fault(
        db, "The screen shows an unknown code", "ender-3-v3-se"
    )
    assert result["status"] == "needs_human_review"
    assert result["evidence"] == []
    assert result["escalation_reason"] == "insufficient_evidence"


def test_no_approved_manual_chunks_abstains():
    db = FakeDB([])
    result = diagnose_fault(
        db, "My first layer will not adhere to the bed", "ender-3-v3-se"
    )
    assert result["status"] == "needs_human_review"
    assert result["evidence"] == []
    assert result["escalation_reason"] == "insufficient_evidence"


def test_safety_sensitive_fault_escalates_without_query():
    for prompt in (
        "There is smoke and a burning smell",
        "Power supply smells burnt and mainboard sparked",
        "Güç kaynağında yanık kokusu ve kısa devre var",
    ):
        db = FakeDB([approved_chunk()])
        result = diagnose_fault(db, prompt, "ender-3-v3-se")
        assert result["status"] == "needs_human_review"
        assert result["evidence"] == []
        assert result["escalation_reason"] == "safety_sensitive"
        assert not db.executed


def test_missing_or_unsupported_printer_model_abstains_without_query():
    for model_code in (None, "other-printer"):
        db = FakeDB([approved_chunk()])
        result = diagnose_fault(
            db, "My first layer will not adhere to the bed", model_code
        )
        assert result["status"] == "needs_human_review"
        assert result["evidence"] == []
        assert result["escalation_reason"] == "unsupported_printer_model"
        assert not db.executed

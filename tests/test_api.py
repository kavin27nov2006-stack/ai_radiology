import json

import pytest
from fastapi.testclient import TestClient

from medtrace_qa import api

from .conftest import FIXTURES
import yaml


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "AUDIT_PATH", tmp_path / "audit.jsonl")
    return TestClient(api.app)


def body(name, **extra):
    d = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text(encoding="utf-8"))
    return {"draft": d, **extra}


def test_ui_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "MedTrace AI" in r.text
    assert "not a medical accuracy score" in r.text


def test_templates(client):
    assert {"brain_ct", "brain_mri"} <= set(client.get("/api/templates").json())


def test_qa_endpoint(client):
    r = client.post("/api/qa", json=body("flipped_laterality")).json()
    assert r["blocking"] and r["completeness"]["missing"] == []
    assert client.post("/api/qa", json=body("clean_report")).json()["blocking"] == []


def test_signoff_refused_with_blocking_then_audited(client):
    r = client.post("/api/signoff", json=body("negation_reversal", signer="Dr X"))
    assert r.status_code == 409
    log = client.get("/api/audit").json()
    assert log[0]["action"] == "signoff_refused"


def test_signoff_ok_and_hash_chain(client):
    r = client.post("/api/signoff", json=body("clean_report", signer="Dr X"))
    assert r.status_code == 200 and r.json()["signed"]
    client.post("/api/audit", json={"action": "advisory_acknowledged"})
    rows = client.get("/api/audit").json()[::-1]
    assert [x["action"] for x in rows] == ["signoff", "advisory_acknowledged"]
    assert rows[1]["prev"] == rows[0]["hash"]


def test_signoff_requires_signer(client):
    assert client.post("/api/signoff", json=body("clean_report", signer="")).status_code == 422


def test_history_link_rejects_other_patient(client):
    items = [
        {"patient_id": "P-1001", "source": "Prior radiology report", "date": "2026-10-01",
         "text": "Left frontal hematoma measuring 8 mm. No midline shift."},
        {"patient_id": "P-2002", "source": "Clinical note", "date": "2026-09-01", "text": "Infarct."},
    ]
    r = client.post("/api/history/link", json={"patient_id": "p 1001", "items": items,
                    "current_text": "Left frontal hematoma measuring 12 mm."}).json()
    assert [h["id"] for h in r["linked"]] == ["H1"] and r["linked"][0]["source"] == "Prior radiology report"
    assert len(r["rejected"]) == 1 and "P-2002" in r["rejected"][0]["reason"]
    assert r["changes"][0]["direction"] == "larger" and r["changes"][0]["delta_mm"] == 4.0
    assert any(x["action"] == "history_rejected" for x in client.get("/api/audit").json())


def test_draft_keeps_history_separate(client):
    linked = client.post("/api/history/link", json={"patient_id": "P1", "items": [
        {"patient_id": "P1", "source": "Referral", "date": "2026-01-01", "text": "Prior infarct in the right MCA territory."}]}).json()["linked"]
    s = client.post("/api/draft", json={"observations": ["left frontal hematoma measuring 12 mm", "no midline shift"],
                    "study_metadata": {"series_descriptions": ["Axial NCCT Brain"]}, "linked": linked}).json()["sections"]
    assert "infarct" not in s["Findings"].lower() and "infarct" not in s["Impression"].lower()
    assert "infarct" in s["Comparison"].lower() and "[H1" in s["Comparison"]
    assert s["Technique"].startswith("Series reviewed")
    qa = client.post("/api/qa", json={"draft": {"sections": s}}).json()
    assert qa["blocking"] == []


def test_urgent_channel_independent_of_draft(client):
    r = client.post("/api/urgent", json={"observations": ["acute subdural hematoma", "no midline shift"]}).json()
    assert [a["term"] for a in r["alerts"]] == ["subdural hematoma"] and "Unverified" in r["alerts"][0]["message"]
    assert client.post("/api/urgent", json={"observations": ["no hemorrhage"]}).json()["alerts"] == []
    assert sum(x["action"] == "urgent_alert" for x in client.get("/api/audit").json()) == 1


def test_voice_meaning_change_requires_confirmation_flag(client):
    d = {"sections": {"Findings": "Left frontal hematoma measuring 12 mm.", "Impression": "Left frontal hematoma."}}
    p = client.post("/api/voice/edit", json={"draft": d, "command": "change lift to write in findings"}).json()
    assert p["ok"] and p["changes_meaning"] and "Right" in p["new_text"]
    p = client.post("/api/voice/edit", json={"draft": d, "command": "replace twelve millimetre with fifteen millimetre in findings"}).json()
    assert p["changes_meaning"] and "15 mm" in p["new_text"]
    d2 = {"sections": {"Findings": "Hematoma on Axial CT."}}
    p = client.post("/api/voice/edit", json={"draft": d2, "command": "change Axial CT to Axial NCCT in findings"}).json()
    assert p["ok"] and not p["changes_meaning"]
    assert not client.post("/api/voice/edit", json={"draft": d2, "command": "dance"}).json()["ok"]


def test_summary_only_after_signoff_and_not_after_edit(client):
    d = yaml.safe_load((FIXTURES / "clean_report.yaml").read_text(encoding="utf-8"))
    assert client.post("/api/summary", json={"draft": d}).status_code == 409  # not signed yet
    assert client.post("/api/signoff", json={"draft": d, "signer": "Dr X"}).status_code == 200
    s = client.post("/api/summary", json={"draft": d})
    assert s.status_code == 200 and s.json()["ok"] and "does not replace the report" in s.json()["note"]
    d["sections"]["Impression"] += " Edited."
    assert client.post("/api/summary", json={"draft": d}).status_code == 409  # edited after sign-off

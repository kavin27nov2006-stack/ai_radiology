"""FastAPI app: QA endpoint, sign-off gate, audit log, and the web UI.

Local only. Run:  python -m medtrace_qa.api   ->  http://127.0.0.1:8765
The server re-runs QA at sign-off; it never trusts the client's flag list.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import drafting, history, summary, urgent, voice
from .checks.completeness_check import TEMPLATE_DIR
from .config import QAConfig
from .engine import run_qa
from .models import QAResult, ReportDraft, StudyMetadata

WEB_DIR = Path(__file__).resolve().parent / "web"
AUDIT_PATH = Path(os.environ.get("MEDTRACE_AUDIT", "audit_log.jsonl"))
_lock = threading.Lock()

app = FastAPI(title="MedTrace QA", version="0.1.0")


class QARequest(BaseModel):
    draft: ReportDraft
    config: QAConfig = Field(default_factory=QAConfig)


class SignoffRequest(QARequest):
    signer: str = Field(min_length=1, max_length=120)
    acknowledged_advisory: list[str] = Field(default_factory=list)


class AuditRequest(BaseModel):
    action: str = Field(min_length=1, max_length=60)
    detail: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="radiologist", max_length=120)


def _digest(draft: ReportDraft) -> str:
    """Hash of the report text only (sections), so metadata tweaks do not unsign it."""
    return hashlib.sha256(json.dumps(draft.sections, sort_keys=True).encode()).hexdigest()


def _signed_path() -> Path:
    return AUDIT_PATH.with_name(AUDIT_PATH.stem + "_signed.jsonl")


_alerted: set[tuple] = set()


def _append(action: str, actor: str, detail: dict) -> dict:
    """Append-only, hash-chained JSONL: each entry commits to the previous one."""
    with _lock:
        prev = "0" * 64
        if AUDIT_PATH.exists():
            lines = AUDIT_PATH.read_text(encoding="utf-8").strip().splitlines()
            if lines:
                prev = json.loads(lines[-1])["hash"]
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": action,
            "actor": actor,
            "detail": detail,
            "prev": prev,
        }
        entry["hash"] = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
        with open(AUDIT_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/templates")
def templates() -> list[str]:
    return sorted(p.stem for p in TEMPLATE_DIR.glob("*.yaml"))


@app.post("/api/qa", response_model=QAResult)
def qa(req: QARequest) -> QAResult:
    return run_qa(req.draft, req.config)


@app.post("/api/signoff")
def signoff(req: SignoffRequest) -> dict:
    result = run_qa(req.draft, req.config)
    if result.blocking:
        _append(
            "signoff_refused", req.signer,
            {"blocking": [f.check_id for f in result.blocking], "draft_sha256": _digest(req.draft)},
        )
        raise HTTPException(409, detail={"error": "blocking flags remain", "blocking": len(result.blocking)})
    with _lock, open(_signed_path(), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"sha256": _digest(req.draft), "signer": req.signer, "sections": req.draft.sections}) + "\n")
    entry = _append(
        "signoff", req.signer,
        {
            "draft_sha256": _digest(req.draft),
            "advisory_open": len(result.advisory),
            "advisory_acknowledged": req.acknowledged_advisory,
            "template": req.config.template,
        },
    )
    return {"signed": True, "entry": entry}


class HistoryRequest(BaseModel):
    patient_id: str = Field(min_length=1)
    items: list[history.HistoryItem] = Field(default_factory=list)
    current_text: str = ""


@app.post("/api/history/link")
def history_link(req: HistoryRequest) -> dict:
    res = history.link(req.patient_id, req.items)
    res["changes"] = history.changes(res["linked"], req.current_text) if req.current_text.strip() else []
    for r in res["rejected"]:
        _append("history_rejected", "system", {"id": r["id"], "reason": r["reason"]})
    return res


class DraftRequest(BaseModel):
    observations: list[str]
    study_metadata: StudyMetadata | None = None
    template: str = "brain_ct"
    linked: list[dict] = Field(default_factory=list)


@app.post("/api/draft")
def make_draft(req: DraftRequest) -> dict:
    d = drafting.generate(req.observations, req.study_metadata, req.template, req.linked)
    return {"sections": d.sections}


class UrgentRequest(BaseModel):
    observations: list[str]


@app.post("/api/urgent")
def urgent_scan(req: UrgentRequest) -> dict:
    """Parallel channel: independent of drafting and QA."""
    alerts = urgent.scan(req.observations)
    for a in alerts:
        key = (a["term"], a["sentence"].strip().lower())
        if key not in _alerted:
            _alerted.add(key)
            _append("urgent_alert", "system", {"term": a["term"], "sentence": a["sentence"]})
    return {"alerts": alerts}


class VoiceRequest(BaseModel):
    draft: ReportDraft
    command: str


@app.post("/api/voice/edit")
def voice_edit(req: VoiceRequest) -> dict:
    return voice.propose(req.draft, req.command)


class SummaryRequest(BaseModel):
    draft: ReportDraft


@app.post("/api/summary")
def patient_summary(req: SummaryRequest) -> dict:
    """Only from a signed report. Text edited after sign-off is refused."""
    want = _digest(req.draft)
    path = _signed_path()
    rec = None
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["sha256"] == want:
                rec = r
    if rec is None:
        raise HTTPException(409, detail="Report is not signed, or was changed after sign-off.")
    out = summary.summarize(rec["sections"])
    _append("summary_generated", rec["signer"], {"draft_sha256": want})
    return out


@app.post("/api/audit")
def audit(req: AuditRequest) -> dict:
    return _append(req.action, req.actor, req.detail)


@app.get("/api/audit")
def audit_list(limit: int = 100) -> list[dict]:
    if not AUDIT_PATH.exists():
        return []
    lines = AUDIT_PATH.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(x) for x in lines[-max(1, min(limit, 1000)):]][::-1]


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("MEDTRACE_PORT", "8765")))  # localhost only: no patient data off the box


if __name__ == "__main__":
    main()

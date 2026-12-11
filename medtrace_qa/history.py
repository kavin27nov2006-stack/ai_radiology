"""History linking with provenance + 'what changed since prior'.

Rule-based. Every fact keeps its source item, source type, date and character span,
so the radiologist can see where it came from. Items for another patient are rejected,
never silently merged. History is context only: it is never written into Findings.
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel

from .checks.measurement_check import records
from .nlp import analyse
from .text import sentence_index, sentence_spans


class HistoryItem(BaseModel):
    patient_id: str
    study_id: str | None = None
    source: str  # e.g. "Prior radiology report", "Referral", "Clinical note", "Discharge summary"
    date: str | None = None
    text: str
    id: str | None = None


def norm_pid(x: str) -> str:
    return re.sub(r"[\s_-]+", "", x or "").upper()


def _parse_date(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "").strip())
    except ValueError:
        return None


def _facts(text: str) -> list[dict]:
    spans = sentence_spans(text)
    seen, out = set(), []
    for e in analyse(text):
        i = sentence_index(spans, e.start)
        if i is None:
            continue
        a, b = spans[i]
        key = (e.canonical, a)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "term": e.canonical,
            "status": "negated" if e.negex else "asserted",
            "sentence": text[a:b],
            "char_span": [a, b],
        })
    return out


def _measures(text: str) -> list[dict]:
    out = []
    for r in records(text):
        hi = max(d[1] for d in r.meas.dims)
        lo = max(d[0] for d in r.meas.dims)
        out.append({
            "head": r.head,
            "text": text[r.meas.start:r.meas.end],
            "mm": round((hi + lo) / 2, 1),
            "char_span": [r.meas.start, r.meas.end],
        })
    return out


def link(patient_id: str, items: list[HistoryItem]) -> dict:
    linked, rejected = [], []
    today = date.today()
    for n, it in enumerate(items, 1):
        iid = it.id or f"H{n}"
        if norm_pid(it.patient_id) != norm_pid(patient_id):
            rejected.append({
                "id": iid, "source": it.source, "date": it.date, "patient_id": it.patient_id,
                "reason": f"Belongs to patient '{it.patient_id}', not '{patient_id}'. Not linked.",
            })
            continue
        d = _parse_date(it.date)
        warnings = []
        if it.date and d is None:
            warnings.append("Date not in YYYY-MM-DD form.")
        if not it.date:
            warnings.append("Undated.")
        if d and d > today:
            warnings.append("Date is in the future.")
        linked.append({
            "id": iid,
            "patient_id": it.patient_id,
            "study_id": it.study_id,
            "source": it.source,
            "date": it.date,
            "warnings": warnings,
            "text": it.text,
            "facts": _facts(it.text),
            "measurements": _measures(it.text),
        })
    linked.sort(key=lambda x: (_parse_date(x["date"]) is None, _parse_date(x["date"]) or date.max))
    return {"linked": linked, "rejected": rejected}


def changes(linked: list[dict], current_text: str) -> list[dict]:
    """What changed since the latest prior that mentions the same thing.
    For the radiologist's review; not a diagnosis."""
    out: list[dict] = []
    cur_m = {}
    for r in records(current_text):
        cur_m.setdefault(r.head, []).append(r)
    for head, rs in cur_m.items():
        if len(rs) != 1:
            continue
        for it in reversed(linked):  # newest first
            pm = [m for m in it["measurements"] if m["head"] == head]
            if len(pm) == 1:
                now = rs[0]
                now_mm = round((max(d[1] for d in now.meas.dims) + max(d[0] for d in now.meas.dims)) / 2, 1)
                delta = round(now_mm - pm[0]["mm"], 1)
                out.append({
                    "kind": "measurement", "term": head,
                    "prior": pm[0]["text"], "now": current_text[now.meas.start:now.meas.end],
                    "delta_mm": delta,
                    "direction": "larger" if delta > 0.5 else "smaller" if delta < -0.5 else "similar",
                    "source": it["source"], "date": it["date"], "item_id": it["id"],
                })
                break
    cur_s: dict[str, set[str]] = {}
    for e in analyse(current_text):
        cur_s.setdefault(e.canonical, set()).add("negated" if e.negex else "asserted")
    for term, st in cur_s.items():
        if len(st) != 1:
            continue
        for it in reversed(linked):
            ps = {f["status"] for f in it["facts"] if f["term"] == term}
            if len(ps) == 1:
                if ps != st:
                    out.append({
                        "kind": "status", "term": term,
                        "prior": next(iter(ps)), "now": next(iter(st)),
                        "source": it["source"], "date": it["date"], "item_id": it["id"],
                    })
                break
    return out

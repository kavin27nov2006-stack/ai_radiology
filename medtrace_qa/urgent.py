"""Urgent finding alerts: a separate channel that does not depend on the draft.

Scans scan observations directly. Errs on the side of alerting: hedged or
ambiguous mentions still alert. An alert is never written into the report and is
always labelled suspected and unverified.
"""
from __future__ import annotations

from .nlp import analyse
from .text import sentence_index, sentence_spans

CRITICAL = {
    "hemorrhage", "intracranial hemorrhage", "intraparenchymal hemorrhage", "subdural hematoma",
    "epidural hematoma", "subarachnoid hemorrhage", "intraventricular hemorrhage", "hematoma",
    "midline shift", "herniation", "hydrocephalus", "mass effect",
}


def scan(texts: list[str]) -> list[dict]:
    alerts, seen = [], set()
    for i, text in enumerate(texts):
        spans = sentence_spans(text)
        for e in analyse(text):
            if e.canonical not in CRITICAL or e.negex:
                continue
            k = sentence_index(spans, e.start)
            a, b = spans[k] if k is not None else (0, len(text))
            key = (e.canonical, text[a:b].strip().lower())
            if key in seen:
                continue
            seen.add(key)
            alerts.append({
                "term": e.canonical,
                "sentence": text[a:b],
                "observation_index": i,
                "message": f"SUSPECTED critical finding: {e.canonical}. Unverified. Not entered in the report.",
            })
    return alerts

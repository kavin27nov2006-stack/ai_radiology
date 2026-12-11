"""Plain-language patient summary. Built only from a SIGNED report.

Rule-based glossary: negations and sides are kept as written. It explains the
signed report; it never replaces it and adds no new clinical content.
"""
from __future__ import annotations

import re

from .models import ReportDraft
from .text import find_section, sentence_spans

_GLOSSARY = [
    ("intracranial hemorrhage", "bleeding inside the skull"),
    ("intraparenchymal hemorrhage", "bleeding inside the brain tissue"),
    ("subarachnoid hemorrhage", "bleeding in the space around the brain"),
    ("intraventricular hemorrhage", "bleeding inside the fluid spaces of the brain"),
    ("subdural hematoma", "collection of blood between the brain and its outer covering"),
    ("epidural hematoma", "collection of blood between the skull and the brain's outer covering"),
    ("hematoma", "a collection of blood"),
    ("hemorrhage", "bleeding"),
    ("infarct", "an area of brain tissue damaged by a blocked blood supply"),
    ("midline shift", "a sideways shift of the brain's centre line"),
    ("mass effect", "pressure on nearby brain tissue"),
    ("hydrocephalus", "a build-up of fluid in the brain's cavities"),
    ("herniation", "brain tissue pushed out of its usual position"),
    ("edema", "swelling"),
    ("lesion", "an abnormal area"),
    ("mass", "an abnormal lump"),
    ("tumor", "a growth"),
    ("fracture", "a broken bone"),
    ("aneurysm", "a bulge in a blood vessel wall"),
    ("cyst", "a fluid-filled sac"),
    ("atrophy", "shrinkage of tissue"),
    ("hyperdense", "brighter than normal on the scan"),
    ("acute", "recent"),
    ("chronic", "long-standing"),
]
_MAP = {k: v for k, v in _GLOSSARY}
_RX = re.compile(
    r"\b(" + "|".join(re.escape(k) for k, _ in sorted(_GLOSSARY, key=lambda kv: -len(kv[0]))) + r")(?:s|es)?\b", re.I
)

NOTE = ("This is a plain-language explanation of your signed radiology report. It does not replace the report. "
        "Please discuss the results with your doctor.")


def _plain(sentence: str) -> str:
    return _RX.sub(lambda m: f"{m.group(0)} ({_MAP[m.group(1).lower()]})", sentence)


def summarize(sections: dict[str, str]) -> dict:
    d = ReportDraft(sections=sections)
    src = find_section(d, "impression")
    if not src or not src.text.strip():
        src = find_section(d, "findings")
    if not src or not src.text.strip():
        return {"ok": False, "message": "Signed report has no Impression or Findings to summarise."}
    pts = [_plain(src.text[a:b]) for a, b in sentence_spans(src.text)]
    return {"ok": True, "source_section": src.name, "points": pts, "note": NOTE}

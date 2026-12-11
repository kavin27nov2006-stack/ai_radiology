"""Template-compliant first draft from scan observations. Rule-based, no LLM.

Current-scan observations go to Findings/Impression. History goes to a separate
'Comparison' section, labelled as context with provenance. The two never mix.
(A later module can feed observations from an imaging model or a local LLM.)
"""
from __future__ import annotations

import re

from .checks.completeness_check import load_template
from .models import ReportDraft, StudyMetadata
from .nlp import analyse


def _sentence(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip())
    if not s:
        return ""
    s = s[0].upper() + s[1:]
    return s if s[-1] in ".!?" else s + "."


def generate(observations: list[str], meta: StudyMetadata | None, template: str, linked: list[dict]) -> ReportDraft:
    obs = [_sentence(o) for o in observations if o.strip()]
    tpl = load_template(template)
    sections = {name: "" for name in tpl["required_sections"]}

    if meta and meta.series_descriptions:
        sections["Technique"] = "Series reviewed: " + "; ".join(meta.series_descriptions) + "."
    sections["Findings"] = "\n".join(obs)

    asserted = [o for o in obs if any(not e.negex for e in analyse(o))]
    if asserted:
        sections["Impression"] = "\n".join(asserted)
    elif obs:
        sections["Impression"] = "No acute abnormality identified among the recorded observations."

    if linked:
        lines = ["Historical context (not observations from this scan):"]
        for it in linked:
            facts = [f["sentence"] for f in it["facts"] if f["status"] == "asserted"][:2]
            body = " ".join(dict.fromkeys(facts)) or "No coded findings extracted."
            lines.append(f"[{it['id']} · {it['source']} · {it['date'] or 'undated'}] {body}")
        sections["Comparison"] = "\n".join(lines)
    return ReportDraft(sections=sections, study_metadata=meta)

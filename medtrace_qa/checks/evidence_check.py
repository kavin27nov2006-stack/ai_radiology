"""Evidence check (ADVISORY): a finding sentence that references no series or
sequence present in study_metadata.series_descriptions.

No series list in the metadata -> nothing to check against -> no flags.
"""
from __future__ import annotations

import re

from ..models import Flag, ReportDraft, Severity
from ..nlp import analyse
from ..registry import register
from ..text import find_section, sentence_index, sentence_spans
from ..utils import make_flag, never_raise

CHECK_ID = "evidence"

_GENERIC = {
    "ax", "axial", "sag", "sagittal", "cor", "coronal", "series", "se", "ser", "ct", "mr", "mri", "head",
    "brain", "thin", "thick", "routine", "standard", "recon", "image", "images", "mm", "with", "without",
    "and", "the", "of", "w", "wo", "c", "plus", "pre", "post", "contrast", "non", "noncontrast",
}


def _tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def _series_keys(descs: list[str]) -> list[str]:
    keys: list[str] = []
    for d in descs:
        toks = _tokens(d)
        if not toks:
            continue
        keys.append(" ".join(toks))
        keys.extend(t for t in toks if t not in _GENERIC)
    return list(dict.fromkeys(keys))


@register(CHECK_ID)
@never_raise(CHECK_ID)
def run(draft: ReportDraft, config=None) -> list[Flag]:
    meta = draft.study_metadata
    if not meta or not meta.series_descriptions:
        return []
    keys = _series_keys(meta.series_descriptions)
    if not keys:
        return []
    f = find_section(draft, "findings")
    if not f:
        return []
    spans = sentence_spans(f.text)
    finding_sentences: set[int] = set()
    for ent in analyse(f.text):
        if ent.negex:
            continue  # a negative statement needs no series reference
        idx = sentence_index(spans, ent.start)
        if idx is not None:
            finding_sentences.add(idx)
    flags: list[Flag] = []
    for idx in sorted(finding_sentences):
        s, e = spans[idx]
        padded = " " + " ".join(_tokens(f.text[s:e])) + " "
        if any(f" {k} " in padded for k in keys):
            continue
        flags.append(
            make_flag(
                CHECK_ID,
                Severity.ADVISORY,
                "Finding does not reference any series in this study.",
                f.name,
                f.text,
                s,
                e,
                suggestion="Name the series or sequence the finding is seen on, e.g. "
                + repr(meta.series_descriptions[0]) + ".",
            )
        )
    return flags

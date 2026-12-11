"""Negation check (BLOCKING): entity negated in Findings but asserted in
Impression, or the reverse.

negspacy (NegEx) resolves assertion. Anything ambiguous is dropped, never flagged:
hedged, historical, pseudo-negated, double-negated, or mixed within a section.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import Flag, ReportDraft, Severity
from ..nlp import analyse
from ..registry import register
from ..text import find_section, sentence_index, sentence_spans
from ..utils import make_flag, never_raise

CHECK_ID = "negation"

NEGATED, ASSERTED = "negated", "asserted"

_UNCERTAIN = re.compile(
    r"\b(?:possible|possibly|probable|probably|likely|unlikely|suspect(?:ed)?|suspicious|questionable|"
    r"equivocal|may|might|could|cannot|can\s?not|can't|unable|excluded?|ruled|rule|differential|"
    r"versus|vs|consider|correlate|question)\b|\?",
    re.I,
)
_HISTORICAL = re.compile(
    r"\b(?:prior|previous(?:ly)?|history|h/o|chronic|old|remote|known|resolved|resolution|resolving|"
    r"subacute|healed|post[- ]?(?:operative|surgical|treatment|op)|status|s/p|interval|compared|"
    r"comparison|since|stable|unchanged|new|persist\w*|improv\w*|worsen\w*|increas\w*|decreas\w*|"
    r"progress\w*|evolv\w*|residual|recurren\w*)\b",
    re.I,
)
# "no change", "not only": NegEx cue words that do not negate the entity.
_PSEUDO = re.compile(
    r"\bno\s+(?:(?:significant|interval|appreciable|definite|obvious)\s+)*"
    r"(?:change|increase|decrease|progression|enlargement|growth|interval)\b|"
    r"\bnot\s+(?:only|certain|necessarily)\b",
    re.I,
)
# "no ... absent", "not without", "no evidence of absence": two cues stacked in one clause.
_DOUBLE_NEG = re.compile(
    r"\b(?:no|not|without|never)[ \t]+(?:[\w-]+[ \t]+){0,4}?"
    r"(?:absent|absence|negative|not|without|lack(?:ing)?|free[ \t]+of)\b",
    re.I,
)
_LAT_BEFORE = re.compile(r"\b(left|right|bilateral(?:ly)?|lt|rt)\b[\w\s-]{0,25}$", re.I)
_LAT_AFTER = re.compile(
    r"^\s*(?:in|on|at|of|within|involving|along|over)?\s*(?:the\s+)?(left|right|bilateral(?:ly)?|lt|rt)\b", re.I
)


def _lat_norm(w: str) -> str:
    w = w.lower()
    if w in ("left", "lt"):
        return "left"
    if w in ("right", "rt"):
        return "right"
    return "bilateral"


@dataclass
class Mention:
    status: str
    lat: str | None
    sent: tuple[int, int]
    sent_text: str


def mentions(text: str) -> dict[str, list[Mention]]:
    spans = sentence_spans(text)
    out: dict[str, list[Mention]] = {}
    for ent in analyse(text):
        idx = sentence_index(spans, ent.start)
        if idx is None:
            continue
        s, e = spans[idx]
        sent = text[s:e]
        if (
            _UNCERTAIN.search(sent)
            or _HISTORICAL.search(sent)
            or _PSEUDO.search(sent)
            or _DOUBLE_NEG.search(sent)
        ):
            continue  # ambiguous: do not use
        before = text[max(s, ent.start - 40) : ent.start]
        after = text[ent.end : min(e, ent.end + 30)]
        lat = None
        mb, ma = _LAT_BEFORE.search(before), _LAT_AFTER.search(after)
        if mb:
            lat = _lat_norm(mb.group(1))
        elif ma:
            lat = _lat_norm(ma.group(1))
        out.setdefault(ent.canonical, []).append(
            Mention(NEGATED if ent.negex else ASSERTED, lat, (s, e), sent)
        )
    return out


def _lats_conflict(a: list[Mention], b: list[Mention]) -> bool:
    la = {m.lat for m in a if m.lat}
    lb = {m.lat for m in b if m.lat}
    return bool(la and lb and la.isdisjoint(lb))


@register(CHECK_ID)
@never_raise(CHECK_ID)
def run(draft: ReportDraft, config=None) -> list[Flag]:
    f, i = find_section(draft, "findings"), find_section(draft, "impression")
    if not f or not i:
        return []
    fm, im = mentions(f.text), mentions(i.text)
    flags: list[Flag] = []
    for canon, fl in fm.items():
        il = im.get(canon)
        if not il:
            continue
        fs, is_ = {m.status for m in fl}, {m.status for m in il}
        if len(fs) != 1 or len(is_) != 1 or fs == is_:
            continue  # mixed inside a section, or consistent
        if _lats_conflict(fl, il):
            continue  # different sides: the laterality check owns this
        (fstat,), (istat,) = fs, is_
        fm0, im0 = fl[0], il[0]
        flags.append(
            make_flag(
                CHECK_ID,
                Severity.BLOCKING,
                f"'{canon}' is {fstat} in {f.name} but {istat} in {i.name}.",
                i.name,
                i.text,
                im0.sent[0],
                im0.sent[1],
                suggestion=(
                    f"{f.name} says: \"{fm0.sent_text}\" Confirm which statement is intended "
                    f"and make both sections agree."
                ),
            )
        )
    return flags

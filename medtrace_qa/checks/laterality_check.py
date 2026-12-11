"""Laterality check (BLOCKING).

Extracts left/right/bilateral mentions and the anatomical entity each one
attaches to. Flags when the same entity has opposite sides across sections, or
when every sided mention contradicts study_metadata.laterality.

An entity key is (region, head) e.g. "frontal hematoma". Different keys are
never compared. Both sides inside one section, or 'bilateral' anywhere: no flag.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import Flag, ReportDraft, Severity
from ..ontology import FINDING, REGION, STRUCTURE, find_terms
from ..registry import register
from ..text import reading_sections, sentence_spans
from ..utils import make_flag, never_raise

CHECK_ID = "laterality"

_LAT = re.compile(r"\b(left|right|bilateral(?:ly)?|lt|rt)\b", re.I)
_STOP = re.compile(
    r"\b(?:and|or|with|but|there|is|are|was|were|measuring|measures|measure|which|that|extending|"
    r"causing|resulting|demonstrates|shows|showing|seen|noted)\b",
    re.I,
)
_PREP_BEFORE = re.compile(r"\b(?:in|of|on|at|within|involving|along|to|from|into|over)\s+(?:the\s+)?$", re.I)
_PUNCT = re.compile(r"[.;:,()\n]")


def lat_norm(w: str) -> str:
    w = w.lower()
    if w in ("left", "lt"):
        return "left"
    if w in ("right", "rt"):
        return "right"
    return "bilateral"


@dataclass
class LatMention:
    section: str
    key: str
    lat: str
    start: int
    end: int


def _forward_window(text: str, pos: int, limit: int) -> tuple[str, int]:
    rest = text[pos:limit]
    cut = len(rest)
    for rx in (_PUNCT, _STOP):
        m = rx.search(rest)
        if m:
            cut = min(cut, m.start())
    chunk = rest[:cut]
    words = list(re.finditer(r"[A-Za-z][A-Za-z'-]*", chunk))
    if len(words) > 5:
        chunk = chunk[: words[4].end()]
    return chunk, pos


def _backward_window(text: str, pos: int, floor: int) -> tuple[str, int] | None:
    before = text[floor:pos]
    pm = _PREP_BEFORE.search(before)
    if not pm:
        return None
    head_end = pm.start()
    base = 0
    for m in [*_PUNCT.finditer(before, 0, head_end), *_STOP.finditer(before, 0, head_end)]:
        base = max(base, m.end())
    words = list(re.finditer(r"[A-Za-z][A-Za-z'-]*", before[base:head_end]))
    if len(words) > 5:
        base += words[-5].start()
    return before[base:head_end], floor + base


def extract(section: str, text: str) -> list[LatMention]:
    out: list[LatMention] = []
    for s, e in sentence_spans(text):
        sent = text[s:e]
        for m in _LAT.finditer(sent):
            a, b = s + m.start(), s + m.end()
            fwd_text, fwd_start = _forward_window(text, b, e)
            fterms = find_terms(fwd_text, fwd_start)
            region = next((t for t in fterms if t.kind == REGION), None)
            head_f = [t for t in fterms if t.kind == FINDING]
            head_s = [t for t in fterms if t.kind == STRUCTURE]
            head = head_f[-1] if head_f else None
            back_head = None
            bw = _backward_window(text, a, s)
            if bw:
                btext, bstart = bw
                bterms = find_terms(btext, bstart)
                bf = [t for t in bterms if t.kind == FINDING]
                bs = [t for t in bterms if t.kind == STRUCTURE]
                back_head = (bf or bs or [None])[-1]
            if head is None and back_head is not None and back_head.kind == FINDING:
                head = back_head
            if head is None and head_s:
                head = head_s[-1]
            if head is None and back_head is not None:
                head = back_head
            if region is None and head is None:
                continue
            key = " ".join(x.canonical for x in (region, head) if x)
            starts = [a] + [t.start for t in (region, head) if t]
            ends = [b] + [t.end for t in (region, head) if t]
            out.append(LatMention(section, key, lat_norm(m.group(1)), min(starts), max(ends)))
    return out


@register(CHECK_ID)
@never_raise(CHECK_ID)
def run(draft: ReportDraft, config=None) -> list[Flag]:
    secs = reading_sections(draft)
    texts = {s.name: s.text for s in secs}
    order = [s.name for s in secs]
    by_sec: dict[str, list[LatMention]] = {n: extract(n, texts[n]) for n in order}
    flags: list[Flag] = []

    # 1) same entity, opposite sides, different sections
    keys = {m.key for ms in by_sec.values() for m in ms}
    for key in sorted(keys):
        per: list[tuple[str, set[str], list[LatMention]]] = []
        for n in order:
            ms = [m for m in by_sec[n] if m.key == key]
            if ms:
                per.append((n, {m.lat for m in ms}, ms))
        done = False
        for x in range(len(per)):
            for y in range(x + 1, len(per)):
                sx, sy = per[x][1], per[y][1]
                if len(sx) == 1 and len(sy) == 1 and sx != sy and "bilateral" not in sx | sy:
                    n2, _, ms2 = per[y]
                    m = ms2[0]
                    flags.append(
                        make_flag(
                            CHECK_ID,
                            Severity.BLOCKING,
                            f"Laterality of '{key}' conflicts: {per[x][0]} says {next(iter(sx))}, "
                            f"{n2} says {next(iter(sy))}.",
                            n2,
                            texts[n2],
                            m.start,
                            m.end,
                            suggestion="Confirm the side against the images and make the sections agree.",
                        )
                    )
                    done = True
                    break
            if done:
                break

    # 2) contradiction with study metadata
    meta = (draft.study_metadata.laterality if draft.study_metadata else None) or ""
    meta_n = {"l": "left", "lt": "left", "left": "left", "r": "right", "rt": "right", "right": "right"}.get(
        meta.strip().lower()
    )
    if meta_n:
        allm = [m for n in order for m in by_sec[n]]
        if allm and all(m.lat not in (meta_n, "bilateral") for m in allm):
            m = allm[0]
            flags.append(
                make_flag(
                    CHECK_ID,
                    Severity.BLOCKING,
                    f"Study metadata says {meta_n}; every sided mention in the report says "
                    f"{'right' if meta_n == 'left' else 'left'}.",
                    m.section,
                    texts[m.section],
                    m.start,
                    m.end,
                    suggestion="Check the side against the study metadata and the images.",
                )
            )
    return flags

"""Text helpers: sentence spans, section roles, word counts."""
from __future__ import annotations

import re
from typing import NamedTuple

from .models import ReportDraft

_ABBREV = {"vs", "approx", "e.g", "i.e", "dr", "fig", "cf", "etc", "mr", "mrs", "ms", "st"}
_BOUNDARY = re.compile(r"[.!?]+(?=\s)")


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Return (start, end) of each sentence, stripped, offsets into `text`."""
    spans: list[tuple[int, int]] = []

    def add(a: int, b: int) -> None:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a:
            spans.append((a, b))

    for line in re.finditer(r"[^\n]+", text):
        ls, le = line.span()
        seg = ls
        for m in _BOUNDARY.finditer(text, ls, le):
            nxt = m.end()
            while nxt < le and text[nxt].isspace():
                nxt += 1
            if nxt >= le:
                continue
            ch = text[nxt]
            if not (ch.isupper() or ch.isdigit() or ch in "(\"'["):
                continue
            w = re.search(r"([A-Za-z][\w.]*)$", text[seg:m.start()])
            if w and w.group(1).lower() in _ABBREV:
                continue
            if w and w.group(1).lower() == "no" and ch.isdigit():
                continue
            add(seg, m.end())
            seg = m.end()
        add(seg, le)
    return spans


def sentence_index(spans: list[tuple[int, int]], pos: int) -> int | None:
    for i, (a, b) in enumerate(spans):
        if a <= pos < b:
            return i
    return None


def word_count(text: str) -> int:
    return len(re.findall(r"[\w'-]+", text))


def norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", name.lower())).strip()


FINDINGS_NAMES = {"findings", "finding", "report", "description", "observations"}
IMPRESSION_NAMES = {"impression", "impressions", "conclusion", "conclusions", "opinion", "summary"}
# Not compared for report-internal consistency: context, not the scan reading.
CONTEXT_NAMES = {
    "technique", "protocol", "clinical history", "history", "indication", "clinical indication",
    "clinical details", "clinical information", "comparison", "comparisons", "referral", "clinical notes",
    "clinical data", "clinical",
}


class Section(NamedTuple):
    name: str
    text: str


def find_section(draft: ReportDraft, role: str) -> Section | None:
    names = FINDINGS_NAMES if role == "findings" else IMPRESSION_NAMES
    for name, text in draft.sections.items():
        if norm_name(name) in names:
            return Section(name, text)
    return None


def reading_sections(draft: ReportDraft) -> list[Section]:
    """Sections that carry the radiologist's reading (not context sections)."""
    return [Section(n, t) for n, t in draft.sections.items() if norm_name(n) not in CONTEXT_NAMES]

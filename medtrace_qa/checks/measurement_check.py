"""Measurement check.

BLOCKING: the same lesion carries different values in Findings vs Impression.
ADVISORY: mixed mm/cm units within one report.

Values are intervals widened by their stated precision ("1.2 cm" = 11.5-12.5 mm),
so "1.2 cm" and "12 mm" agree. Ambiguity (several lesions of one kind, comparison
with a prior, two measurements in one sentence for one head) is never flagged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import Flag, ReportDraft, Severity
from ..ontology import FINDING, REGION, find_terms, is_measurable
from ..registry import register
from ..text import find_section, reading_sections, sentence_spans, norm_name
from ..utils import make_flag, never_raise

CHECK_ID = "measurement"

_NUM = r"\d+(?:\.\d+)?"
_UNIT = r"(?:mm|cm|millimet(?:er|re)s?|centimet(?:er|re)s?)\b"
_DIM = rf"{_NUM}(?:\s*(?:-|–|to)\s*{_NUM})?"
_DIMU = rf"{_DIM}(?:[\s-]*{_UNIT})?"
_CHAIN = re.compile(rf"(?<![\w.\-/])({_DIMU}(?:\s*(?:x|×|by)\s*{_DIMU})*)", re.I)
_PART = re.compile(rf"({_NUM})(?:\s*(?:-|–|to)\s*({_NUM}))?(?:[\s-]*({_UNIT}))?", re.I)
_COMPARE = re.compile(
    r"\b(?:from|previously|prior|was|were|compared|comparison|interval|increased|decreased|enlarged|"
    r"grown|reduced|smaller|larger|up|down|now|currently|since)\b",
    re.I,
)
_LAT = re.compile(r"\b(left|right|bilateral(?:ly)?|lt|rt)\b", re.I)


def _unit(u: str) -> str:
    return "cm" if u.lower().startswith("c") else "mm"


@dataclass
class Meas:
    start: int  # offsets in section text
    end: int
    units: list[str]
    dims: list[tuple[float, float]]  # intervals in mm


def parse_measurements(text: str, offset: int = 0) -> list[Meas]:
    out: list[Meas] = []
    for cm in _CHAIN.finditer(text):
        parts = list(_PART.finditer(cm.group(1)))
        if not parts or parts[-1].group(3) is None:
            continue  # no unit -> not a measurement
        units: list[str] = [""] * len(parts)
        cur = ""
        for k in range(len(parts) - 1, -1, -1):
            if parts[k].group(3):
                cur = _unit(parts[k].group(3))
            units[k] = cur
        dims = []
        for p, u in zip(parts, units):
            nums = [x for x in (p.group(1), p.group(2)) if x]
            dec = max((len(x.split(".")[1]) if "." in x else 0) for x in nums)
            half = 0.5 * 10 ** (-dec)
            vals = [float(x) for x in nums]
            f = 10.0 if u == "cm" else 1.0
            dims.append(((min(vals) - half) * f, (max(vals) + half) * f))
        out.append(Meas(offset + cm.start(1), offset + cm.end(1), units, dims))
    return out


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] + 1e-9 and b[0] <= a[1] + 1e-9


def conflict(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    if len(a) == len(b):
        return any(not _overlap(x, y) for x, y in zip(a, b))
    return not _overlap(max(a, key=lambda d: d[1]), max(b, key=lambda d: d[1]))


@dataclass
class Record:
    head: str
    region: str | None
    lat: str | None
    meas: Meas


def records(text: str) -> list[Record]:
    out: list[Record] = []
    for s, e in sentence_spans(text):
        sent = text[s:e]
        if _COMPARE.search(sent):
            continue
        ms = parse_measurements(sent, s)
        if not ms:
            continue
        terms = find_terms(sent, s)
        heads = [t for t in terms if t.kind == FINDING and is_measurable(t.canonical)]
        regions = {t.canonical for t in terms if t.kind == REGION}
        lats = {m.group(1).lower() for m in _LAT.finditer(sent)}
        lats = {"left" if x in ("left", "lt") else "right" if x in ("right", "rt") else "bilateral" for x in lats}
        if len(regions) > 1 or len(lats) > 1 or not heads:
            continue
        assigned: list[tuple[Meas, str]] = []
        for m in ms:
            dist = sorted(
                (min(abs(t.start - m.end), abs(m.start - t.end)), t.canonical) for t in heads
            )
            if len(dist) > 1 and dist[0][1] != dist[1][1] and dist[1][0] - dist[0][0] < 15:
                continue
            if dist[0][0] > 80:
                continue
            assigned.append((m, dist[0][1]))
        counts: dict[str, int] = {}
        for _, h in assigned:
            counts[h] = counts.get(h, 0) + 1
        for m, h in assigned:
            if counts[h] == 1:
                out.append(Record(h, next(iter(regions), None), next(iter(lats), None), m))
    return out


def _compatible(a: Record, b: Record) -> bool:
    return (
        a.head == b.head
        and (a.region is None or b.region is None or a.region == b.region)
        and (a.lat is None or b.lat is None or a.lat == b.lat)
    )


@register(CHECK_ID)
@never_raise(CHECK_ID)
def run(draft: ReportDraft, config=None) -> list[Flag]:
    flags: list[Flag] = []
    f, i = find_section(draft, "findings"), find_section(draft, "impression")
    if f and i:
        fr, ir = records(f.text), records(i.text)
        for head in sorted({r.head for r in fr} & {r.head for r in ir}):
            fh = [r for r in fr if r.head == head]
            ih = [r for r in ir if r.head == head]
            if len(fh) != 1 or len(ih) != 1:
                continue  # several lesions of one kind: ambiguous
            a, b = fh[0], ih[0]
            if _compatible(a, b) and conflict(a.meas.dims, b.meas.dims):
                flags.append(
                    make_flag(
                        CHECK_ID,
                        Severity.BLOCKING,
                        f"'{head}' measures '{f.text[a.meas.start:a.meas.end]}' in {f.name} "
                        f"but '{i.text[b.meas.start:b.meas.end]}' in {i.name}.",
                        i.name,
                        i.text,
                        b.meas.start,
                        b.meas.end,
                        suggestion="Use one value for this lesion in both sections.",
                    )
                )

    # unit inconsistency (advisory): lesion measurements only, not Technique/History
    seen: list[tuple[str, str, Meas, str]] = []  # (section, unit, meas, text)
    for sec in reading_sections(draft):
        for m in parse_measurements(sec.text):
            for u in set(m.units):
                seen.append((sec.name, u, m, sec.text))
    units = {u for _, u, _, _ in seen}
    if units == {"mm", "cm"}:
        n = {u: sum(1 for x in seen if x[1] == u) for u in units}
        minority = min(units, key=lambda u: (n[u], u == "cm"))
        sec, u, m, text = [x for x in seen if x[1] == minority][-1]
        flags.append(
            make_flag(
                CHECK_ID,
                Severity.ADVISORY,
                "Report mixes mm and cm.",
                sec,
                text,
                m.start,
                m.end,
                suggestion="Use one unit throughout.",
            )
        )
    return flags

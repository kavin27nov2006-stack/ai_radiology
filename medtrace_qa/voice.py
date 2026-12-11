"""Voice-edit command interpreter (text in; speech-to-text is a separate module).

Parses a spoken-style command into a proposed edit. Never applies anything.
Any edit that changes clinical meaning (laterality, negation, a measurement, a
finding term) is flagged so the UI asks for confirmation first.
"""
from __future__ import annotations

import re
from collections import Counter

from .checks.measurement_check import parse_measurements
from .models import ReportDraft
from .nlp import analyse
from .text import norm_name

# Common mis-hearings, applied only when a whole phrase equals the key.
_ALIAS = {
    "lift": "left", "laughed": "left", "lef": "left", "lefts": "left",
    "write": "right", "rite": "right", "wright": "right", "ride": "right",
    "millimetre": "mm", "millimeter": "mm", "millimetres": "mm", "millimeters": "mm",
    "centimetre": "cm", "centimeter": "cm", "centimetres": "cm", "centimeters": "cm",
}
_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
          "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNIT_TOK = {"mm", "cm", "millimetre", "millimeter", "millimetres", "millimeters", "centimetre", "centimeter",
             "centimetres", "centimeters"}
_NEG = re.compile(r"\b(?:no|not|without|absent|absence|negative|nil|none|free\s+of)\b", re.I)
_LAT = re.compile(r"\b(left|right|bilateral(?:ly)?|lt|rt)\b", re.I)


def _int_at(toks: list[str], i: int) -> tuple[int, int] | None:
    t = toks[i].lower()
    if t in _TENS:
        if i + 1 < len(toks) and toks[i + 1].lower() in _UNITS and 0 < _UNITS[toks[i + 1].lower()] < 10:
            return _TENS[t] + _UNITS[toks[i + 1].lower()], i + 2
        return _TENS[t], i + 1
    if t in _UNITS:
        return _UNITS[t], i + 1
    return None


def number_words(phrase: str) -> str:
    """'one point two centimetre' -> '1.2 cm'. Only converts when 'point' or a unit follows."""
    toks = phrase.split()
    out, i = [], 0
    while i < len(toks):
        got = _int_at(toks, i)
        if got:
            val, j = got
            if j < len(toks) and toks[j].lower() == "point":
                k, dec = j + 1, ""
                while k < len(toks) and toks[k].lower() in _UNITS and _UNITS[toks[k].lower()] < 10:
                    dec += str(_UNITS[toks[k].lower()])
                    k += 1
                if dec:
                    out.append(f"{val}.{dec}")
                    i = k
                    continue
            if j < len(toks) and toks[j].lower() in _UNIT_TOK:
                out.append(str(val))
                i = j
                continue
        out.append(toks[i])
        i += 1
    return " ".join(out)


def clean_phrase(p: str) -> str:
    words = number_words(p.strip().strip(".,")).split()
    if len(words) == 1 and words[0].lower() in _ALIAS:
        return _ALIAS[words[0].lower()]
    return " ".join(_ALIAS[w.lower()] if w.lower() in _UNIT_TOK else w for w in words)


_REPLACE = re.compile(
    r"^(?:please\s+)?(?:change|replace|correct|make|set)\s+(?P<a>.+?)\s+(?:to|with|into|as)\s+(?P<b>.+?)"
    r"(?:\s+(?:in|on|under)(?:\s+the)?\s+(?P<sec>[\w ]+?))?\s*[.]?$", re.I)
_DELETE = re.compile(
    r"^(?:please\s+)?(?:delete|remove)\s+(?:the\s+)?(?:sentences?|lines?)\s+(?:containing|with|about|that says)\s+"
    r"(?P<a>.+?)(?:\s+(?:from|in)(?:\s+the)?\s+(?P<sec>[\w ]+?))?\s*[.]?$", re.I)
_ADD = re.compile(
    r"^(?:please\s+)?add\s+(?:the\s+)?(?:(?:a\s+)?(?:sentence|line)\s+)?(?P<a>.+?)\s+(?:to|in|into|under)(?:\s+the)?\s+"
    r"(?P<sec>[\w ]+?)\s*[.]?$", re.I)


def _resolve(draft: ReportDraft, name: str | None) -> str | None:
    if not name:
        return None
    n = norm_name(name)
    for k in draft.sections:
        if norm_name(k) == n:
            return k
    return None


def signature(text: str) -> dict:
    ents = Counter((e.canonical, bool(e.negex)) for e in analyse(text))
    return {
        "lat": Counter(_norm_lat(m.group(1)) for m in _LAT.finditer(text)),
        "neg": len(_NEG.findall(text)),
        "meas": sorted(text[m.start:m.end].lower() for m in parse_measurements(text)),
        "ents": ents,
    }


def _norm_lat(w: str) -> str:
    w = w.lower()
    return "left" if w in ("left", "lt") else "right" if w in ("right", "rt") else "bilateral"


def meaning_changes(old: str, new: str) -> list[str]:
    a, b = signature(old), signature(new)
    why = []
    if a["lat"] != b["lat"]:
        why.append(f"Laterality words change: {dict(a['lat']) or 'none'} → {dict(b['lat']) or 'none'}.")
    if a["neg"] != b["neg"]:
        why.append(f"Negation words change: {a['neg']} → {b['neg']}.")
    if a["meas"] != b["meas"]:
        why.append(f"Measurements change: {a['meas'] or 'none'} → {b['meas'] or 'none'}.")
    if a["ents"] != b["ents"]:
        why.append("Finding terms or their negation change.")
    return why


def _replace_ci(text: str, a: str, b: str) -> tuple[str, int]:
    rx = re.compile(r"(?<![\w])" + re.escape(a) + r"(?![\w])", re.I)

    def sub(m: re.Match) -> str:
        r = b
        return r[:1].upper() + r[1:] if m.group()[:1].isupper() and r[:1].islower() else r

    return rx.subn(sub, text)


def propose(draft: ReportDraft, command: str) -> dict:
    cmd = re.sub(r"\s+", " ", command.strip())
    if not cmd:
        return {"ok": False, "message": "Empty command."}

    m = _DELETE.match(cmd)
    if m:
        needle = clean_phrase(m.group("a"))
        sec = _resolve(draft, m.group("sec"))
        cands = [sec] if sec else [k for k, v in draft.sections.items() if needle.lower() in v.lower()]
        if m.group("sec") and not sec:
            return {"ok": False, "message": f"No section called '{m.group('sec')}'."}
        if len(cands) != 1:
            return {"ok": False, "message": f"'{needle}' found in {len(cands)} sections; say which one."}
        old = draft.sections[cands[0]]
        parts = re.split(r"(?<=[.!?])\s+|\n", old)
        keep = [p for p in parts if needle.lower() not in p.lower()]
        if len(keep) == len(parts):
            return {"ok": False, "message": f"No sentence containing '{needle}' in {cands[0]}."}
        new = "\n".join(p for p in keep if p.strip())
        return _result(cands[0], old, new, f"Remove {len(parts) - len(keep)} sentence(s) containing '{needle}'.")

    m = _ADD.match(cmd)
    if m and _resolve(draft, m.group("sec")):
        sec = _resolve(draft, m.group("sec"))
        s = clean_phrase(m.group("a"))
        s = s[:1].upper() + s[1:]
        s = s if s.endswith((".", "!", "?")) else s + "."
        old = draft.sections[sec]
        new = (old.rstrip() + "\n" + s) if old.strip() else s
        return _result(sec, old, new, f"Add sentence to {sec}.")

    m = _REPLACE.match(cmd)
    if m:
        a, b, secname = clean_phrase(m.group("a")), clean_phrase(m.group("b")), m.group("sec")
        sec = _resolve(draft, secname)
        if secname and not sec:  # 'in the X' was part of the replacement text
            b, secname = clean_phrase(m.group("b") + " in the " + secname), None
        cands = [sec] if sec else [k for k, v in draft.sections.items()
                                   if re.search(r"(?<![\w])" + re.escape(a) + r"(?![\w])", v, re.I)]
        if len(cands) == 0:
            return {"ok": False, "message": f"'{a}' not found in the draft."}
        if len(cands) > 1:
            return {"ok": False, "message": f"'{a}' appears in {', '.join(cands)}; say which section."}
        old = draft.sections[cands[0]]
        new, n = _replace_ci(old, a, b)
        if n == 0:
            return {"ok": False, "message": f"'{a}' not found in {cands[0]}."}
        return _result(cands[0], old, new, f"Replace '{a}' with '{b}' in {cands[0]} ({n} place{'s' if n > 1 else ''}).")

    return {"ok": False, "message": "Not understood. Try: 'change left to right in findings', "
            "'replace 12 mm with 15 mm in impression', 'delete sentence containing midline in findings', "
            "'add no hydrocephalus to findings'."}


def _result(section: str, old: str, new: str, message: str) -> dict:
    why = meaning_changes(old, new)
    return {
        "ok": True, "message": message, "section": section, "old_text": old, "new_text": new,
        "changes_meaning": bool(why), "reasons": why,
    }

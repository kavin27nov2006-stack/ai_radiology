"""Completeness check: required template sections.

Missing or empty required section -> BLOCKING. Section under the minimum word
count -> ADVISORY.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from ..config import QAConfig
from ..models import Flag, ReportDraft, Severity
from ..registry import register
from ..text import norm_name, word_count
from ..utils import make_flag, never_raise

CHECK_ID = "completeness"
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


@lru_cache(maxsize=16)
def load_template(name: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"bad template name: {name!r}")
    with open(TEMPLATE_DIR / f"{name}.yaml", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not data or not data.get("required_sections"):
        raise ValueError(f"template {name!r} has no required_sections")
    return data


def _match(draft: ReportDraft, required: str, aliases: dict[str, list[str]]) -> str | None:
    wanted = {norm_name(required)} | {norm_name(a) for a in aliases.get(required, [])}
    for key in draft.sections:
        if norm_name(key) in wanted:
            return key
    return None


def analyse(draft: ReportDraft, config: QAConfig | None = None):
    cfg = config or QAConfig()
    tpl = load_template(cfg.template)
    aliases = tpl.get("aliases") or {}
    mins = tpl.get("min_words") or {}
    flags: list[Flag] = []
    required, present, missing = [], [], []
    for req in tpl["required_sections"]:
        required.append(req)
        key = _match(draft, req, aliases)
        text = draft.sections.get(key, "") if key else ""
        if key is None:
            missing.append(req)
            flags.append(
                make_flag(
                    CHECK_ID, Severity.BLOCKING, f"Required section '{req}' is missing.", req, "", 0, 0,
                    suggestion=f"Add a '{req}' section.",
                )
            )
        elif not text.strip():
            missing.append(req)
            flags.append(
                make_flag(
                    CHECK_ID, Severity.BLOCKING, f"Required section '{req}' is empty.", key, text, 0, len(text),
                    suggestion=f"Fill in the '{req}' section.",
                )
            )
        else:
            present.append(req)
            floor = cfg.min_section_words
            if floor is None:
                floor = mins.get(req, mins.get("default", 0))
            n = word_count(text)
            if n < floor:
                flags.append(
                    make_flag(
                        CHECK_ID, Severity.ADVISORY,
                        f"Section '{req}' has {n} word(s); template expects at least {floor}.",
                        key, text, 0, len(text),
                    )
                )
    return flags, {"required": required, "present": present, "missing": missing}


@register(CHECK_ID)
@never_raise(CHECK_ID)
def run(draft: ReportDraft, config: QAConfig | None = None) -> list[Flag]:
    return analyse(draft, config)[0]


def summarize(draft: ReportDraft, config: QAConfig | None = None) -> dict[str, list[str]]:
    return analyse(draft, config)[1]

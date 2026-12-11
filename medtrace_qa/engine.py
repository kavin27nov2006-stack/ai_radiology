"""Runs enabled checks and assembles QAResult."""
from __future__ import annotations

import logging

from . import checks  # noqa: F401  (registers checks)
from .checks import completeness_check
from .config import QAConfig
from .models import Flag, QAResult, ReportDraft, Severity
from .registry import DETERMINISTIC, PROBABILISTIC

log = logging.getLogger(__name__)


def _sort_key(order: dict[str, int]):
    return lambda f: (order.get(f.section, 10**6), f.char_span[0], f.check_id)


def run_qa(draft: ReportDraft, config: QAConfig | None = None) -> QAResult:
    """Run all enabled checks. Never raises; a failing check contributes no flags.

    Call again after every edit pass: the QA engine is a loop, not a stage.
    """
    cfg = config or QAConfig()
    flags: list[Flag] = []
    for cid in cfg.enabled_checks:
        fn = DETERMINISTIC.get(cid)
        tier_probabilistic = False
        if fn is None:
            fn, tier_probabilistic = PROBABILISTIC.get(cid), True
        if fn is None:
            log.warning("unknown check id %r ignored", cid)
            continue
        try:
            got = fn(draft, cfg)
        except Exception:  # noqa: BLE001 - belt and braces; checks already guard themselves
            log.exception("check %s raised", cid)
            continue
        if tier_probabilistic:  # only the deterministic tier may block
            got = [f.model_copy(update={"severity": Severity.ADVISORY}) for f in got]
        flags.extend(got)

    order = {name: i for i, name in enumerate(draft.sections)}
    key = _sort_key(order)
    seen: set[tuple] = set()
    uniq: list[Flag] = []
    for f in sorted(flags, key=key):
        ident = (f.check_id, f.section, f.char_span, f.message)
        if ident not in seen:
            seen.add(ident)
            uniq.append(f)

    try:
        completeness = completeness_check.summarize(draft, cfg)
    except Exception:  # noqa: BLE001
        log.exception("completeness summary failed")
        completeness = {}

    return QAResult(
        blocking=[f for f in uniq if f.severity == Severity.BLOCKING],
        advisory=[f for f in uniq if f.severity == Severity.ADVISORY],
        completeness=completeness,
    )

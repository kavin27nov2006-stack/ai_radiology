from __future__ import annotations

import functools
import logging
from typing import Callable

from .models import Flag, Severity

log = logging.getLogger("medtrace_qa")


def never_raise(check_id: str) -> Callable:
    """Checks must never raise: log, return no flags."""

    def deco(fn: Callable[..., list[Flag]]) -> Callable[..., list[Flag]]:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception:  # noqa: BLE001 - deliberate: a check must not take the engine down
                log.exception("check %s failed; returning no flags", check_id)
                return []

        return wrapper

    return deco


def make_flag(
    check_id: str,
    severity: Severity,
    message: str,
    section: str,
    text: str,
    start: int,
    end: int,
    suggestion: str | None = None,
) -> Flag:
    return Flag(
        check_id=check_id,
        severity=severity,
        message=message,
        section=section,
        char_span=(start, end),
        evidence=text[start:end],
        suggestion=suggestion,
    )

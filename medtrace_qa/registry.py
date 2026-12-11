"""Check registries. Config enables/disables checks by id."""
from __future__ import annotations

from typing import Callable

from .models import Flag

# run(draft, config=None) -> list[Flag]
CheckFn = Callable[..., list[Flag]]

# Deterministic tier: rules only. May block sign-off.
DETERMINISTIC: dict[str, CheckFn] = {}

# Probabilistic tier: LLM-backed, advisory only. Intentionally empty for now.
# The engine downgrades anything from this tier to advisory.
PROBABILISTIC: dict[str, CheckFn] = {}


def register(check_id: str, tier: dict[str, CheckFn] | None = None):
    target = DETERMINISTIC if tier is None else tier

    def deco(fn: CheckFn) -> CheckFn:
        target[check_id] = fn
        return fn

    return deco

"""One module per check. Each exposes run(draft, config=None) -> list[Flag].

Importing this package registers every deterministic check.
"""
from . import (  # noqa: F401
    completeness_check,
    evidence_check,
    laterality_check,
    measurement_check,
    negation_check,
)

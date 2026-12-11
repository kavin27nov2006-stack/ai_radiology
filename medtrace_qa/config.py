from __future__ import annotations

from pydantic import BaseModel, Field

ALL_CHECKS = ["laterality", "measurement", "negation", "completeness", "evidence"]


class QAConfig(BaseModel):
    # Check ids to run. Default: all five deterministic checks.
    enabled_checks: list[str] = Field(default_factory=lambda: list(ALL_CHECKS))
    template: str = "brain_ct"  # file name in templates/ without .yaml
    # If set, overrides every per-section minimum word count in the template.
    min_section_words: int | None = None

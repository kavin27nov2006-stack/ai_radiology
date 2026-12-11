"""Data models. Input: ReportDraft. Output: QAResult."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Severity(str, Enum):
    BLOCKING = "blocking"
    ADVISORY = "advisory"


class StudyMetadata(BaseModel):
    body_part: str | None = None
    laterality: str | None = None  # "left" | "right" | "bilateral" | None
    series_descriptions: list[str] = Field(default_factory=list)


class ReportDraft(BaseModel):
    # Section name -> section text, e.g. {"Technique": "...", "Findings": "..."}
    sections: dict[str, str]
    study_metadata: StudyMetadata | None = None


class Flag(BaseModel):
    check_id: str
    severity: Severity
    message: str
    section: str
    # (start, end) offsets into draft.sections[section]
    char_span: tuple[int, int]
    # Exact text that triggered the flag: draft.sections[section][start:end]
    evidence: str
    suggestion: str | None = None


class QAResult(BaseModel):
    blocking: list[Flag] = Field(default_factory=list)
    advisory: list[Flag] = Field(default_factory=list)
    # keys: "required", "present", "missing" -> section names
    completeness: dict[str, list[str]] = Field(default_factory=dict)

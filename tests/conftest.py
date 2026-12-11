from pathlib import Path

import pytest
import yaml

from medtrace_qa import ReportDraft

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> ReportDraft:
    with open(FIXTURES / f"{name}.yaml", encoding="utf-8") as fh:
        return ReportDraft.model_validate(yaml.safe_load(fh))


@pytest.fixture
def fx():
    return load


def draft(**sections) -> ReportDraft:
    return ReportDraft(sections=sections)

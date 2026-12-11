import logging
import time

import pytest

from medtrace_qa import QAConfig, ReportDraft, Severity, run_qa
from medtrace_qa.checks import completeness_check
from medtrace_qa.nlp import warmup
from medtrace_qa.registry import DETERMINISTIC, PROBABILISTIC

from .conftest import FIXTURES, load

ALL = sorted(p.stem for p in FIXTURES.glob("*.yaml"))


def test_clean_report_has_no_flags():
    r = run_qa(load("clean_report"))
    assert r.blocking == [] and r.advisory == []
    assert r.completeness["missing"] == []


def test_metadata_accepts_plain_dict():
    d = ReportDraft(sections={"Findings": "x"}, study_metadata={"laterality": "left", "series_descriptions": ["a"]})
    assert d.study_metadata.laterality == "left"


@pytest.mark.parametrize("name", ALL)
def test_flag_evidence_matches_span(name):
    d = load(name)
    r = run_qa(d)
    for f in r.blocking + r.advisory:
        text = d.sections.get(f.section, "")
        a, b = f.char_span
        assert 0 <= a <= b <= max(len(text), 0)
        assert f.evidence == text[a:b]
        assert (f.severity == Severity.BLOCKING) == (f in r.blocking)


@pytest.mark.parametrize("name", ALL)
def test_deterministic(name):
    d = load(name)
    assert run_qa(d) == run_qa(d)


def test_disable_check():
    d = load("flipped_laterality")
    assert run_qa(d).blocking
    off = QAConfig(enabled_checks=["measurement", "negation", "completeness", "evidence"])
    assert not [f for f in run_qa(d, off).blocking if f.check_id == "laterality"]


def test_unknown_check_ignored(caplog):
    with caplog.at_level(logging.WARNING):
        r = run_qa(load("clean_report"), QAConfig(enabled_checks=["nope"]))
    assert r.blocking == [] and "nope" in caplog.text


def test_check_never_raises(monkeypatch, caplog):
    import medtrace_qa.checks.negation_check as n

    def boom(_text):
        raise RuntimeError("boom")

    monkeypatch.setattr(n, "analyse", boom)
    assert n.run(load("negation_reversal")) == []
    assert run_qa(load("negation_reversal")).blocking == []


def test_engine_survives_raising_check(monkeypatch):
    def bad(draft, cfg=None):
        raise ValueError("x")

    monkeypatch.setitem(DETERMINISTIC, "negation", bad)
    assert run_qa(load("clean_report")).blocking == []


def test_probabilistic_tier_never_blocks(monkeypatch):
    from medtrace_qa.utils import make_flag

    def llm(draft, cfg=None):
        t = draft.sections["Findings"]
        return [make_flag("hedging", Severity.BLOCKING, "vague", "Findings", t, 0, 4)]

    monkeypatch.setitem(PROBABILISTIC, "hedging", llm)
    r = run_qa(load("clean_report"), QAConfig(enabled_checks=["hedging"]))
    assert r.blocking == [] and len(r.advisory) == 1


def test_500_word_report_under_200ms():
    warmup()
    para = (
        "Left frontal hematoma measuring 12 mm on Axial NCCT Brain. No midline shift. No hydrocephalus. "
        "The ventricles are normal in size and configuration. No infarct is seen. "
    )
    text = para * 19  # ~ 500 words
    d = ReportDraft(
        sections={"Technique": "Axial NCCT Brain.", "Findings": text, "Impression": "Left frontal hematoma, 1.2 cm."},
        study_metadata={"series_descriptions": ["Axial NCCT Brain"]},
    )
    run_qa(d)
    best = min(_time(d) for _ in range(5))
    assert len(text.split()) >= 480
    assert best < 0.2, best


def _time(d):
    from medtrace_qa.nlp import analyse

    analyse.cache_clear()
    t = time.perf_counter()
    run_qa(d)
    return time.perf_counter() - t

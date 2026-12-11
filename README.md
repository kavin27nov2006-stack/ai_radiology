# medtrace_qa

Rule-based QA engine for radiology report drafts. Offline, no LLM, no network.
It scores its own draft for documentation defects; it does not judge clinical accuracy.
The result is a documentation-quality indicator, not a medical accuracy score.

```python
from medtrace_qa import ReportDraft, run_qa
r = run_qa(ReportDraft(sections={"Findings": "No hemorrhage.", "Impression": "Hemorrhage."}))
r.blocking, r.advisory, r.completeness
```

Checks (all deterministic): laterality, measurement, negation, completeness (blocking);
evidence, unit mix, short sections (advisory). Ambiguous input is never flagged.
Re-run `run_qa` after every edit pass.

Setup: `py -3.13 -m venv .venv && .venv/Scripts/pip install -e .[dev] && .venv/Scripts/python -m pytest`
Negation uses negspacy (NegEx) on a blank spaCy pipeline + built-in ontology. medspaCy is optional.

"""Shared clinical NLP: blank spaCy + ontology EntityRuler + negspacy (NegEx).

No model download, no network. Rule-based end to end.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .ontology import finding_patterns


@dataclass(frozen=True)
class RawEnt:
    canonical: str
    start: int
    end: int
    negex: bool  # negspacy verdict


@lru_cache(maxsize=1)
def get_nlp():
    import spacy
    from negspacy.negation import Negex  # noqa: F401  (registers the "negex" factory)

    nlp = spacy.blank("en")
    nlp.add_pipe("sentencizer")
    ruler = nlp.add_pipe("entity_ruler", config={"phrase_matcher_attr": "LOWER"})
    ruler.add_patterns(finding_patterns())
    nlp.add_pipe("negex", config={"ent_types": []})
    return nlp


@lru_cache(maxsize=256)
def analyse(text: str) -> tuple[RawEnt, ...]:
    doc = get_nlp()(text)
    return tuple(RawEnt(e.label_, e.start_char, e.end_char, bool(e._.negex)) for e in doc.ents)


def warmup() -> None:
    analyse("No hemorrhage.")

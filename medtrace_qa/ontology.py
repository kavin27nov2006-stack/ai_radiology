"""Small radiology ontology: findings, regions, structures.

Only terms listed here are ever compared across sections. A term that is not
here is never flagged (precision over recall).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

FINDING = "finding"
REGION = "region"
STRUCTURE = "structure"

# canonical -> (measurable, synonyms)
FINDINGS: dict[str, tuple[bool, list[str]]] = {
    "hemorrhage": (True, ["hemorrhage", "haemorrhage", "hemorrhages", "haemorrhages", "bleed", "bleeds", "bleeding"]),
    "intracranial hemorrhage": (True, ["intracranial hemorrhage", "intracranial haemorrhage", "intracranial bleed", "ICH"]),
    "intraparenchymal hemorrhage": (True, [
        "intraparenchymal hemorrhage", "intraparenchymal haemorrhage", "intraparenchymal hematoma",
        "intracerebral hemorrhage", "intracerebral haemorrhage", "intracerebral hematoma",
        "parenchymal hemorrhage", "parenchymal hematoma",
    ]),
    "subdural hematoma": (True, [
        "subdural hematoma", "subdural haematoma", "subdural hemorrhage", "subdural haemorrhage",
        "subdural collection", "SDH",
    ]),
    "epidural hematoma": (True, [
        "epidural hematoma", "epidural haematoma", "extradural hematoma", "extradural haematoma",
        "epidural hemorrhage", "extradural haemorrhage", "EDH",
    ]),
    "subarachnoid hemorrhage": (True, ["subarachnoid hemorrhage", "subarachnoid haemorrhage", "SAH"]),
    "intraventricular hemorrhage": (True, ["intraventricular hemorrhage", "intraventricular haemorrhage", "IVH"]),
    "hematoma": (True, ["hematoma", "haematoma", "hematomas", "haematomas"]),
    "contusion": (True, ["contusion", "contusions"]),
    "infarct": (True, ["infarct", "infarcts", "infarction", "infarcts"]),
    "mass": (True, ["mass", "masses"]),
    "lesion": (True, ["lesion", "lesions"]),
    "tumor": (True, ["tumor", "tumour", "tumors", "tumours", "neoplasm"]),
    "metastasis": (True, ["metastasis", "metastases", "metastatic deposit", "metastatic deposits"]),
    "meningioma": (True, ["meningioma"]),
    "cyst": (True, ["cyst", "cysts"]),
    "abscess": (True, ["abscess", "abscesses"]),
    "aneurysm": (True, ["aneurysm", "aneurysms"]),
    "calcification": (True, ["calcification", "calcifications"]),
    "midline shift": (True, ["midline shift", "shift of the midline"]),
    "edema": (False, ["edema", "oedema", "vasogenic edema", "cerebral edema", "perilesional edema"]),
    "mass effect": (False, ["mass effect"]),
    "hydrocephalus": (False, ["hydrocephalus"]),
    "herniation": (False, ["herniation", "subfalcine herniation", "uncal herniation", "tonsillar herniation"]),
    "fracture": (False, ["fracture", "fractures"]),
    "thrombosis": (False, ["thrombosis", "thrombus"]),
    "restricted diffusion": (False, ["restricted diffusion", "diffusion restriction"]),
    "atrophy": (False, ["atrophy"]),
}

REGIONS: dict[str, list[str]] = {
    "frontal": ["frontal"],
    "temporal": ["temporal"],
    "parietal": ["parietal"],
    "occipital": ["occipital"],
    "cerebellar": ["cerebellar", "cerebellum"],
    "thalamus": ["thalamus", "thalamic"],
    "basal ganglia": ["basal ganglia"],
    "caudate": ["caudate"],
    "putamen": ["putamen", "lentiform"],
    "pons": ["pons", "pontine"],
    "midbrain": ["midbrain"],
    "medulla": ["medulla"],
    "brainstem": ["brainstem", "brain stem"],
    "insula": ["insula", "insular"],
    "corona radiata": ["corona radiata"],
    "centrum semiovale": ["centrum semiovale"],
    "internal capsule": ["internal capsule"],
    "periventricular": ["periventricular"],
    "posterior fossa": ["posterior fossa"],
    "cerebellopontine angle": ["cerebellopontine angle"],
}

STRUCTURES: dict[str, list[str]] = {
    "lobe": ["lobe", "lobes"],
    "hemisphere": ["hemisphere", "hemispheres"],
    "lateral ventricle": ["lateral ventricle", "lateral ventricles"],
    "ventricle": ["ventricle", "ventricles"],
    "middle cerebral artery": ["middle cerebral artery", "MCA"],
    "internal carotid artery": ["internal carotid artery", "ICA"],
    "posterior cerebral artery": ["posterior cerebral artery", "PCA"],
    "anterior cerebral artery": ["anterior cerebral artery", "ACA"],
    "vertebral artery": ["vertebral artery"],
    "basilar artery": ["basilar artery"],
    "mastoid": ["mastoid", "mastoid air cells"],
    "orbit": ["orbit", "orbits"],
    "frontal sinus": ["frontal sinus"],
    "maxillary sinus": ["maxillary sinus"],
    "sphenoid sinus": ["sphenoid sinus"],
    "ethmoid sinus": ["ethmoid sinus", "ethmoid air cells"],
    "sinus": ["sinus", "sinuses"],
    "convexity": ["convexity"],
}


@dataclass(frozen=True)
class Term:
    kind: str
    canonical: str
    start: int
    end: int
    text: str


_LOOKUP: dict[str, tuple[str, str]] = {}


def _add(kind: str, canonical: str, surfaces: list[str]) -> None:
    for s in [canonical, *surfaces]:
        _LOOKUP.setdefault(re.sub(r"\s+", " ", s.lower()), (kind, canonical))


for _c, (_m, _syn) in FINDINGS.items():
    _add(FINDING, _c, _syn)
for _c, _syn in REGIONS.items():
    _add(REGION, _c, _syn)
for _c, _syn in STRUCTURES.items():
    _add(STRUCTURE, _c, _syn)

_surfaces = sorted(_LOOKUP, key=len, reverse=True)
TERM_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(s).replace(r"\ ", r"\s+") for s in _surfaces) + r")\b",
    re.IGNORECASE,
)


def find_terms(text: str, offset: int = 0) -> list[Term]:
    out = []
    for m in TERM_RE.finditer(text):
        kind, canon = _LOOKUP[re.sub(r"\s+", " ", m.group().lower())]
        out.append(Term(kind, canon, m.start() + offset, m.end() + offset, m.group()))
    return out


def is_measurable(canonical: str) -> bool:
    entry = FINDINGS.get(canonical)
    return bool(entry and entry[0])


def finding_patterns() -> list[dict]:
    """spaCy EntityRuler patterns: every finding surface -> canonical label."""
    pats = []
    for canon, (_m, syn) in FINDINGS.items():
        for s in {canon, *syn}:
            pats.append({"label": canon, "pattern": s})
    return pats

from medtrace_qa import QAConfig, ReportDraft
from medtrace_qa.checks import (
    completeness_check as comp,
    evidence_check as ev,
    laterality_check as lat,
    measurement_check as meas,
    negation_check as neg,
)

from .conftest import draft, load


def ids(flags):
    return [f.check_id for f in flags]


# ---------------- laterality ----------------
def test_laterality_tp_flipped_sections():
    fl = lat.run(load("flipped_laterality"))
    assert len(fl) == 1 and fl[0].severity == "blocking"
    assert fl[0].section == "Impression" and "Right" in fl[0].evidence


def test_laterality_tp_hematoma_in_the_left_lobe_form():
    d = draft(Findings="Hematoma in the left frontal lobe.", Impression="Right frontal hematoma.")
    assert len(lat.run(d)) == 1


def test_laterality_tp_metadata_contradiction():
    fl = lat.run(load("laterality_metadata_conflict"))
    assert len(fl) == 1 and "metadata" in fl[0].message


def test_laterality_tn_consistent():
    d = draft(Findings="Left frontal hematoma.", Impression="Left frontal hematoma.")
    assert lat.run(d) == []


def test_laterality_tn_both_sides_and_bilateral():
    assert lat.run(load("laterality_both_sides")) == []


def test_laterality_tn_different_entities():
    d = draft(Findings="Left frontal hematoma.", Impression="Right parietal infarct.")
    assert lat.run(d) == []


def test_laterality_tn_metadata_matches_or_mixed():
    d = ReportDraft(
        sections={"Findings": "Left frontal hematoma.", "Impression": "Right parietal infarct."},
        study_metadata={"laterality": "left"},
    )
    assert lat.run(d) == []


def test_laterality_tn_clean_report_with_metadata():
    assert lat.run(load("clean_report")) == []


# ---------------- measurement ----------------
def test_measurement_tp_contradiction():
    fl = meas.run(load("contradicted_measurement"))
    blocking = [f for f in fl if f.severity == "blocking"]
    assert len(blocking) == 1 and blocking[0].evidence == "25 mm" and blocking[0].section == "Impression"


def test_measurement_tp_multiaxis_and_range():
    d = draft(Findings="Mass measuring 3.2 x 2.1 cm.", Impression="Mass measuring 4.5 x 2.1 cm.")
    assert len(meas.run(d)) == 1
    d = draft(Findings="Cyst measuring 5-7 mm.", Impression="Cyst measuring 12 mm.")
    assert len(meas.run(d)) == 1


def test_measurement_tn_cm_equals_mm():
    assert [f for f in meas.run(load("consistent_units_mm_cm")) if f.severity == "blocking"] == []


def test_measurement_tn_overlapping_range_and_single_largest_axis():
    d = draft(Findings="Cyst measuring 5-7 mm.", Impression="Cyst measuring 6 mm.")
    assert meas.run(d) == []
    d = draft(Findings="Mass measuring 3.2 x 2.1 cm.", Impression="Mass measuring 3.2 cm.")
    assert meas.run(d) == []


def test_measurement_tn_comparison_and_multiple_lesions():
    assert meas.run(load("growth_comparison")) == []
    d = draft(Findings="Hematoma 5 mm. Another hematoma 9 mm.", Impression="Hematoma 7 mm.")
    assert meas.run(d) == []


def test_measurement_tn_different_sides_not_same_lesion():
    d = draft(Findings="Left frontal hematoma 5 mm.", Impression="Right frontal hematoma 9 mm.")
    assert meas.run(d) == []


def test_measurement_tn_no_unit_or_no_lesion():
    d = draft(Findings="Hematoma 5.", Impression="Hematoma 9.")
    assert meas.run(d) == []
    d = draft(Technique="5 mm slices", Findings="Slice thickness 5 mm.", Impression="Thickness 9 mm.")
    assert meas.run(d) == []


def test_measurement_advisory_mixed_units():
    fl = meas.run(load("mixed_units"))
    adv = [f for f in fl if f.severity == "advisory"]
    assert len(adv) == 1 and adv[0].evidence == "12 mm"


def test_measurement_tn_technique_units_ignored():
    d = load("clean_report")
    d.sections["Technique"] = "5 mm slices."
    assert [f for f in meas.run(d) if f.severity == "advisory"] == []


def test_measurement_parse_forms():
    m = meas.parse_measurements("3.2 x 2.1 cm, 5-7 mm, 12-mm, 2x3 cm, 4 x 5")
    assert [x.units for x in m] == [["cm", "cm"], ["mm"], ["mm"], ["cm", "cm"]]


# ---------------- negation ----------------
def test_negation_tp_findings_negated_impression_asserted():
    fl = neg.run(load("negation_reversal"))
    assert len(fl) == 1 and fl[0].severity == "blocking" and fl[0].section == "Impression"
    assert "negated in Findings but asserted in Impression" in fl[0].message


def test_negation_tp_reverse():
    fl = neg.run(load("negation_reversal_reverse"))
    assert len(fl) == 1 and "asserted in Findings but negated in Impression" in fl[0].message


def test_negation_tp_dropped_no():
    d = draft(Findings="No midline shift.", Impression="Midline shift.")
    assert len(neg.run(d)) == 1


def test_negation_tn_consistent():
    assert neg.run(load("negation_consistent")) == []


def test_negation_tn_double_negative_and_hedge_and_pseudo():
    assert neg.run(load("negation_double_negative")) == []
    assert neg.run(load("negation_hedged")) == []
    assert neg.run(load("negation_pseudo")) == []


def test_negation_tn_stacked_negation():
    d = draft(Findings="No evidence of absence of hemorrhage.", Impression="Hemorrhage.")
    assert neg.run(d) == []


def test_negation_tn_mixed_within_section():
    d = draft(Findings="No hemorrhage on the right. Left hemorrhage is seen.", Impression="Hemorrhage.")
    assert neg.run(d) == []


def test_negation_tn_generic_vs_specific_term():
    d = draft(Findings="No hemorrhage.", Impression="Subarachnoid hemorrhage.")
    assert neg.run(d) == []


def test_negation_tn_historical():
    d = draft(Findings="No infarct.", Impression="Chronic infarct.")
    assert neg.run(d) == []


def test_negation_tn_different_sides():
    d = draft(Findings="No right subdural hematoma.", Impression="Left subdural hematoma.")
    assert neg.run(d) == []


def test_negation_tn_missing_section():
    assert neg.run(draft(Findings="No hemorrhage.")) == []


# ---------------- completeness ----------------
def test_completeness_tp_missing_technique():
    d = load("missing_technique")
    fl = comp.run(d)
    assert [f.severity for f in fl if "missing" in f.message] == ["blocking"]
    assert comp.summarize(d) == {
        "required": ["Technique", "Findings", "Impression"],
        "present": ["Findings", "Impression"],
        "missing": ["Technique"],
    }


def test_completeness_tp_empty_section():
    fl = comp.run(load("empty_impression"))
    assert len(fl) == 1 and fl[0].severity == "blocking" and "empty" in fl[0].message


def test_completeness_advisory_short_section():
    fl = comp.run(load("short_impression"))
    assert len(fl) == 1 and fl[0].severity == "advisory"


def test_completeness_tn_clean_and_aliases():
    assert comp.run(load("clean_report")) == []
    d = draft(Protocol="Axial NCCT.", report="Left frontal hematoma is seen here.", Conclusion="Left frontal hematoma.")
    assert comp.run(d) == [] and comp.summarize(d)["missing"] == []


def test_completeness_min_words_override_and_template():
    cfg = QAConfig(min_section_words=0)
    assert comp.run(load("short_impression"), cfg) == []
    assert comp.summarize(load("clean_report"), QAConfig(template="brain_mri"))["missing"] == []


def test_completeness_bad_template_never_raises():
    assert comp.run(load("clean_report"), QAConfig(template="../evil")) == []
    assert comp.run(load("clean_report"), QAConfig(template="nonexistent")) == []


# ---------------- evidence ----------------
def test_evidence_tp_unreferenced_finding():
    fl = ev.run(load("evidence_missing"))
    assert [f.evidence for f in fl] == ["Small infarct in the right parietal lobe."]
    assert fl[0].severity == "advisory"


def test_evidence_tn_referenced_and_negated_sentences():
    assert ev.run(load("clean_report")) == []


def test_evidence_tn_no_series_metadata():
    assert ev.run(draft(Findings="Left frontal hematoma.")) == []
    d = ReportDraft(sections={"Findings": "Left frontal hematoma."}, study_metadata={"series_descriptions": []})
    assert ev.run(d) == []

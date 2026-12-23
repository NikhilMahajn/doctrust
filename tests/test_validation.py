"""Deterministic validation tests for the DocTrust playground workflow."""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

from playground_workflow.validation.validation import (
    DEFAULT_POLICY,
    ValidationPolicy,
    observation_from_workflow_facts,
    validate_marksheet,
)


def _clean_extraction() -> dict[str, Any]:
    return {
        "student_name": "Asha Verma",
        "student_id": "STU-2026-001",
        "institution_name": "Northfield Demonstration Academy",
        "secondary_student_name": None,
        "secondary_student_id": None,
        "total_obtained": 339,
        "total_max": 400,
        "percentage": 84.75,
        "page_number": 1,
        "stated_total_pages": 1,
        "declared_total_credits": 10,
        "subjects": [
            {"subject_name": "English", "max_marks": 100, "obtained_marks": 85, "credits": 2},
            {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 92, "credits": 3},
            {"subject_name": "Science", "max_marks": 100, "obtained_marks": 78, "credits": 3},
            {"subject_name": "Social Studies", "max_marks": 100, "obtained_marks": 84, "credits": 2},
        ],
    }


def _evidence_for(extraction: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    critical = [
        "student_name",
        "student_id",
        "institution_name",
        "total_obtained",
        "total_max",
        "percentage",
        "page_number",
        "stated_total_pages",
    ]
    if extraction.get("declared_total_credits") not in (None, ""):
        critical.append("declared_total_credits")
    for secondary in ("secondary_student_name", "secondary_student_id"):
        if extraction.get(secondary) not in (None, ""):
            critical.append(secondary)
    for key in critical:
        if extraction.get(key) in (None, ""):
            continue
        fields[key] = {
            "status": "present",
            "readability": "clear",
            "confidence": "0.99",
            "page_number": 1,
            "evidence_text": f'page 1: visible "sample supporting text"',
            "value": extraction.get(key),
        }
    for index, _row in enumerate(extraction.get("subjects") or []):
        fields[f"subjects[{index}]"] = {
            "status": "present",
            "readability": "clear",
            "confidence": "0.99",
            "page_number": 1,
            "evidence_text": f"page 1: subject row {index + 1} is visible",
        }
    return {"document": {"legibility": "clear"}, "fields": fields}


def _clean_observation() -> dict[str, Any]:
    extraction = _clean_extraction()
    return {
        "document_id": "clean-test",
        "classification": {"label": "academic_marksheet"},
        "pages": {"page_count": 1},
        "extraction": extraction,
        "evidence": _evidence_for(extraction),
    }


def _with_extraction(**updates: Any) -> dict[str, Any]:
    observation = copy.deepcopy(_clean_observation())
    observation["extraction"].update(updates)
    observation["evidence"] = _evidence_for(observation["extraction"])
    return observation


def _outcomes(result: Any) -> dict[str, str]:
    return {finding.rule_id: finding.outcome for finding in result.findings}


def _reason_codes(result: Any) -> set[str]:
    return {finding.reason_code for finding in result.findings if finding.outcome != "pass"}


def test_clean_marksheet_is_accepted() -> None:
    result = validate_marksheet(_clean_observation())
    assert result.decision == "ACCEPT"
    assert result.decision_reasons == ("All deterministic validation and evidence checks passed.",)
    assert all(finding.outcome == "pass" for finding in result.findings)
    assert result.computed["subject_obtained_sum"] == "339"
    assert result.computed["subject_max_sum"] == "400"
    assert result.computed["expected_percentage_rounded"] == "84.75"
    assert result.policy_version == DEFAULT_POLICY.version


def test_unrelated_document_abstains() -> None:
    observation = _clean_observation()
    observation["classification"] = {"label": "unrelated_document"}
    result = validate_marksheet(observation)
    assert result.decision == "ABSTAIN"
    assert "classification.unrelated_document" in _reason_codes(result)


def test_missing_classification_sends_for_review() -> None:
    observation = _clean_observation()
    observation["classification"] = {}
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "classification.missing" in _reason_codes(result)


def test_unreadable_document_abstains_before_field_checks() -> None:
    observation = _clean_observation()
    observation["evidence"] = {"document": {"legibility": "unreadable"}, "fields": {}}
    result = validate_marksheet(observation)
    assert result.decision == "ABSTAIN"
    assert "abstention.document_unreadable" in _reason_codes(result)
    assert not any(finding.category in {"identity", "totals"} for finding in result.findings)


def test_missing_student_id_sends_for_review_without_inventing_it() -> None:
    observation = _clean_observation()
    observation["extraction"]["student_id"] = None
    observation["evidence"] = _evidence_for(observation["extraction"])
    observation["evidence"]["fields"]["student_id"] = {
        "status": "missing",
        "readability": "clear",
        "page_number": 1,
        "evidence_text": "page 1: student ID is not printed",
    }
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "identity.required_missing" in _reason_codes(result)
    assert "evidence.missing" in _reason_codes(result)
    assert result.field_statuses["student_id"] == "missing"
    assert observation["extraction"]["student_id"] is None


def test_missing_core_identity_abstains() -> None:
    observation = _with_extraction(student_name=None, student_id=None)
    result = validate_marksheet(observation)
    assert result.decision == "ABSTAIN"
    assert "abstention.no_core_identity" in _reason_codes(result)


def test_obtained_total_above_maximum_sends_for_review() -> None:
    observation = _with_extraction(total_obtained=401, percentage=100.25)
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "totals.obtained_exceeds_max" in _reason_codes(result)
    assert "percentage.out_of_range" in _reason_codes(result)


def test_negative_marks_and_obtained_above_subject_max_fail() -> None:
    observation = _clean_observation()
    row = observation["extraction"]["subjects"][0]
    row["max_marks"] = 100
    row["obtained_marks"] = 101
    observation["extraction"]["subjects"][1]["obtained_marks"] = -1
    observation["evidence"] = _evidence_for(observation["extraction"])
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "marks.obtained_exceeds_max" in _reason_codes(result)
    assert "marks.negative_value" in _reason_codes(result)
    assert "totals.incomplete_rows" in _reason_codes(result)


def test_subject_sum_mismatch_with_declared_total() -> None:
    observation = _with_extraction(total_obtained=349, percentage=87.25)
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    mismatch = [
        finding
        for finding in result.findings
        if finding.rule_id == "totals.subject_obtained_matches_declared"
    ]
    assert len(mismatch) == 1
    assert mismatch[0].outcome == "fail"
    assert mismatch[0].reason_code == "totals.mismatch"


def test_subject_max_sum_mismatch() -> None:
    observation = _with_extraction(total_max=500, percentage=84.75)
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "totals.mismatch" in _reason_codes(result)
    assert "percentage.mismatch" in _reason_codes(result)


def test_percentage_mismatch_and_rounding_tolerance_use_decimal() -> None:
    wrong = _with_extraction(percentage=91.5)
    wrong_result = validate_marksheet(wrong)
    assert wrong_result.decision == "SEND_FOR_REVIEW"
    assert "percentage.mismatch" in _reason_codes(wrong_result)

    # 2/3 of 100 is 66.666..., displayed as 66.67; Decimal rounding allows it.
    exact_rounding = _with_extraction(
        total_obtained=2,
        total_max=3,
        percentage="66.67",
        declared_total_credits=None,
        subjects=[
            {"subject_name": "Only subject", "max_marks": 3, "obtained_marks": 2, "credits": None}
        ],
    )
    rounded_result = validate_marksheet(exact_rounding)
    assert rounded_result.decision == "ACCEPT", rounded_result.decision_reasons

    # 0.01 outside the rounded value must fail; no silent truncation.
    outside = _with_extraction(
        total_obtained=2,
        total_max=3,
        percentage="66.65",
        declared_total_credits=None,
        subjects=[
            {"subject_name": "Only subject", "max_marks": 3, "obtained_marks": 2, "credits": None}
        ],
    )
    outside_result = validate_marksheet(outside)
    assert "percentage.mismatch" in _reason_codes(outside_result)


def test_missing_subjects_is_incomplete_record() -> None:
    observation = _with_extraction(subjects=[])
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "marks.subjects_missing" in _reason_codes(result)


def test_incomplete_subject_row_sends_for_review() -> None:
    observation = _clean_observation()
    observation["extraction"]["subjects"][2]["obtained_marks"] = None
    observation["evidence"] = _evidence_for(observation["extraction"])
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "marks.value_missing" in _reason_codes(result)
    assert "totals.incomplete_rows" in _reason_codes(result)


def test_conflicting_identity_sends_for_review() -> None:
    observation = _with_extraction(
        secondary_student_name="Asha Verma",
        secondary_student_id="STU-2026-999",
    )
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    conflicts = [
        finding
        for finding in result.findings
        if finding.reason_code == "identity.secondary_conflict"
    ]
    assert len(conflicts) == 1
    assert conflicts[0].rule_id == "identity.secondary_id"


def test_identity_normalisation_only_collapses_case_and_whitespace() -> None:
    observation = _with_extraction(
        student_name="  Asha   VERMA ",
        secondary_student_name="asha verma",
        student_id="STU-2026-001",
        secondary_student_id="stu-2026-001",
    )
    result = validate_marksheet(observation)
    assert result.decision == "ACCEPT", result.decision_reasons


def test_missing_page_is_detected() -> None:
    observation = _with_extraction(page_number=1, stated_total_pages=2)
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "completeness.missing_page" in _reason_codes(result)


def test_missing_page_count_metadata_sends_for_review() -> None:
    observation = _clean_observation()
    del observation["pages"]
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "completeness.page_count_missing" in _reason_codes(result)


def test_extra_page_sends_for_review() -> None:
    observation = _clean_observation()
    observation["pages"] = {"page_count": 2}
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "completeness.extra_page" in _reason_codes(result)


def test_credits_mismatch_sends_for_review() -> None:
    observation = _with_extraction(declared_total_credits=11)
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "credits.total_mismatch" in _reason_codes(result)


def test_optional_credits_absent_are_not_invented() -> None:
    observation = _clean_observation()
    observation["extraction"]["declared_total_credits"] = None
    for row in observation["extraction"]["subjects"]:
        row["credits"] = None
    observation["evidence"] = _evidence_for(observation["extraction"])
    result = validate_marksheet(observation)
    assert result.decision == "ACCEPT", result.decision_reasons


def test_low_confidence_alone_requires_review() -> None:
    observation = _clean_observation()
    observation["evidence"]["fields"]["percentage"]["confidence"] = "0.55"
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "evidence.low_confidence" in _reason_codes(result)
    assert "evidence.supported" not in {
        finding.reason_code
        for finding in result.findings
        if finding.field_names == ("percentage",)
    }


def test_model_confidence_is_not_proof_without_quote_or_page() -> None:
    observation = _clean_observation()
    del observation["evidence"]["fields"]["student_name"]["evidence_text"]
    del observation["evidence"]["fields"]["student_name"]["page_number"]
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "evidence.missing_quote" in _reason_codes(result)
    assert "evidence.missing_page_reference" in _reason_codes(result)


def test_missing_evidence_record_requires_review() -> None:
    observation = _clean_observation()
    del observation["evidence"]["fields"]["subjects[0]"]
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert result.field_statuses["subjects[0]"] == "missing_evidence"
    assert "evidence.missing" in _reason_codes(result)


def test_contradictory_evidence_value_requires_review() -> None:
    observation = _clean_observation()
    observation["evidence"]["fields"]["total_obtained"]["value"] = 349
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "evidence.contradictory_value" in _reason_codes(result)


def test_uncertain_readability_status_requires_review() -> None:
    observation = _clean_observation()
    record = observation["evidence"]["fields"]["subjects[1]"]
    record["status"] = "uncertain"
    record["readability"] = "low"
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "evidence.uncertain" in _reason_codes(result)
    assert "evidence.unclear_readability" in _reason_codes(result)


def test_not_numeric_values_are_rejected_not_corrected() -> None:
    observation = _clean_observation()
    observation["extraction"]["total_obtained"] = "339 (approx)"
    observation["evidence"] = _evidence_for(observation["extraction"])
    result = validate_marksheet(observation)
    assert result.decision == "SEND_FOR_REVIEW"
    assert "totals.not_numeric" in _reason_codes(result)
    assert observation["extraction"]["total_obtained"] == "339 (approx)"


def test_currency_grouped_numbers_parse_with_decimal() -> None:
    observation = _with_extraction(total_obtained="339", total_max="1,000", percentage="33.90")
    observation["extraction"]["subjects"][0]["max_marks"] = "1,000"
    observation["extraction"]["subjects"] = [
        {
            "subject_name": "Only subject",
            "max_marks": "1,000",
            "obtained_marks": "339",
            "credits": None,
        }
    ]
    observation["extraction"]["declared_total_credits"] = None
    observation["evidence"] = _evidence_for(observation["extraction"])
    result = validate_marksheet(observation)
    assert result.decision == "ACCEPT", result.decision_reasons
    assert result.computed["subject_obtained_sum"] == "339"
    assert result.computed["expected_percentage_rounded"] == "33.90"


def test_observation_from_workflow_facts_requires_evidence_sidecar() -> None:
    extraction = _clean_extraction()
    facts = {
        "classify_document": {"label": "academic_marksheet"},
        "extract_marksheet": extraction,
    }
    observation = observation_from_workflow_facts(facts, page_count=1, document_id="flow-1")
    result_without_evidence = validate_marksheet(observation)
    assert result_without_evidence.decision == "SEND_FOR_REVIEW"
    assert "evidence.missing" in _reason_codes(result_without_evidence)

    with_evidence = dict(observation)
    with_evidence["evidence"] = _evidence_for(extraction)
    result = validate_marksheet(with_evidence)
    assert result.decision == "ACCEPT"
    assert result.document_id == "flow-1"


def test_validation_is_deterministic_for_same_input() -> None:
    observation = _clean_observation()
    first = validate_marksheet(observation).model_dump()
    second = validate_marksheet(observation).model_dump()
    assert first == second


def test_policy_is_immutable_and_decimal_typed() -> None:
    assert isinstance(DEFAULT_POLICY.percentage_tolerance, Decimal)
    try:
        DEFAULT_POLICY.percentage_tolerance = Decimal("1")  # type: ignore[misc]
    except Exception as exc:  # Pydantic frozen model raises ValidationError
        assert exc.__class__.__name__ == "ValidationError"
    else:  # pragma: no cover
        raise AssertionError("ValidationPolicy must be frozen")

    relaxed = ValidationPolicy(require_evidence=False)
    observation = _clean_observation()
    observation["evidence"] = {"document": {"legibility": "clear"}, "fields": {}}
    result = validate_marksheet(observation, relaxed)
    assert result.decision == "ACCEPT"
    assert all(outcome == "not_required" for outcome in result.field_statuses.values())

"""Unit tests for DocTrust's Pydantic data contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from doctrust.models import (
    DocumentDecision,
    DocumentStatus,
    ExtractedField,
    ExtractionResult,
    FieldDecision,
    FieldDecisionStatus,
    Readability,
    Severity,
    ValidationIssue,
)


def make_extracted_field(**overrides: object) -> ExtractedField:
    data: dict[str, object] = {
        "field_name": "student_name",
        "value": "Asha Rao",
        "raw_text": "Name: Asha Rao",
        "page_number": 1,
        "evidence_text": "Asha Rao",
        "bounding_box": (0.1, 0.2, 0.5, 0.3),
        "readability": "clear",
    }
    data.update(overrides)
    return ExtractedField(**data)


def make_validation_issue(**overrides: object) -> ValidationIssue:
    data: dict[str, object] = {
        "rule_id": "marks.total_mismatch",
        "field_names": ["marks_obtained", "maximum_marks"],
        "severity": "error",
        "message": "Obtained marks exceed maximum marks.",
        "evidence": ["Page 1: 90 / 80"],
    }
    data.update(overrides)
    return ValidationIssue(**data)


def make_field_decision(**overrides: object) -> FieldDecision:
    data: dict[str, object] = {
        "field_name": "marks_obtained",
        "value": 78,
        "status": "accepted",
        "reason": "Matches printed marks and evidence.",
        "page_references": [1],
    }
    data.update(overrides)
    return FieldDecision(**data)


def make_document_decision(**overrides: object) -> DocumentDecision:
    data: dict[str, object] = {
        "document_id": "doc-001",
        "status": "accept",
        "field_decisions": [make_field_decision()],
        "validation_issues": [],
        "review_reasons": [],
    }
    data.update(overrides)
    return DocumentDecision(**data)


def test_extracted_field_valid_data_and_enums() -> None:
    field = make_extracted_field()
    assert field.readability is Readability.CLEAR
    assert field.value == "Asha Rao"
    assert field.bounding_box == (0.1, 0.2, 0.5, 0.3)

    field_by_enum = make_extracted_field(readability=Readability.UNCERTAIN)
    assert field_by_enum.readability is Readability.UNCERTAIN


def test_extraction_result_valid_data() -> None:
    result = ExtractionResult(
        document_id="doc-001",
        document_type="marksheet",
        fields=[make_extracted_field(), make_extracted_field(page_number=2)],
        pages_read=2,
        warnings=["Page 2 has a low-contrast stamp."],
    )
    assert result.document_id == "doc-001"
    assert len(result.fields) == 2
    assert result.pages_read == 2


def test_validation_issue_and_decisions_valid_data() -> None:
    issue = make_validation_issue()
    assert issue.severity is Severity.ERROR

    document_decision = make_document_decision(
        status="send_for_review",
        validation_issues=[issue],
        review_reasons=["Arithmetic mismatch requires reviewer confirmation."],
    )
    assert document_decision.status is DocumentStatus.SEND_FOR_REVIEW
    assert document_decision.field_decisions[0].status is FieldDecisionStatus.ACCEPTED


@pytest.mark.parametrize(
    ("readability", "value", "evidence_text"),
    [
        ("unreadable", None, ""),
        ("not_present", None, ""),
        ("uncertain", "7?", "7?"),
        ("uncertain", None, "partially visible"),
    ],
)
def test_extracted_field_allows_missing_values_when_appropriate(
    readability: str, value: object, evidence_text: str
) -> None:
    field = make_extracted_field(
        readability=readability,
        value=value,
        evidence_text=evidence_text,
    )
    assert field.readability is Readability(readability)
    assert field.value == value


def test_extracted_field_rejects_missing_required_fields() -> None:
    with pytest.raises(ValidationError):
        ExtractedField(  # type: ignore[call-arg]
            field_name="student_name",
            value="Asha Rao",
            raw_text="Asha Rao",
            page_number=1,
            readability="clear",
        )


def test_clear_field_requires_value_and_unreadable_rejects_value() -> None:
    with pytest.raises(ValidationError):
        make_extracted_field(readability="clear", value=None)
    with pytest.raises(ValidationError):
        make_extracted_field(readability="unreadable", value="guessed")
    with pytest.raises(ValidationError):
        make_extracted_field(readability="not_present", value="guessed")


@pytest.mark.parametrize("bad_readability", ["good", "", "CLEAR", 1, None])
def test_extracted_field_rejects_invalid_readability(bad_readability: object) -> None:
    with pytest.raises(ValidationError):
        make_extracted_field(readability=bad_readability)


@pytest.mark.parametrize("bad_severity", ["fatal", "", 2, None])
def test_validation_issue_rejects_invalid_severity(bad_severity: object) -> None:
    with pytest.raises(ValidationError):
        make_validation_issue(severity=bad_severity)


@pytest.mark.parametrize("bad_field_status", ["approved", "", 1, None])
def test_field_decision_rejects_invalid_status(bad_field_status: object) -> None:
    with pytest.raises(ValidationError):
        make_field_decision(status=bad_field_status)


@pytest.mark.parametrize("bad_document_status", ["reject", "approved", "", "ACCEPT", 1])
def test_document_decision_rejects_invalid_status(bad_document_status: object) -> None:
    with pytest.raises(ValidationError):
        make_document_decision(status=bad_document_status)


@pytest.mark.parametrize("bad_page", [0, -1, "1", 1.5, True])
def test_extracted_field_rejects_malformed_page_number(bad_page: object) -> None:
    with pytest.raises(ValidationError):
        make_extracted_field(page_number=bad_page)


@pytest.mark.parametrize(
    "bad_references",
    [
        [],
        [0],
        [-1],
        ["1"],
        [1.0],
        [True],
        [1, 1],
        "page 1",
        [None],
    ],
)
def test_field_decision_rejects_malformed_page_references(
    bad_references: object,
) -> None:
    with pytest.raises(ValidationError):
        make_field_decision(page_references=bad_references)


@pytest.mark.parametrize(
    "bad_bbox",
    [
        (0.1, 0.2, 0.3),
        (0.1, 0.2, 0.3, 0.4, 0.5),
        (-0.1, 0.2, 0.3, 0.4),
        (0.1, 0.2, 1.1, 0.4),
        (0.5, 0.2, 0.4, 0.4),
        (0.1, 0.5, 0.4, 0.4),
        (0.1, 0.2, "0.3", 0.4),
        (0.1, 0.2, True, 0.4),
        (0.1, 0.2, float("nan"), 0.4),
        "0.1,0.2,0.3,0.4",
    ],
)
def test_extracted_field_rejects_malformed_bounding_box(bad_bbox: object) -> None:
    with pytest.raises(ValidationError):
        make_extracted_field(bounding_box=bad_bbox)


def test_incorrect_data_types_are_rejected() -> None:
    with pytest.raises(ValidationError):
        make_extracted_field(field_name=123)
    with pytest.raises(ValidationError):
        make_extracted_field(value=["Asha Rao"])
    with pytest.raises(ValidationError):
        make_extracted_field(raw_text=123)
    with pytest.raises(ValidationError):
        make_extracted_field(evidence_text=None)
    with pytest.raises(ValidationError):
        ExtractionResult(
            document_id="doc-001",
            document_type="marksheet",
            fields="not-a-list",
            pages_read=1,
            warnings=[],
        )
    with pytest.raises(ValidationError):
        ExtractionResult(
            document_id="doc-001",
            document_type="marksheet",
            fields=[make_extracted_field()],
            pages_read="1",  # type: ignore[arg-type]
            warnings=[],
        )
    with pytest.raises(ValidationError):
        make_validation_issue(field_names="marks_obtained")
    with pytest.raises(ValidationError):
        make_validation_issue(message=123)
    with pytest.raises(ValidationError):
        make_document_decision(field_decisions={"marks_obtained": 78})
    with pytest.raises(ValidationError):
        make_document_decision(review_reasons=[123])


def test_unexpected_fields_are_forbidden() -> None:
    with pytest.raises(ValidationError):
        ExtractedField(  # type: ignore[call-arg]
            field_name="student_name",
            value="Asha Rao",
            raw_text="Name: Asha Rao",
            page_number=1,
            evidence_text="Asha Rao",
            readability="clear",
            unexpected="value",
        )
    with pytest.raises(ValidationError):
        DocumentDecision(
            document_id="doc-001",
            status="accept",
            field_decisions=[],
            validation_issues=[],
            review_reasons=[],
            unexpected=True,
        )


def test_extraction_result_checks_page_references_against_pages_read() -> None:
    with pytest.raises(ValidationError):
        ExtractionResult(
            document_id="doc-001",
            document_type="transcript",
            fields=[make_extracted_field(page_number=2)],
            pages_read=1,
            warnings=[],
        )


def test_assignment_validation_is_enforced() -> None:
    document = make_document_decision()
    with pytest.raises(ValidationError):
        document.status = "invalid"  # type: ignore[assignment]
    with pytest.raises(ValidationError):
        document.document_id = 123  # type: ignore[assignment]

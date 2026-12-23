"""Pydantic data contracts for DocTrust extraction and validation results.

These models define the typed boundaries between document extraction,
deterministic validation, and downstream evaluation/UI layers. They do not
perform inference or implement business rules.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Annotated, Any, Self, TypeVar

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PositivePageNumber = Annotated[int, Field(ge=1)]
ScalarValue = str | int | Annotated[float, Field(allow_inf_nan=False)] | bool
NormalizedBoundingBox = tuple[float, float, float, float]


class Readability(StrEnum):
    """Reliability of an extracted field's visual reading."""

    CLEAR = "clear"
    UNCERTAIN = "uncertain"
    UNREADABLE = "unreadable"
    NOT_PRESENT = "not_present"


class Severity(StrEnum):
    """Importance of a validation issue."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class FieldDecisionStatus(StrEnum):
    """Outcome recorded for an individual field decision."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    ABSTAINED = "abstained"


class DocumentStatus(StrEnum):
    """Allowed final statuses for a document decision."""

    ACCEPT = "accept"
    SEND_FOR_REVIEW = "send_for_review"
    ABSTAIN = "abstain"


EnumT = TypeVar("EnumT", bound=StrEnum)


def _coerce_enum(enum_cls: type[EnumT], value: Any) -> Any:
    """Allow exact string enum values while leaving invalid values to Pydantic."""
    if isinstance(value, enum_cls):
        return value
    if type(value) is str:
        try:
            return enum_cls(value)
        except ValueError:
            return value
    return value


def _readability_before(value: Any) -> Any:
    return _coerce_enum(Readability, value)


def _severity_before(value: Any) -> Any:
    return _coerce_enum(Severity, value)


def _field_status_before(value: Any) -> Any:
    return _coerce_enum(FieldDecisionStatus, value)


def _document_status_before(value: Any) -> Any:
    return _coerce_enum(DocumentStatus, value)


ReadabilityValue = Annotated[Readability, BeforeValidator(_readability_before)]
SeverityValue = Annotated[Severity, BeforeValidator(_severity_before)]
FieldDecisionStatusValue = Annotated[
    FieldDecisionStatus, BeforeValidator(_field_status_before)
]
DocumentStatusValue = Annotated[DocumentStatus, BeforeValidator(_document_status_before)]


class DocTrustModel(BaseModel):
    """Base model enforcing strict types and rejecting unexpected fields."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_assignment=True,
    )


def _validate_bounding_box(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise ValueError("bounding_box must be a 4-item list or tuple of numbers")
    if len(value) != 4:
        raise ValueError("bounding_box must contain exactly 4 coordinates")
    coordinates: list[float] = []
    for coordinate in value:
        if isinstance(coordinate, bool) or not isinstance(coordinate, (int, float)):
            raise ValueError("bounding_box coordinates must be numbers")
        numeric = float(coordinate)
        if not math.isfinite(numeric) or not 0.0 <= numeric <= 1.0:
            raise ValueError(
                "bounding_box coordinates must be finite values between 0 and 1"
            )
        coordinates.append(numeric)
    x0, y0, x1, y1 = coordinates
    if x0 >= x1 or y0 >= y1:
        raise ValueError("bounding_box must satisfy x0 < x1 and y0 < y1")
    return tuple(coordinates)


class ExtractedField(DocTrustModel):
    """A single field read from a document page with its evidence."""

    field_name: NonEmptyStr
    value: ScalarValue | None
    raw_text: str
    page_number: PositivePageNumber
    evidence_text: str
    bounding_box: NormalizedBoundingBox | None = None
    readability: ReadabilityValue

    @field_validator("bounding_box", mode="before")
    @classmethod
    def _check_bounding_box(cls, value: Any) -> Any:
        return _validate_bounding_box(value)

    @model_validator(mode="after")
    def _check_readability_consistency(self) -> Self:
        if self.readability is Readability.CLEAR and self.value is None:
            raise ValueError("value is required when readability is 'clear'")
        if self.readability is Readability.UNREADABLE and self.value is not None:
            raise ValueError("value must be None when readability is 'unreadable'")
        if self.readability is Readability.NOT_PRESENT and self.value is not None:
            raise ValueError("value must be None when readability is 'not_present'")
        return self


class ExtractionResult(DocTrustModel):
    """All fields extracted from one document together with read coverage."""

    document_id: NonEmptyStr
    document_type: NonEmptyStr
    fields: list[ExtractedField]
    pages_read: PositivePageNumber
    warnings: list[NonEmptyStr]

    @model_validator(mode="after")
    def _check_field_pages_within_pages_read(self) -> Self:
        invalid_pages = [
            field.page_number
            for field in self.fields
            if field.page_number > self.pages_read
        ]
        if invalid_pages:
            raise ValueError(
                "field page_number cannot exceed pages_read: "
                f"{invalid_pages} > {self.pages_read}"
            )
        return self


class ValidationIssue(DocTrustModel):
    """A deterministic validation finding tied to fields and evidence."""

    rule_id: NonEmptyStr
    field_names: list[NonEmptyStr]
    severity: SeverityValue
    message: NonEmptyStr
    evidence: list[NonEmptyStr]


class FieldDecision(DocTrustModel):
    """The resolved decision for one extracted field."""

    field_name: NonEmptyStr
    value: ScalarValue | None
    status: FieldDecisionStatusValue
    reason: NonEmptyStr
    page_references: Annotated[list[PositivePageNumber], Field(min_length=1)]

    @field_validator("page_references")
    @classmethod
    def _check_unique_page_references(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("page_references must not contain duplicates")
        return value


class DocumentDecision(DocTrustModel):
    """The final document-level decision and its supporting review details."""

    document_id: NonEmptyStr
    status: DocumentStatusValue
    field_decisions: list[FieldDecision]
    validation_issues: list[ValidationIssue]
    review_reasons: list[NonEmptyStr]

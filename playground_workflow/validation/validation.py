"""Deterministic academic marksheet validation for DocTrust.

This module is deliberately independent of Patram, network calls, PDF text
extraction, and the language model. It accepts an explicit extraction
observation (values plus optional evidence metadata) and returns a deterministic
verdict with exactly one of:

* ``ACCEPT`` — every required validation and evidence check passed.
* ``SEND_FOR_REVIEW`` — a readable marksheet has an unresolved mismatch,
  missing field, incomplete record, or evidence problem.
* ``ABSTAIN`` — the document is not an academic marksheet or is unusable
  (for example unreadable/blurred) so no automated verification is possible.

All marks, totals, percentages, and credits are parsed and compared with
``decimal.Decimal``. Unknown or missing values are never replaced with defaults.
"""

from __future__ import annotations

import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field


Decision = Literal["ACCEPT", "SEND_FOR_REVIEW", "ABSTAIN"]
Outcome = Literal["pass", "fail", "needs_review"]
Category = Literal[
    "classification",
    "abstention",
    "completeness",
    "identity",
    "subject_marks",
    "totals",
    "percentage",
    "credits",
    "evidence",
    "policy",
]


class ValidationPolicy(BaseModel):
    """Versioned policy inputs for marksheet validation.

    No grading scale, pass mark, conversion table, or university convention is
    assumed. The only tolerance is the explicitly configured percentage
    tolerance below, representing normal display rounding in percentage points.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = "doctrust-marksheet-policy-v1"
    expected_classification: str = "academic_marksheet"
    abstain_classification_labels: tuple[str, ...] = (
        "unrelated_document",
        "unrelated",
        "non_marksheet",
        "not_a_marksheet",
        "other",
    )
    required_identity_fields: tuple[str, ...] = (
        "student_name",
        "student_id",
        "institution_name",
    )
    core_identity_fields: tuple[str, ...] = ("student_name", "student_id")
    required_total_fields: tuple[str, ...] = (
        "total_obtained",
        "total_max",
        "percentage",
    )
    required_page_fields: tuple[str, ...] = ("page_number", "stated_total_pages")
    subject_table_key: str = "subjects"
    required_subject_fields: tuple[str, ...] = (
        "subject_name",
        "max_marks",
        "obtained_marks",
    )
    percentage_scale: Decimal = Decimal("100")
    percentage_precision: int = Field(default=2, ge=0, le=8)
    percentage_tolerance: Decimal = Field(default=Decimal("0.01"), ge=0)
    min_confidence: Decimal = Field(default=Decimal("0.85"), ge=0, le=1)
    require_evidence: bool = True
    require_page_count: bool = True
    require_stated_total_pages: bool = True
    abstain_if_no_core_identity: bool = True
    check_optional_credits: bool = True


DEFAULT_POLICY = ValidationPolicy()


class EvidenceReference(BaseModel):
    """A reference to page evidence attached to a finding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field_name: str
    page_number: int | None = None
    quote: str | None = None
    bounding_box: tuple[float, float, float, float] | None = None


class ValidationFinding(BaseModel):
    """One deterministic rule result with its inputs and evidence references."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    policy_version: str
    category: Category
    outcome: Outcome
    reason_code: str
    field_names: tuple[str, ...] = ()
    input_values: dict[str, Any] = Field(default_factory=dict)
    evidence: tuple[EvidenceReference, ...] = ()
    message: str


class ValidationResult(BaseModel):
    """Deterministic document-level verdict and full finding trail."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str
    policy_version: str
    decision: Decision
    decision_reasons: tuple[str, ...]
    findings: tuple[ValidationFinding, ...]
    field_statuses: dict[str, str]
    computed: dict[str, str | None]


_NUMERIC_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_GROUPED_NUMERIC_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")

_PRESENT_STATUSES = {"present", "clear", "verified", "ok", "readable"}
_UNCERTAIN_STATUSES = {
    "uncertain",
    "low_confidence",
    "needs_verification",
    "needs_review",
    "ambiguous",
    "unclear",
}
_MISSING_STATUSES = {"missing", "not_present", "absent", "none", "null"}
_UNREADABLE_STATUSES = {"unreadable", "illegible", "blurred", "unusable"}
_CONFLICTING_STATUSES = {"conflicting", "contradictory", "conflict"}
_CLEAR_READABILITY = {"clear", "readable", "good", "ok", "normal"}
_LOW_LEGIBILITY = {"low", "poor", "degraded", "unclear", "uncertain", "partial"}
_UNREADABLE_LEGIBILITY = {"unreadable", "illegible", "blurred", "unusable", "none"}


def _normalise_label(value: Any) -> str:
    return " ".join(str(value).strip().casefold().split())


def _normalise_name(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value))
    return " ".join(text.strip().casefold().split())


def _normalise_identifier(value: Any) -> str:
    # Preserve leading zeros and separators; only Unicode-normalise, trim,
    # collapse internal whitespace, and case-fold for comparison.
    text = unicodedata.normalize("NFKC", str(value))
    return " ".join(text.strip().casefold().split())


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("%"):
            text = text[:-1].strip()
        if _GROUPED_NUMERIC_RE.fullmatch(text):
            text = text.replace(",", "")
        if not _NUMERIC_RE.fullmatch(text):
            return None
        try:
            number = Decimal(text)
        except InvalidOperation:
            return None
        return number if number.is_finite() else None
    return None


def _parse_positive_int(value: Any) -> int | None:
    number = _parse_decimal(value)
    if number is None or number != number.to_integral_value():
        return None
    integer = int(number)
    return integer if integer >= 1 else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _observation_extraction(observation: Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(observation.get("extraction"), Mapping):
        return dict(observation["extraction"])
    if isinstance(observation.get("extract_marksheet"), Mapping):
        return dict(observation["extract_marksheet"])
    if isinstance(observation.get("facts"), Mapping):
        return _extraction_from_workflow_facts(observation["facts"])
    # Flat observation: treat all non-metadata keys as extraction fields.
    metadata = {
        "document_id",
        "classification",
        "classification_label",
        "classify_document",
        "pages",
        "page_count",
        "evidence",
        "extract_marksheet",
    }
    return {k: v for k, v in observation.items() if k not in metadata}


def _extraction_from_workflow_facts(facts: Mapping[str, Any]) -> dict[str, Any]:
    extract = facts.get("extract_marksheet")
    if isinstance(extract, Mapping):
        return dict(extract)
    return {}


def _classification_label(observation: Mapping[str, Any]) -> Any:
    classification = observation.get("classification")
    if isinstance(classification, Mapping):
        return classification.get("label")
    if isinstance(classification, str):
        return classification
    classify_facts = observation.get("classify_document")
    if isinstance(classify_facts, Mapping):
        return classify_facts.get("label")
    if isinstance(observation.get("facts"), Mapping):
        block = observation["facts"].get("classify_document")
        if isinstance(block, Mapping):
            return block.get("label")
    return observation.get("classification_label")


def _evidence_maps(observation: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = observation.get("evidence")
    if not isinstance(raw, Mapping):
        return {}, {}
    document = raw.get("document") if isinstance(raw.get("document"), Mapping) else {}
    fields = raw.get("fields")
    if not isinstance(fields, Mapping):
        fields = {k: v for k, v in raw.items() if k != "document"}
    return dict(fields), dict(document)


def _page_count(observation: Mapping[str, Any], document_evidence: Mapping[str, Any]) -> Any:
    pages = observation.get("pages")
    if isinstance(pages, Mapping) and "page_count" in pages:
        return pages.get("page_count")
    if "page_count" in observation:
        return observation.get("page_count")
    if "page_count" in document_evidence:
        return document_evidence.get("page_count")
    if "pages_read" in document_evidence:
        return document_evidence.get("pages_read")
    # Playground workflow facts may carry no page count; the caller can pass it.
    facts = observation.get("facts")
    if isinstance(facts, Mapping):
        return facts.get("__page_count__")
    return None


def observation_from_workflow_facts(
    facts: Mapping[str, Any],
    *,
    page_count: int | None = None,
    evidence: Mapping[str, Any] | None = None,
    document_id: str = "workflow-run",
) -> dict[str, Any]:
    """Build a validation observation from Playground workflow ``facts``.

    Playground extraction facts contain typed values but not field-level
    evidence or confidence metadata. Callers should supply an evidence sidecar
    produced by the evidence verification layer; without it, missing evidence
    is reported and the document cannot be accepted automatically.
    """

    observation: dict[str, Any] = {
        "document_id": document_id,
        "classification": facts.get("classify_document", {}),
        "extraction": dict(facts.get("extract_marksheet") or {}),
        "evidence": dict(evidence or {}),
    }
    if page_count is not None:
        observation["pages"] = {"page_count": page_count}
    return observation


class _Validator:
    def __init__(
        self,
        observation: Mapping[str, Any],
        policy: ValidationPolicy | None = None,
    ) -> None:
        self.observation = dict(observation)
        self.policy = policy or DEFAULT_POLICY
        self.extraction = _observation_extraction(self.observation)
        self.evidence_fields, self.document_evidence = _evidence_maps(self.observation)
        self.findings: list[ValidationFinding] = []
        self.computed: dict[str, str | None] = {}
        self.field_statuses: dict[str, str] = {}

    def _refs(self, keys: Sequence[str]) -> tuple[EvidenceReference, ...]:
        refs: list[EvidenceReference] = []
        for key in keys:
            record = self.evidence_fields.get(key)
            if not isinstance(record, Mapping):
                continue
            page = record.get("page_number", record.get("page"))
            page_int = page if isinstance(page, int) and not isinstance(page, bool) and page >= 1 else None
            quote_raw = record.get("evidence_text", record.get("quote", record.get("text")))
            quote = str(quote_raw) if isinstance(quote_raw, str) and quote_raw.strip() else None
            bbox_raw = record.get("bounding_box", record.get("bbox"))
            bbox: tuple[float, float, float, float] | None = None
            if isinstance(bbox_raw, (list, tuple)) and len(bbox_raw) == 4:
                try:
                    coords = tuple(float(v) for v in bbox_raw)
                except (TypeError, ValueError):
                    coords = ()
                if len(coords) == 4:
                    bbox = (coords[0], coords[1], coords[2], coords[3])
            refs.append(
                EvidenceReference(
                    field_name=key,
                    page_number=page_int,
                    quote=quote,
                    bounding_box=bbox,
                )
            )
        return tuple(refs)

    def add(
        self,
        rule_id: str,
        category: Category,
        outcome: Outcome,
        reason_code: str,
        message: str,
        *,
        fields: Sequence[str] = (),
        inputs: Mapping[str, Any] | None = None,
        evidence_keys: Sequence[str] | None = None,
    ) -> None:
        self.findings.append(
            ValidationFinding(
                rule_id=rule_id,
                policy_version=self.policy.version,
                category=category,
                outcome=outcome,
                reason_code=reason_code,
                field_names=tuple(fields),
                input_values=_json_safe(dict(inputs or {})),
                evidence=self._refs(evidence_keys if evidence_keys is not None else fields),
                message=message,
            )
        )

    def finish(self) -> ValidationResult:
        non_pass = [f for f in self.findings if f.outcome != "pass"]
        if any(f.category == "abstention" and f.outcome != "pass" for f in non_pass):
            decision: Decision = "ABSTAIN"
        elif non_pass:
            decision = "SEND_FOR_REVIEW"
        else:
            decision = "ACCEPT"
        if non_pass:
            reasons = tuple(f"{f.rule_id}: {f.message}" for f in non_pass)
        else:
            reasons = ("All deterministic validation and evidence checks passed.",)
        return ValidationResult(
            document_id=str(self.observation.get("document_id", "unknown")),
            policy_version=self.policy.version,
            decision=decision,
            decision_reasons=reasons,
            findings=tuple(self.findings),
            field_statuses=dict(self.field_statuses),
            computed=dict(self.computed),
        )

    # ------------------------------------------------------------------
    # Rule groups
    # ------------------------------------------------------------------
    def check_classification(self) -> bool:
        label = _classification_label(self.observation)
        expected = _normalise_label(self.policy.expected_classification)
        abstain = {_normalise_label(v) for v in self.policy.abstain_classification_labels}
        if _is_blank(label):
            self.add(
                "classification.present",
                "classification",
                "needs_review",
                "classification.missing",
                "Document classification is missing, so the document type is unknown.",
                fields=("classification",),
                inputs={"classification": label},
            )
            return False
        normalised = _normalise_label(label)
        if normalised == expected:
            self.add(
                "classification.document_type",
                "classification",
                "pass",
                "classification.expected",
                f"Document was classified as {label!r}, the expected type.",
                fields=("classification",),
                inputs={"classification": label, "expected": self.policy.expected_classification},
                evidence_keys=(),
            )
            return True
        if normalised in abstain:
            self.add(
                "classification.document_type",
                "abstention",
                "fail",
                "classification.unrelated_document",
                f"Document was classified as {label!r}, not an academic marksheet; declining to verify.",
                fields=("classification",),
                inputs={"classification": label, "expected": self.policy.expected_classification},
                evidence_keys=(),
            )
            return False
        self.add(
            "classification.document_type",
            "classification",
            "needs_review",
            "classification.unexpected",
            f"Document was classified as {label!r}, which is not the expected marksheet type.",
            fields=("classification",),
            inputs={"classification": label, "expected": self.policy.expected_classification},
            evidence_keys=(),
        )
        return True

    def check_document_legibility(self) -> bool:
        legibility = self.document_evidence.get("legibility")
        if _is_blank(legibility):
            return True
        normalised = _normalise_label(legibility)
        if normalised in _UNREADABLE_LEGIBILITY:
            self.add(
                "evidence.document_legibility",
                "abstention",
                "fail",
                "abstention.document_unreadable",
                f"Document-level evidence reports legibility {legibility!r}; the document is unusable for verification.",
                fields=("document",),
                inputs={"legibility": legibility},
                evidence_keys=(),
            )
            return False
        if normalised in _LOW_LEGIBILITY:
            self.add(
                "evidence.document_legibility",
                "evidence",
                "needs_review",
                "evidence.document_low_legibility",
                f"Document-level evidence reports reduced legibility ({legibility!r}); a person must check the pages.",
                fields=("document",),
                inputs={"legibility": legibility},
                evidence_keys=(),
            )
        elif normalised in _CLEAR_READABILITY:
            self.add(
                "evidence.document_legibility",
                "evidence",
                "pass",
                "evidence.document_legible",
                f"Document-level evidence reports legibility {legibility!r}.",
                fields=("document",),
                inputs={"legibility": legibility},
                evidence_keys=(),
            )
        else:
            self.add(
                "evidence.document_legibility",
                "evidence",
                "needs_review",
                "evidence.document_legibility_unknown",
                f"Document-level legibility {legibility!r} is not a recognised status.",
                fields=("document",),
                inputs={"legibility": legibility},
                evidence_keys=(),
            )
        return True

    def check_identity(self) -> None:
        for field_name in self.policy.required_identity_fields:
            value = self.extraction.get(field_name)
            if _is_blank(value):
                self.add(
                    f"identity.required.{field_name}",
                    "identity",
                    "needs_review",
                    "identity.required_missing",
                    f"Required identity field {field_name!r} is missing or unreadable.",
                    fields=(field_name,),
                    inputs={field_name: value},
                )
            else:
                self.add(
                    f"identity.required.{field_name}",
                    "identity",
                    "pass",
                    "identity.present",
                    f"Required identity field {field_name!r} is present.",
                    fields=(field_name,),
                    inputs={field_name: value},
                )

        core_present = [
            field_name
            for field_name in self.policy.core_identity_fields
            if not _is_blank(self.extraction.get(field_name))
        ]
        if self.policy.abstain_if_no_core_identity and not core_present:
            self.add(
                "abstention.core_identity_unreadable",
                "abstention",
                "fail",
                "abstention.no_core_identity",
                "No core student identity field (student name or student ID) could be read; withholding a marksheet verdict.",
                fields=tuple(self.policy.core_identity_fields),
                inputs={
                    field_name: self.extraction.get(field_name)
                    for field_name in self.policy.core_identity_fields
                },
            )

        self._check_secondary_match(
            primary_field="student_name",
            secondary_field="secondary_student_name",
            normaliser=_normalise_name,
            rule_prefix="identity.secondary_name",
            label="student name",
        )
        self._check_secondary_match(
            primary_field="student_id",
            secondary_field="secondary_student_id",
            normaliser=_normalise_identifier,
            rule_prefix="identity.secondary_id",
            label="student ID",
        )

    def _check_secondary_match(
        self,
        *,
        primary_field: str,
        secondary_field: str,
        normaliser: Any,
        rule_prefix: str,
        label: str,
    ) -> None:
        primary = self.extraction.get(primary_field)
        secondary = self.extraction.get(secondary_field)
        if _is_blank(secondary):
            self.add(
                rule_prefix,
                "identity",
                "pass",
                "identity.secondary_not_present",
                f"No secondary {label} was extracted, so there is no conflicting identity value.",
                fields=(secondary_field,),
                inputs={secondary_field: secondary},
            )
            return
        if _is_blank(primary):
            self.add(
                rule_prefix,
                "identity",
                "needs_review",
                "identity.secondary_without_primary",
                f"A secondary {label} was read but the primary {label} is missing, so identity cannot be matched.",
                fields=(primary_field, secondary_field),
                inputs={primary_field: primary, secondary_field: secondary},
            )
            return
        if normaliser(primary) == normaliser(secondary):
            self.add(
                rule_prefix,
                "identity",
                "pass",
                "identity.secondary_matches",
                f"Primary and secondary {label} values agree after documented normalisation.",
                fields=(primary_field, secondary_field),
                inputs={primary_field: primary, secondary_field: secondary},
            )
        else:
            self.add(
                rule_prefix,
                "identity",
                "fail",
                "identity.secondary_conflict",
                f"Conflicting {label} values were extracted: {primary!r} and {secondary!r}.",
                fields=(primary_field, secondary_field),
                inputs={primary_field: primary, secondary_field: secondary},
            )

    def check_subjects_and_totals(self) -> None:
        totals: dict[str, Decimal | None] = {}
        for field_name in self.policy.required_total_fields:
            raw = self.extraction.get(field_name)
            parsed = _parse_decimal(raw)
            totals[field_name] = parsed
            if _is_blank(raw):
                self.add(
                    f"totals.required.{field_name}",
                    "totals",
                    "needs_review",
                    "totals.required_missing",
                    f"Required total field {field_name!r} is missing or unreadable.",
                    fields=(field_name,),
                    inputs={field_name: raw},
                )
            elif parsed is None:
                self.add(
                    f"totals.required.{field_name}",
                    "totals",
                    "fail",
                    "totals.not_numeric",
                    f"Required total field {field_name!r} is not a valid number: {raw!r}.",
                    fields=(field_name,),
                    inputs={field_name: raw},
                )
            else:
                self.add(
                    f"totals.required.{field_name}",
                    "totals",
                    "pass",
                    "totals.present",
                    f"Required total field {field_name!r} is present and numeric.",
                    fields=(field_name,),
                    inputs={field_name: raw},
                )

        for field_name in ("total_obtained", "total_max"):
            parsed = totals.get(field_name)
            if parsed is not None:
                if parsed < 0:
                    self.add(
                        f"totals.non_negative.{field_name}",
                        "totals",
                        "fail",
                        "totals.negative_value",
                        f"{field_name!r} is negative ({parsed}).",
                        fields=(field_name,),
                        inputs={field_name: parsed},
                    )
                else:
                    self.add(
                        f"totals.non_negative.{field_name}",
                        "totals",
                        "pass",
                        "totals.non_negative",
                        f"{field_name!r} is non-negative ({parsed}).",
                        fields=(field_name,),
                        inputs={field_name: parsed},
                    )

        total_obtained = totals.get("total_obtained")
        total_max = totals.get("total_max")
        percentage = totals.get("percentage")

        if total_obtained is not None and total_max is not None:
            if total_max < 0 or total_obtained > total_max:
                self.add(
                    "totals.obtained_within_max",
                    "totals",
                    "fail",
                    "totals.obtained_exceeds_max",
                    f"Declared total obtained ({total_obtained}) exceeds total maximum ({total_max}) or the maximum is negative.",
                    fields=("total_obtained", "total_max"),
                    inputs={"total_obtained": total_obtained, "total_max": total_max},
                )
            else:
                self.add(
                    "totals.obtained_within_max",
                    "totals",
                    "pass",
                    "totals.within_max",
                    f"Declared total obtained ({total_obtained}) is within total maximum ({total_max}).",
                    fields=("total_obtained", "total_max"),
                    inputs={"total_obtained": total_obtained, "total_max": total_max},
                )

        subjects = self.extraction.get(self.policy.subject_table_key)
        rows: list[Mapping[str, Any]] = []
        row_evidence_keys: list[str] = []
        if not isinstance(subjects, list) or len(subjects) == 0:
            self.add(
                "marks.subjects_present",
                "subject_marks",
                "fail",
                "marks.subjects_missing",
                "No subject marks rows were extracted; the record is incomplete.",
                fields=(self.policy.subject_table_key,),
                inputs={self.policy.subject_table_key: subjects},
            )
        else:
            all_rows_valid = True
            sum_obtained = Decimal("0")
            sum_max = Decimal("0")
            for index, row in enumerate(subjects):
                row_key = f"{self.policy.subject_table_key}[{index}]"
                row_evidence_keys.append(row_key)
                if not isinstance(row, Mapping):
                    all_rows_valid = False
                    self.add(
                        f"marks.row.{index}",
                        "subject_marks",
                        "fail",
                        "marks.row_invalid",
                        f"Subject row {index} is not an object.",
                        fields=(row_key,),
                        inputs={row_key: row},
                    )
                    continue
                rows.append(row)
                name = row.get("subject_name")
                if _is_blank(name):
                    all_rows_valid = False
                    self.add(
                        f"marks.subject_name.{index}",
                        "subject_marks",
                        "needs_review",
                        "marks.subject_name_missing",
                        f"Subject row {index} has no subject name.",
                        fields=(row_key,),
                        inputs={f"{row_key}.subject_name": name},
                    )
                else:
                    self.add(
                        f"marks.subject_name.{index}",
                        "subject_marks",
                        "pass",
                        "marks.subject_name_present",
                        f"Subject row {index} has a subject name ({name!r}).",
                        fields=(row_key,),
                        inputs={f"{row_key}.subject_name": name},
                    )

                max_marks = _parse_decimal(row.get("max_marks"))
                obtained_marks = _parse_decimal(row.get("obtained_marks"))
                for column, parsed_value, raw_value in (
                    ("max_marks", max_marks, row.get("max_marks")),
                    ("obtained_marks", obtained_marks, row.get("obtained_marks")),
                ):
                    if _is_blank(raw_value):
                        all_rows_valid = False
                        self.add(
                            f"marks.{column}.{index}",
                            "subject_marks",
                            "needs_review",
                            "marks.value_missing",
                            f"Subject row {index} is missing {column}.",
                            fields=(row_key,),
                            inputs={f"{row_key}.{column}": raw_value},
                        )
                    elif parsed_value is None:
                        all_rows_valid = False
                        self.add(
                            f"marks.{column}.{index}",
                            "subject_marks",
                            "fail",
                            "marks.not_numeric",
                            f"Subject row {index} has non-numeric {column}: {raw_value!r}.",
                            fields=(row_key,),
                            inputs={f"{row_key}.{column}": raw_value},
                        )
                    elif parsed_value < 0:
                        all_rows_valid = False
                        self.add(
                            f"marks.{column}.{index}",
                            "subject_marks",
                            "fail",
                            "marks.negative_value",
                            f"Subject row {index} has negative {column} ({parsed_value}).",
                            fields=(row_key,),
                            inputs={f"{row_key}.{column}": parsed_value},
                        )
                    else:
                        self.add(
                            f"marks.{column}.{index}",
                            "subject_marks",
                            "pass",
                            "marks.non_negative",
                            f"Subject row {index} has non-negative {column} ({parsed_value}).",
                            fields=(row_key,),
                            inputs={f"{row_key}.{column}": parsed_value},
                        )

                if (
                    max_marks is not None
                    and obtained_marks is not None
                    and max_marks >= 0
                    and obtained_marks >= 0
                ):
                    if obtained_marks > max_marks:
                        all_rows_valid = False
                        self.add(
                            f"marks.obtained_within_max.{index}",
                            "subject_marks",
                            "fail",
                            "marks.obtained_exceeds_max",
                            f"Subject row {index} obtained marks ({obtained_marks}) exceed maximum marks ({max_marks}).",
                            fields=(row_key,),
                            inputs={
                                f"{row_key}.max_marks": max_marks,
                                f"{row_key}.obtained_marks": obtained_marks,
                            },
                        )
                    else:
                        sum_obtained += obtained_marks
                        sum_max += max_marks
                        self.add(
                            f"marks.obtained_within_max.{index}",
                            "subject_marks",
                            "pass",
                            "marks.obtained_within_max",
                            f"Subject row {index} obtained marks ({obtained_marks}) do not exceed maximum marks ({max_marks}).",
                            fields=(row_key,),
                            inputs={
                                f"{row_key}.max_marks": max_marks,
                                f"{row_key}.obtained_marks": obtained_marks,
                            },
                        )
                else:
                    all_rows_valid = False

            if all_rows_valid and rows:
                self.computed["subject_obtained_sum"] = str(sum_obtained)
                self.computed["subject_max_sum"] = str(sum_max)
                if total_obtained is not None:
                    self._compare_totals(
                        rule_id="totals.subject_obtained_matches_declared",
                        category="totals",
                        subject_sum=sum_obtained,
                        declared=total_obtained,
                        declared_field="total_obtained",
                        evidence_keys=["total_obtained", *row_evidence_keys],
                    )
                if total_max is not None:
                    self._compare_totals(
                        rule_id="totals.subject_max_matches_declared",
                        category="totals",
                        subject_sum=sum_max,
                        declared=total_max,
                        declared_field="total_max",
                        evidence_keys=["total_max", *row_evidence_keys],
                    )
            else:
                self.add(
                    "totals.subject_sums",
                    "totals",
                    "needs_review",
                    "totals.incomplete_rows",
                    "Subject totals could not be computed because one or more subject rows are missing or invalid.",
                    fields=(self.policy.subject_table_key,),
                    inputs={self.policy.subject_table_key: subjects},
                )

        if percentage is not None:
            if percentage < 0 or percentage > 100:
                self.add(
                    "percentage.range",
                    "percentage",
                    "fail",
                    "percentage.out_of_range",
                    f"Declared percentage ({percentage}) is outside 0–100.",
                    fields=("percentage",),
                    inputs={"percentage": percentage},
                )
            else:
                self.add(
                    "percentage.range",
                    "percentage",
                    "pass",
                    "percentage.in_range",
                    f"Declared percentage ({percentage}) is between 0 and 100.",
                    fields=("percentage",),
                    inputs={"percentage": percentage},
                )

        if (
            total_obtained is not None
            and total_max is not None
            and total_max > 0
            and percentage is not None
        ):
            exact = (total_obtained / total_max) * self.policy.percentage_scale
            quantum = Decimal(1).scaleb(-self.policy.percentage_precision)
            rounded = exact.quantize(quantum, rounding=ROUND_HALF_UP)
            self.computed["expected_percentage_exact"] = str(exact)
            self.computed["expected_percentage_rounded"] = str(rounded)
            difference = abs(percentage - rounded)
            if difference <= self.policy.percentage_tolerance:
                self.add(
                    "percentage.matches_marks",
                    "percentage",
                    "pass",
                    "percentage.matches_marks",
                    f"Declared percentage ({percentage}) matches the percentage computed from declared totals ({rounded}).",
                    fields=("total_obtained", "total_max", "percentage"),
                    inputs={
                        "total_obtained": total_obtained,
                        "total_max": total_max,
                        "percentage": percentage,
                        "expected_exact": exact,
                        "expected_rounded": rounded,
                        "tolerance": self.policy.percentage_tolerance,
                    },
                )
            else:
                self.add(
                    "percentage.matches_marks",
                    "percentage",
                    "fail",
                    "percentage.mismatch",
                    f"Declared percentage ({percentage}) does not match the percentage computed from declared totals ({rounded}, tolerance {self.policy.percentage_tolerance}).",
                    fields=("total_obtained", "total_max", "percentage"),
                    inputs={
                        "total_obtained": total_obtained,
                        "total_max": total_max,
                        "percentage": percentage,
                        "expected_exact": exact,
                        "expected_rounded": rounded,
                        "tolerance": self.policy.percentage_tolerance,
                    },
                )
        elif total_max is not None and total_max <= 0 and percentage is not None:
            self.add(
                "percentage.matches_marks",
                "percentage",
                "needs_review",
                "percentage.undefined_denominator",
                "Percentage cannot be checked because total maximum marks is not positive.",
                fields=("total_max", "percentage"),
                inputs={"total_max": total_max, "percentage": percentage},
            )

        self.check_optional_credits(rows, row_evidence_keys, subjects)

    def _compare_totals(
        self,
        *,
        rule_id: str,
        category: Category,
        subject_sum: Decimal,
        declared: Decimal,
        declared_field: str,
        evidence_keys: Sequence[str],
    ) -> None:
        if subject_sum == declared:
            self.add(
                rule_id,
                category,
                "pass",
                "totals.match",
                f"Subject sum ({subject_sum}) matches declared {declared_field} ({declared}).",
                fields=(self.policy.subject_table_key, declared_field),
                inputs={"subject_sum": subject_sum, declared_field: declared},
                evidence_keys=evidence_keys,
            )
        else:
            self.add(
                rule_id,
                category,
                "fail",
                "totals.mismatch",
                f"Subject sum ({subject_sum}) does not match declared {declared_field} ({declared}).",
                fields=(self.policy.subject_table_key, declared_field),
                inputs={"subject_sum": subject_sum, declared_field: declared},
                evidence_keys=evidence_keys,
            )

    def check_optional_credits(
        self,
        rows: Sequence[Mapping[str, Any]],
        row_evidence_keys: Sequence[str],
        subjects: Any,
    ) -> None:
        if not self.policy.check_optional_credits:
            return
        credits_present = any(
            isinstance(row, Mapping)
            and "credits" in row
            and not _is_blank(row.get("credits"))
            for row in rows
        )
        declared_raw = self.extraction.get("declared_total_credits")
        if not credits_present and _is_blank(declared_raw):
            return
        if not rows:
            return
        total_credits = Decimal("0")
        valid = True
        for index, row in enumerate(rows):
            raw = row.get("credits")
            parsed = _parse_decimal(raw)
            if _is_blank(raw):
                valid = False
                self.add(
                    f"credits.value.{index}",
                    "credits",
                    "needs_review",
                    "credits.missing",
                    f"Subject row {index} has no credits value.",
                    fields=(f"{self.policy.subject_table_key}[{index}]",),
                    inputs={f"subjects[{index}].credits": raw},
                )
            elif parsed is None:
                valid = False
                self.add(
                    f"credits.value.{index}",
                    "credits",
                    "fail",
                    "credits.not_numeric",
                    f"Subject row {index} has non-numeric credits: {raw!r}.",
                    fields=(f"{self.policy.subject_table_key}[{index}]",),
                    inputs={f"subjects[{index}].credits": raw},
                )
            elif parsed < 0:
                valid = False
                self.add(
                    f"credits.value.{index}",
                    "credits",
                    "fail",
                    "credits.negative_value",
                    f"Subject row {index} has negative credits ({parsed}).",
                    fields=(f"{self.policy.subject_table_key}[{index}]",),
                    inputs={f"subjects[{index}].credits": parsed},
                )
            else:
                total_credits += parsed
                self.add(
                    f"credits.value.{index}",
                    "credits",
                    "pass",
                    "credits.non_negative",
                    f"Subject row {index} has non-negative credits ({parsed}).",
                    fields=(f"{self.policy.subject_table_key}[{index}]",),
                    inputs={f"subjects[{index}].credits": parsed},
                )
        if not _is_blank(declared_raw):
            declared = _parse_decimal(declared_raw)
            if declared is None:
                self.add(
                    "credits.declared_total",
                    "credits",
                    "fail",
                    "credits.declared_not_numeric",
                    f"Declared total credits is not a valid number: {declared_raw!r}.",
                    fields=("declared_total_credits",),
                    inputs={"declared_total_credits": declared_raw},
                )
            elif valid:
                if total_credits == declared:
                    self.add(
                        "credits.declared_total",
                        "credits",
                        "pass",
                        "credits.total_match",
                        f"Subject credits sum ({total_credits}) matches declared total credits ({declared}).",
                        fields=(self.policy.subject_table_key, "declared_total_credits"),
                        inputs={"subject_credit_sum": total_credits, "declared_total_credits": declared},
                        evidence_keys=["declared_total_credits", *row_evidence_keys],
                    )
                else:
                    self.add(
                        "credits.declared_total",
                        "credits",
                        "fail",
                        "credits.total_mismatch",
                        f"Subject credits sum ({total_credits}) does not match declared total credits ({declared}).",
                        fields=(self.policy.subject_table_key, "declared_total_credits"),
                        inputs={"subject_credit_sum": total_credits, "declared_total_credits": declared},
                        evidence_keys=["declared_total_credits", *row_evidence_keys],
                    )

    def check_pages(self) -> None:
        raw_page_count = _page_count(self.observation, self.document_evidence)
        page_count: int | None = None
        if raw_page_count is None or _is_blank(raw_page_count):
            if self.policy.require_page_count:
                self.add(
                    "completeness.page_count",
                    "completeness",
                    "needs_review",
                    "completeness.page_count_missing",
                    "Read page coverage is missing, so page completeness cannot be verified.",
                    fields=("page_count",),
                    inputs={"page_count": raw_page_count},
                    evidence_keys=(),
                )
        else:
            page_count = _parse_positive_int(raw_page_count)
            if page_count is None:
                self.add(
                    "completeness.page_count",
                    "completeness",
                    "fail",
                    "completeness.page_count_invalid",
                    f"Read page count is invalid: {raw_page_count!r}.",
                    fields=("page_count",),
                    inputs={"page_count": raw_page_count},
                    evidence_keys=(),
                )
            else:
                self.computed["page_count"] = str(page_count)
                self.add(
                    "completeness.page_count",
                    "completeness",
                    "pass",
                    "completeness.page_count_present",
                    f"Read page count is {page_count}.",
                    fields=("page_count",),
                    inputs={"page_count": page_count},
                    evidence_keys=(),
                )

        page_number_raw = self.extraction.get("page_number")
        page_number = _parse_positive_int(page_number_raw)
        if _is_blank(page_number_raw):
            if "page_number" in self.policy.required_page_fields:
                self.add(
                    "completeness.page_number",
                    "completeness",
                    "needs_review",
                    "completeness.page_number_missing",
                    "Printed page number is missing, so page coverage cannot be verified.",
                    fields=("page_number",),
                    inputs={"page_number": page_number_raw},
                )
        elif page_number is None:
            self.add(
                "completeness.page_number",
                "completeness",
                "fail",
                "completeness.page_number_invalid",
                f"Printed page number is not a positive integer: {page_number_raw!r}.",
                fields=("page_number",),
                inputs={"page_number": page_number_raw},
            )
        elif page_count is not None and page_number > page_count:
            self.add(
                "completeness.page_number",
                "completeness",
                "fail",
                "completeness.page_number_exceeds_page_count",
                f"Printed page number ({page_number}) exceeds the number of pages read ({page_count}).",
                fields=("page_number", "page_count"),
                inputs={"page_number": page_number, "page_count": page_count},
            )
        else:
            self.add(
                "completeness.page_number",
                "completeness",
                "pass",
                "completeness.page_number_valid",
                f"Printed page number is {page_number}.",
                fields=("page_number",),
                inputs={"page_number": page_number},
            )

        stated_raw = self.extraction.get("stated_total_pages")
        stated = _parse_positive_int(stated_raw)
        if _is_blank(stated_raw):
            if self.policy.require_stated_total_pages:
                self.add(
                    "completeness.stated_total_pages",
                    "completeness",
                    "needs_review",
                    "completeness.stated_total_pages_missing",
                    "The document does not state a total page count, so completeness cannot be verified.",
                    fields=("stated_total_pages",),
                    inputs={"stated_total_pages": stated_raw},
                )
        elif stated is None:
            self.add(
                "completeness.stated_total_pages",
                "completeness",
                "fail",
                "completeness.stated_total_pages_invalid",
                f"Stated total pages is not a positive integer: {stated_raw!r}.",
                fields=("stated_total_pages",),
                inputs={"stated_total_pages": stated_raw},
            )
        elif page_count is not None:
            if page_count < stated:
                self.add(
                    "completeness.page_count_matches",
                    "completeness",
                    "fail",
                    "completeness.missing_page",
                    f"Only {page_count} page(s) were provided but the document states {stated} page(s); a page is missing.",
                    fields=("page_count", "stated_total_pages"),
                    inputs={"page_count": page_count, "stated_total_pages": stated},
                    evidence_keys=("stated_total_pages",),
                )
            elif page_count > stated:
                self.add(
                    "completeness.page_count_matches",
                    "completeness",
                    "needs_review",
                    "completeness.extra_page",
                    f"{page_count} page(s) were provided but the document states {stated} page(s); an extra or repeated page may exist.",
                    fields=("page_count", "stated_total_pages"),
                    inputs={"page_count": page_count, "stated_total_pages": stated},
                    evidence_keys=("stated_total_pages",),
                )
            else:
                self.add(
                    "completeness.page_count_matches",
                    "completeness",
                    "pass",
                    "completeness.page_count_matches",
                    f"Pages read ({page_count}) match the document's stated total ({stated}).",
                    fields=("page_count", "stated_total_pages"),
                    inputs={"page_count": page_count, "stated_total_pages": stated},
                    evidence_keys=("stated_total_pages",),
                )
        else:
            self.add(
                "completeness.stated_total_pages",
                "completeness",
                "pass",
                "completeness.stated_total_pages_present",
                f"Document states {stated} total page(s).",
                fields=("stated_total_pages",),
                inputs={"stated_total_pages": stated},
            )

    def check_evidence(self) -> None:
        subjects = self.extraction.get(self.policy.subject_table_key)
        row_keys: list[str] = []
        if isinstance(subjects, list):
            row_keys = [f"{self.policy.subject_table_key}[{i}]" for i in range(len(subjects))]
        critical_keys: list[str] = list(self.policy.required_identity_fields)
        critical_keys.extend(self.policy.required_total_fields)
        critical_keys.extend(self.policy.required_page_fields)
        for secondary in ("secondary_student_name", "secondary_student_id"):
            if not _is_blank(self.extraction.get(secondary)):
                critical_keys.append(secondary)
        critical_keys.extend(row_keys)
        if not _is_blank(self.extraction.get("declared_total_credits")):
            critical_keys.append("declared_total_credits")

        # Preserve deterministic order without duplicates.
        seen: set[str] = set()
        ordered_keys = [k for k in critical_keys if not (k in seen or seen.add(k))]

        for key in ordered_keys:
            record = self.evidence_fields.get(key)
            if not self.policy.require_evidence:
                self.field_statuses[key] = "not_required"
                continue
            if not isinstance(record, Mapping):
                self.field_statuses[key] = "missing_evidence"
                self.add(
                    f"evidence.{key}",
                    "evidence",
                    "needs_review",
                    "evidence.missing",
                    f"No evidence record was supplied for {key!r}; the value is not validated.",
                    fields=(key,),
                    inputs={key: self.extraction.get(key)},
                )
                continue
            self._check_one_evidence_record(key, record)

    def _check_one_evidence_record(self, key: str, record: Mapping[str, Any]) -> None:
        status_raw = record.get("status", "present")
        status = _normalise_label(status_raw) if not _is_blank(status_raw) else ""
        self.field_statuses[key] = status or "unknown"
        had_problem = False

        if status in _MISSING_STATUSES:
            had_problem = True
            self.add(
                f"evidence.{key}.missing",
                "evidence",
                "needs_review",
                "evidence.missing",
                f"Evidence for {key!r} says the value is missing.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "status": status_raw},
                evidence_keys=(key,),
            )
        elif status in _UNREADABLE_STATUSES:
            had_problem = True
            self.add(
                f"evidence.{key}.unreadable",
                "evidence",
                "needs_review",
                "evidence.unreadable",
                f"Evidence for {key!r} says the reading is unreadable.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "status": status_raw},
                evidence_keys=(key,),
            )
        elif status in _UNCERTAIN_STATUSES:
            had_problem = True
            self.add(
                f"evidence.{key}.uncertain",
                "evidence",
                "needs_review",
                "evidence.uncertain",
                f"Evidence for {key!r} is uncertain and needs human verification.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "status": status_raw},
                evidence_keys=(key,),
            )
        elif status in _CONFLICTING_STATUSES:
            had_problem = True
            self.add(
                f"evidence.{key}.conflicting",
                "evidence",
                "needs_review",
                "evidence.conflicting",
                f"Evidence for {key!r} records contradictory readings.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "status": status_raw},
                evidence_keys=(key,),
            )
        elif status not in _PRESENT_STATUSES:
            had_problem = True
            self.add(
                f"evidence.{key}.status",
                "evidence",
                "needs_review",
                "evidence.unknown_status",
                f"Evidence for {key!r} has an unrecognised status {status_raw!r}.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "status": status_raw},
                evidence_keys=(key,),
            )

        readability = record.get("readability")
        if not _is_blank(readability) and _normalise_label(readability) not in _CLEAR_READABILITY:
            had_problem = True
            self.add(
                f"evidence.{key}.readability",
                "evidence",
                "needs_review",
                "evidence.unclear_readability",
                f"Evidence for {key!r} has readability {readability!r}, not clear.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "readability": readability},
                evidence_keys=(key,),
            )

        page = record.get("page_number", record.get("page"))
        if not (isinstance(page, int) and not isinstance(page, bool) and page >= 1):
            had_problem = True
            self.add(
                f"evidence.{key}.page",
                "evidence",
                "needs_review",
                "evidence.missing_page_reference",
                f"Evidence for {key!r} has no valid 1-based page reference.",
                fields=(key,),
                inputs={key: self.extraction.get(key), "page_number": page},
                evidence_keys=(key,),
            )

        quote = record.get("evidence_text", record.get("quote", record.get("text")))
        if not isinstance(quote, str) or not quote.strip():
            had_problem = True
            self.add(
                f"evidence.{key}.quote",
                "evidence",
                "needs_review",
                "evidence.missing_quote",
                f"Evidence for {key!r} has no visible supporting text quote.",
                fields=(key,),
                inputs={key: self.extraction.get(key)},
                evidence_keys=(key,),
            )

        confidence_raw = record.get("confidence")
        if not _is_blank(confidence_raw):
            confidence = _parse_decimal(confidence_raw)
            if confidence is None:
                had_problem = True
                self.add(
                    f"evidence.{key}.confidence",
                    "evidence",
                    "needs_review",
                    "evidence.invalid_confidence",
                    f"Evidence confidence for {key!r} is not a valid number: {confidence_raw!r}.",
                    fields=(key,),
                    inputs={key: confidence_raw},
                    evidence_keys=(key,),
                )
            elif confidence < self.policy.min_confidence:
                had_problem = True
                self.add(
                    f"evidence.{key}.confidence",
                    "evidence",
                    "needs_review",
                    "evidence.low_confidence",
                    f"Evidence confidence for {key!r} ({confidence}) is below the policy minimum ({self.policy.min_confidence}); model confidence is not proof.",
                    fields=(key,),
                    inputs={
                        key: self.extraction.get(key),
                        "confidence": confidence,
                        "min_confidence": self.policy.min_confidence,
                    },
                    evidence_keys=(key,),
                )

        if "value" in record and not key.startswith(f"{self.policy.subject_table_key}["):
            observed = record.get("value")
            extracted = self.extraction.get(key)
            if not _values_equivalent(extracted, observed):
                had_problem = True
                self.add(
                    f"evidence.{key}.value",
                    "evidence",
                    "needs_review",
                    "evidence.contradictory_value",
                    f"Evidence value for {key!r} ({observed!r}) contradicts the extracted value ({extracted!r}).",
                    fields=(key,),
                    inputs={key: extracted, "evidence_value": observed},
                    evidence_keys=(key,),
                )

        if not had_problem:
            self.add(
                f"evidence.{key}",
                "evidence",
                "pass",
                "evidence.supported",
                f"{key!r} is supported by page {page} evidence text.",
                fields=(key,),
                inputs={key: self.extraction.get(key)},
                evidence_keys=(key,),
            )

    def run(self) -> ValidationResult:
        expected = self.check_classification()
        if not expected:
            # An unrelated/other document is an abstention. Missing/unknown
            # classification continues through other checks so all review
            # reasons are recorded.
            if any(f.category == "abstention" for f in self.findings):
                return self.finish()
        if not self.check_document_legibility():
            return self.finish()
        self.check_identity()
        self.check_subjects_and_totals()
        self.check_pages()
        self.check_evidence()
        return self.finish()


def _values_equivalent(left: Any, right: Any) -> bool:
    left_decimal = _parse_decimal(left)
    right_decimal = _parse_decimal(right)
    if left_decimal is not None and right_decimal is not None:
        return left_decimal == right_decimal
    if _is_blank(left) and _is_blank(right):
        return True
    return " ".join(str(left).strip().casefold().split()) == " ".join(
        str(right).strip().casefold().split()
    )


def validate_marksheet(
    observation: Mapping[str, Any],
    policy: ValidationPolicy | None = None,
) -> ValidationResult:
    """Validate one extraction observation and return a deterministic verdict.

    The canonical observation shape is documented in
    ``playground_workflow/README.md``. Example::

        {
          "document_id": "s01",
          "classification": {"label": "academic_marksheet"},
          "pages": {"page_count": 1},
          "extraction": {
            "student_name": "...",
            "student_id": "...",
            "institution_name": "...",
            "total_obtained": 339,
            "total_max": 400,
            "percentage": 84.75,
            "page_number": 1,
            "stated_total_pages": 1,
            "subjects": [
              {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 85}
            ]
          },
          "evidence": {
            "document": {"legibility": "clear"},
            "fields": {
              "student_name": {
                "status": "present",
                "readability": "clear",
                "confidence": "0.99",
                "page_number": 1,
                "evidence_text": "Student Name: ...",
                "value": "..."
              }
            }
          }
        }
    """

    return _Validator(observation, policy).run()


__all__ = [
    "DEFAULT_POLICY",
    "Decision",
    "EvidenceReference",
    "ValidationFinding",
    "ValidationPolicy",
    "ValidationResult",
    "observation_from_workflow_facts",
    "validate_marksheet",
]

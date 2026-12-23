"""Schema, connection, fixture, and prompt isolation tests for the workflow."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from playground_workflow.validation.validation import (
    observation_from_workflow_facts,
    validate_marksheet,
)
from playground_workflow.validation.verify_workflow import (
    verify_workflow,
    verify_workflow_file,
)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = ROOT / "playground_workflow"
WORKFLOW_PATH = WORKFLOW_DIR / "workflow.json"
GROUND_TRUTH_PATH = WORKFLOW_DIR / "sample_expected_output" / "ground_truth.json"


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def workflow() -> dict[str, Any]:
    return _load_json(WORKFLOW_PATH)


@pytest.fixture
def ground_truth() -> dict[str, Any]:
    return _load_json(GROUND_TRUTH_PATH)


def _load_generator() -> Any:
    path = ROOT / "scripts" / "generate_synthetic_marksheets.py"
    spec = importlib.util.spec_from_file_location("generate_synthetic_marksheets_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_workflow_passes_schema_and_connection_verification() -> None:
    assert verify_workflow_file(WORKFLOW_PATH) == []


def test_workflow_has_exact_pipeline_stages_and_decision_enum(workflow: dict[str, Any]) -> None:
    assert [block["type"] for block in workflow["blocks"]] == [
        "document",
        "parse",
        "classify",
        "extract",
        "check",
        "extract",
        "followup",
        "check",
        "check",
        "review",
    ]
    decision_block = next(block for block in workflow["blocks"] if block["id"] == "decision")
    decision_rule = next(rule for rule in decision_block["rules"] if rule["key"] == "decision")
    for decision in ("ACCEPT", "SEND_FOR_REVIEW", "ABSTAIN"):
        assert f'"{decision}"' in decision_rule["calc"]
    assert decision_rule["value"] == "ACCEPT"
    assert decision_rule["op"] == "equals"


def test_workflow_extract_schema_matches_prompt_fields(workflow: dict[str, Any]) -> None:
    blocks = {block["id"]: block for block in workflow["blocks"]}
    marks = blocks["extract_marksheet"]
    field_keys = [field["key"] for field in marks["fields"]]
    assert field_keys == [
        "student_name",
        "student_id",
        "institution_name",
        "secondary_student_name",
        "secondary_student_id",
        "total_obtained",
        "total_max",
        "percentage",
        "page_number",
        "stated_total_pages",
        "declared_total_credits",
    ]
    assert "subjects" in {table["key"] for table in marks["tables"]}
    evidence = blocks["extract_evidence"]
    evidence_keys = [field["key"] for field in evidence["fields"]]
    assert evidence_keys == [
        "document_legibility",
        "evidence_student_name",
        "evidence_student_id",
        "evidence_institution_name",
        "evidence_total_obtained",
        "evidence_total_max",
        "evidence_percentage",
        "evidence_subjects",
        "evidence_page_marker",
        "evidence_credits",
        "evidence_conflicts",
        "low_confidence_fields",
    ]
    classification = blocks["classify_document"]
    assert classification["labels"] == ["academic_marksheet", "unrelated_document"]
    assert len(classification["descriptions"]) == len(classification["labels"])


def test_evidence_clear_sentinels_survive_playground_fact_normalisation(
    workflow: dict[str, Any],
) -> None:
    """Playground maps none/null-style extraction strings to null facts.

    The evidence hints therefore ask for non-null phrases, and the check
    formulas must accept those phrases rather than the literal 'none' string.
    """

    playground_null_marker = re.compile(r"^\s*(|null|none|n/a|na|nil|-|--)\s*$", re.I)
    blocks = {block["id"]: block for block in workflow["blocks"]}
    evidence_fields = {field["key"]: field["hint"] for field in blocks["extract_evidence"]["fields"]}

    conflict_hint = evidence_fields["evidence_conflicts"]
    low_confidence_hint = evidence_fields["low_confidence_fields"]
    assert "no conflict found" in conflict_hint.casefold()
    assert "no uncertain fields" in low_confidence_hint.casefold()
    assert "reply exactly 'none'" not in conflict_hint.casefold()
    assert "reply exactly 'none'" not in low_confidence_hint.casefold()
    assert not playground_null_marker.fullmatch("no conflict found")
    assert not playground_null_marker.fullmatch("no uncertain fields")

    rules = {rule["id"]: rule["calc"] for rule in blocks["verify_evidence"]["rules"]}
    assert 'has(extract_evidence.evidence_conflicts, "no conflict")' in rules["evidence-conflicts"]
    assert 'has(extract_evidence.evidence_conflicts, "no contradict")' in rules["evidence-conflicts"]
    assert 'has(extract_evidence.evidence_conflicts, "none")' not in rules["evidence-conflicts"]
    assert 'has(extract_evidence.low_confidence_fields, "no uncertain")' in rules[
        "evidence-low-confidence"
    ]
    assert 'has(extract_evidence.low_confidence_fields, "no low")' in rules[
        "evidence-low-confidence"
    ]
    assert 'has(extract_evidence.low_confidence_fields, "none")' not in rules[
        "evidence-low-confidence"
    ]


def test_workflow_does_not_reference_ground_truth_or_expected_output(
    workflow: dict[str, Any],
) -> None:
    serialised = json.dumps(workflow).casefold()
    for forbidden in (
        "ground_truth",
        "sample_expected_output",
        "expected_decision",
        "case_01",
        "case_10",
    ):
        assert forbidden.casefold() not in serialised


def test_static_verifier_rejects_duplicate_block_id(workflow: dict[str, Any]) -> None:
    broken = copy.deepcopy(workflow)
    broken["blocks"][1]["id"] = "input_document"
    errors = verify_workflow(broken)
    assert any("duplicate block id" in error for error in errors)


def test_static_verifier_rejects_unsupported_block_type(workflow: dict[str, Any]) -> None:
    broken = copy.deepcopy(workflow)
    broken["blocks"][1]["type"] = "translate"
    errors = verify_workflow(broken)
    assert any("unsupported block type" in error for error in errors)


def test_static_verifier_rejects_unknown_doc_reference(workflow: dict[str, Any]) -> None:
    broken = copy.deepcopy(workflow)
    broken["blocks"][1]["doc"] = "missing_document"
    errors = verify_workflow(broken)
    assert any("doc references unknown block" in error for error in errors)


def test_static_verifier_rejects_non_topological_after_dependency(
    workflow: dict[str, Any],
) -> None:
    broken = copy.deepcopy(workflow)
    broken["blocks"][1]["after"] = ["decision"]
    errors = verify_workflow(broken)
    assert any("is not earlier in the workflow" in error for error in errors)


def test_static_verifier_rejects_non_ancestor_formula_reference(
    workflow: dict[str, Any],
) -> None:
    broken = copy.deepcopy(workflow)
    validate_block = next(block for block in broken["blocks"] if block["id"] == "validate_marksheet")
    validate_block["rules"][0]["calc"] = "extract_evidence.document_legibility"
    errors = verify_workflow(broken)
    assert any("non-ancestor block" in error for error in errors)


def test_static_verifier_rejects_unknown_formula_function(workflow: dict[str, Any]) -> None:
    broken = copy.deepcopy(workflow)
    validate_block = next(block for block in broken["blocks"] if block["id"] == "validate_marksheet")
    validate_block["rules"][0]["calc"] = "mystery(extract_marksheet.student_name)"
    errors = verify_workflow(broken)
    assert any("unsupported formula function" in error for error in errors)


def test_static_verifier_rejects_missing_decision_enum_literal(
    workflow: dict[str, Any],
) -> None:
    broken = copy.deepcopy(workflow)
    decision_block = next(block for block in broken["blocks"] if block["id"] == "decision")
    decision_rule = next(rule for rule in decision_block["rules"] if rule["key"] == "decision")
    decision_rule["calc"] = 'if(decision.abstain_required == 1, "ABSTAIN", "ACCEPT")'
    errors = verify_workflow(broken)
    assert any("SEND_FOR_REVIEW" in error for error in errors)


def test_ground_truth_has_ten_isolated_cases_with_exact_decisions(
    ground_truth: dict[str, Any],
) -> None:
    cases = ground_truth["cases"]
    assert len(cases) == 10
    assert {case["case_id"] for case in cases} == {f"case_{i:02d}" for i in range(1, 11)}
    assert {case["scenario"] for case in cases} == {
        "clean",
        "blurred",
        "skewed",
        "missing_student_id",
        "incorrect_subject_total",
        "incorrect_percentage",
        "conflicting_student_identity",
        "missing_page",
        "unrelated_document",
        "difficult_to_read_marks",
    }
    expected_by_scenario = {
        "clean": "ACCEPT",
        "blurred": "ABSTAIN",
        "skewed": "ACCEPT",
        "missing_student_id": "SEND_FOR_REVIEW",
        "incorrect_subject_total": "SEND_FOR_REVIEW",
        "incorrect_percentage": "SEND_FOR_REVIEW",
        "conflicting_student_identity": "SEND_FOR_REVIEW",
        "missing_page": "SEND_FOR_REVIEW",
        "unrelated_document": "ABSTAIN",
        "difficult_to_read_marks": "SEND_FOR_REVIEW",
    }
    assert {
        case["scenario"]: case["expected_decision"] for case in cases
    } == expected_by_scenario
    for case in cases:
        assert case["expected_decision"] in {"ACCEPT", "SEND_FOR_REVIEW", "ABSTAIN"}
        pdf_path = ROOT / "playground_workflow" / case["input_file"]
        assert pdf_path.is_file()
        # Opaque names only: filename does not disclose the scenario.
        assert case["scenario"] not in pdf_path.name
        assert pdf_path.name.startswith("marksheet_")


def test_ground_truth_cases_match_deterministic_python_validation(
    ground_truth: dict[str, Any],
) -> None:
    for case in ground_truth["cases"]:
        facts = {
            "classify_document": case["classification"],
            "extract_marksheet": case["extraction"],
        }
        observation = observation_from_workflow_facts(
            facts,
            page_count=case["page_count"],
            evidence=case["evidence"],
            document_id=case["case_id"],
        )
        result = validate_marksheet(observation)
        assert result.decision == case["expected_decision"], (
            case["case_id"],
            case["scenario"],
            result.decision_reasons,
        )
        reason_codes = {
            finding.reason_code for finding in result.findings if finding.outcome != "pass"
        }
        assert set(case["expected_reason_codes"]).issubset(reason_codes), (
            case["case_id"],
            case["scenario"],
            case["expected_reason_codes"],
            reason_codes,
        )


def test_synthetic_pdfs_are_deterministic_and_match_committed_ground_truth(
    ground_truth: dict[str, Any],
) -> None:
    generator = _load_generator()
    cases = generator.build_cases()
    assert len(cases) == 10
    for generated, stored in zip(cases, ground_truth["cases"], strict=True):
        pdf_bytes = generated.pop("_pdf")
        assert generated == stored
        disk_bytes = (ROOT / "playground_workflow" / stored["input_file"]).read_bytes()
        assert pdf_bytes == disk_bytes


def test_synthetic_pdfs_do_not_leak_ground_truth_or_answers(
    ground_truth: dict[str, Any],
) -> None:
    forbidden = (
        "ground_truth",
        "expected_decision",
        "SEND_FOR_REVIEW",
        "ABSTAIN",
        "ACCEPT",
        "case_01",
        "sample_expected_output",
    )
    for case in ground_truth["cases"]:
        path = ROOT / "playground_workflow" / case["input_file"]
        raw = path.read_bytes()
        assert raw.startswith(b"%PDF-")
        for token in forbidden:
            assert token.encode("utf-8") not in raw, (path.name, token)
        with pymupdf.open(path) as document:
            assert document.page_count == 1
            page = document[0]
            text = page.get_text()
            metadata = document.metadata or {}
            assert page.rect.width > 500 and page.rect.height > 700
        for token in forbidden:
            assert token not in text, (path.name, token)
            assert token not in json.dumps(metadata), (path.name, token)
        # Text-bearing and image-only PDFs are present as designed: blurred,
        # skewed, and difficult-to-read pages are expected to have no text layer.
        if case["scenario"] == "clean":
            assert "Asha Verma" in text
        if case["scenario"] in {"blurred", "skewed", "difficult_to_read_marks"}:
            assert text == ""


def test_synthetic_pdf_generation_is_byte_for_byte_repeatable() -> None:
    generator = _load_generator()
    first = [case["_pdf"] for case in generator.build_cases()]
    second = [case["_pdf"] for case in generator.build_cases()]
    assert first == second
    assert len(set(first)) == 10


def test_required_deliverables_exist_and_are_non_empty() -> None:
    expected_files = [
        "README.md",
        "workflow_spec.md",
        "workflow.json",
        "manual_import_guide.md",
        "prompts/classification.txt",
        "prompts/extraction.txt",
        "prompts/evidence_verification.txt",
        "validation/validation.py",
        "sample_expected_output/ground_truth.json",
    ]
    for relative in expected_files:
        path = WORKFLOW_DIR / relative
        assert path.is_file(), relative
        assert path.stat().st_size > 0, relative


def test_prompt_files_are_isolated_from_ground_truth() -> None:
    prompt_paths = [
        WORKFLOW_DIR / "prompts" / "classification.txt",
        WORKFLOW_DIR / "prompts" / "extraction.txt",
        WORKFLOW_DIR / "prompts" / "evidence_verification.txt",
    ]
    forbidden = (
        "ground_truth",
        "sample_expected_output",
        "expected_decision",
        "marksheet_01.pdf",
        "marksheet_02.pdf",
        "expected_reason_codes",
    )
    for path in prompt_paths:
        text = path.read_text(encoding="utf-8")
        assert text.strip()
        lowered = text.casefold()
        for token in forbidden:
            assert token.casefold() not in lowered, (path.name, token)
        assert "Patram" in text, f"{path.name} should state the Patram visual reading constraint"


def test_extraction_and_evidence_prompts_match_workflow_field_names(
    workflow: dict[str, Any],
) -> None:
    blocks = {block["id"]: block for block in workflow["blocks"]}
    extraction_prompt = (WORKFLOW_DIR / "prompts" / "extraction.txt").read_text(encoding="utf-8")
    for field in blocks["extract_marksheet"]["fields"]:
        assert field["key"] in extraction_prompt
    for table in blocks["extract_marksheet"]["tables"]:
        assert table["key"] in extraction_prompt
        for column in table["columns"]:
            assert column["key"] in extraction_prompt
    evidence_prompt = (WORKFLOW_DIR / "prompts" / "evidence_verification.txt").read_text(
        encoding="utf-8"
    )
    for field in blocks["extract_evidence"]["fields"]:
        assert field["key"] in evidence_prompt
    assert "no conflict found" in evidence_prompt.casefold()
    assert "no uncertain fields" in evidence_prompt.casefold()
    classification_prompt = (WORKFLOW_DIR / "prompts" / "classification.txt").read_text(
        encoding="utf-8"
    )
    for label in blocks["classify_document"]["labels"]:
        assert label in classification_prompt

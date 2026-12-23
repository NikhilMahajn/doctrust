"""Static schema and connection checks for the exported Playground workflow.

The checks mirror the normalised workflow shape accepted by the BharatGen
Playground workflow parser (``version: 2``). They deliberately do not call any
language model and do not prove live inference correctness; they establish that
the JSON artifact has supported block types, exact fields, valid references,
acyclic dependencies, readable check formulas, and the required DocTrust stage
ordering.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SUPPORTED_TYPES = {
    "document",
    "ask",
    "followup",
    "parse",
    "extract",
    "classify",
    "split",
    "section",
    "check",
    "review",
    "foreach",
    "subflow",
}

BLOCK_FIELDS: dict[str, set[str]] = {
    "document": {
        "id",
        "title",
        "type",
        "expected",
        "verify",
        "onMismatch",
        "sample",
        "fileName",
        "after",
    },
    "parse": {"id", "title", "type", "doc", "pages", "format", "when", "after"},
    "classify": {
        "id",
        "title",
        "type",
        "doc",
        "pages",
        "labels",
        "descriptions",
        "when",
        "after",
    },
    "extract": {
        "id",
        "title",
        "type",
        "doc",
        "pages",
        "fields",
        "when",
        "after",
    },
    "followup": {
        "id",
        "title",
        "type",
        "doc",
        "pages",
        "prompt",
        "useEarlier",
        "when",
        "after",
    },
    "check": {"id", "title", "type", "rules", "when", "after"},
    "review": {
        "id",
        "title",
        "type",
        "instruction",
        "editable",
        "when",
        "after",
    },
    "ask": {
        "id",
        "title",
        "type",
        "doc",
        "pages",
        "prompt",
        "useEarlier",
        "when",
        "after",
    },
    "section": {"id", "title", "type", "doc", "pages", "guidelines", "when", "after"},
    "split": {
        "id",
        "title",
        "type",
        "doc",
        "method",
        "types",
        "perDocument",
        "when",
        "after",
    },
    "foreach": {
        "id",
        "title",
        "type",
        "source",
        "cap",
        "body",
        "when",
        "after",
    },
    "subflow": {"id", "title", "type", "ref", "bind", "output", "when", "after"},
}

RULE_FIELDS = {
    "id",
    "field",
    "op",
    "value",
    "value2",
    "other",
    "severity",
    "calc",
    "key",
    "label",
}
RULE_OPS = {
    "present",
    "equals",
    "not_equals",
    "contains",
    "at_least",
    "at_most",
    "between",
    "valid",
    "same_as",
    "name_match",
    "sum_of",
    "age_at_least",
    "age_at_most",
    "before",
    "after",
    "within_days",
    "group",
}
FORMULA_FUNCTIONS = {
    "sum",
    "count",
    "min",
    "max",
    "abs",
    "round",
    "floor",
    "ceil",
    "emi",
    "loan_for",
    "days",
    "mid",
    "upper",
    "len",
    "digits",
    "if",
    "in",
    "all",
    "any",
    "not",
    "has",
    "howmany",
    "pick",
    "first",
    "last",
    "valid",
    "lastword",
    "gst_state",
}
EXTRACT_KINDS = {"str", "num", "money", "date", "code", "bool"}
DECISIONS = ("ACCEPT", "SEND_FOR_REVIEW", "ABSTAIN")

_BLOCK_REF_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)")
_FUNCTION_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _check_pages(pages: Any, location: str, errors: list[str]) -> None:
    if not isinstance(pages, dict):
        errors.append(f"{location}: pages must be an object")
        return
    if set(pages) != {"mode", "list"}:
        errors.append(f"{location}: pages must have exactly mode and list")
    if pages.get("mode") not in {"first", "all", "choose"}:
        errors.append(f"{location}: unsupported pages mode {pages.get('mode')!r}")
    if not isinstance(pages.get("list"), str):
        errors.append(f"{location}: pages.list must be a string")


def _check_extract_fields(
    fields: Any, location: str, errors: list[str]
) -> set[str]:
    keys: set[str] = set()
    if not isinstance(fields, list):
        errors.append(f"{location}: fields must be a list")
        return keys
    for index, field in enumerate(fields):
        loc = f"{location}.fields[{index}]"
        if not isinstance(field, dict) or set(field) != {"key", "kind", "hint"}:
            errors.append(f"{loc}: field must contain exactly key, kind, hint")
            continue
        key = field.get("key")
        if not isinstance(key, str) or not _IDENTIFIER_RE.fullmatch(key):
            errors.append(f"{loc}: invalid field key {key!r}")
        elif key in keys:
            errors.append(f"{loc}: duplicate field key {key!r}")
        else:
            keys.add(key)
        if field.get("kind") not in EXTRACT_KINDS:
            errors.append(f"{loc}: unsupported field kind {field.get('kind')!r}")
        if not isinstance(field.get("hint"), str) or not field["hint"].strip():
            errors.append(f"{loc}: hint must be a non-empty string")
    return keys


def _check_extract_tables(
    tables: Any, location: str, errors: list[str]
) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    if tables is None:
        return result
    if not isinstance(tables, list):
        errors.append(f"{location}.tables: must be a list")
        return result
    for index, table in enumerate(tables):
        loc = f"{location}.tables[{index}]"
        if not isinstance(table, dict) or set(table) != {"key", "columns", "hint"}:
            errors.append(f"{loc}: table must contain exactly key, columns, hint")
            continue
        key = table.get("key")
        if not isinstance(key, str) or not _IDENTIFIER_RE.fullmatch(key):
            errors.append(f"{loc}: invalid table key {key!r}")
            continue
        if key in result:
            errors.append(f"{loc}: duplicate table key {key!r}")
            continue
        if not isinstance(table.get("hint"), str) or not table["hint"].strip():
            errors.append(f"{loc}: table hint must be non-empty")
        columns = table.get("columns")
        column_keys: set[str] = set()
        if not isinstance(columns, list) or not columns:
            errors.append(f"{loc}: table must have at least one column")
            continue
        for col_index, column in enumerate(columns):
            c_loc = f"{loc}.columns[{col_index}]"
            if not isinstance(column, dict) or set(column) != {"key", "kind", "hint"}:
                errors.append(f"{c_loc}: column must contain exactly key, kind, hint")
                continue
            c_key = column.get("key")
            if not isinstance(c_key, str) or not _IDENTIFIER_RE.fullmatch(c_key):
                errors.append(f"{c_loc}: invalid column key {c_key!r}")
            elif c_key in column_keys:
                errors.append(f"{c_loc}: duplicate column key {c_key!r}")
            else:
                column_keys.add(c_key)
            if column.get("kind") not in EXTRACT_KINDS:
                errors.append(f"{c_loc}: unsupported column kind {column.get('kind')!r}")
            if not isinstance(column.get("hint"), str) or not column["hint"].strip():
                errors.append(f"{c_loc}: column hint must be non-empty")
        result[key] = column_keys
    return result


def verify_workflow(data: Any) -> list[str]:
    """Return a list of schema/connection errors; an empty list means valid."""

    errors: list[str] = []
    if not isinstance(data, dict):
        return ["workflow root must be a JSON object"]

    allowed_top = {"id", "name", "blocks", "version"}
    extra_top = set(data) - allowed_top
    if extra_top:
        errors.append(f"workflow has unexpected top-level keys: {sorted(extra_top)}")
    if data.get("version") != 2:
        errors.append("workflow version must be 2")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("workflow name must be a non-empty string")
    elif len(name) > 80:
        errors.append("workflow name must be at most 80 characters")
    if "id" in data and (not isinstance(data["id"], str) or not data["id"].strip()):
        errors.append("workflow id must be a non-empty string when present")

    blocks = data.get("blocks")
    if not isinstance(blocks, list):
        return [*errors, "workflow blocks must be a list"]
    if not 1 <= len(blocks) <= 60:
        return [*errors, "workflow must contain between 1 and 60 blocks"]

    by_id: dict[str, dict[str, Any]] = {}
    for index, block in enumerate(blocks):
        loc = f"blocks[{index}]"
        if not isinstance(block, dict):
            errors.append(f"{loc}: block must be an object")
            continue
        block_id = block.get("id")
        if not isinstance(block_id, str) or not _IDENTIFIER_RE.fullmatch(block_id):
            errors.append(f"{loc}: block id must be an identifier, got {block_id!r}")
            continue
        if block_id in by_id:
            errors.append(f"{loc}: duplicate block id {block_id!r}")
            continue
        by_id[block_id] = block
        btype = block.get("type")
        if btype not in SUPPORTED_TYPES:
            errors.append(f"{block_id}: unsupported block type {btype!r}")
            continue
        expected_keys = BLOCK_FIELDS[btype]
        optional_keys = {"tables"} if btype == "extract" else set()
        actual_keys = set(block)
        missing = expected_keys - actual_keys
        extra = actual_keys - expected_keys - optional_keys
        if missing or extra:
            errors.append(
                f"{block_id}: {btype} block fields differ; "
                f"missing={sorted(missing)}, extra={sorted(extra)}"
            )
        if not isinstance(block.get("title"), str) or not block["title"].strip():
            errors.append(f"{block_id}: title must be a non-empty string")

        if btype == "document":
            if not isinstance(block.get("expected"), str) or not block["expected"].strip():
                errors.append(f"{block_id}: document expected type must be non-empty")
            if block.get("verify") is not True:
                errors.append(f"{block_id}: imported workflow should verify expected type")
            if block.get("onMismatch") not in {"go", "stop"}:
                errors.append(f"{block_id}: onMismatch must be 'go' or 'stop'")
            for key in ("sample", "fileName"):
                if block.get(key) is not None and not isinstance(block.get(key), str):
                    errors.append(f"{block_id}: {key} must be null or a string")
        elif btype in {"parse", "classify", "extract", "followup", "ask", "section"}:
            _check_pages(block.get("pages"), block_id, errors)
        if btype == "parse" and block.get("format") not in {"md", "json", "html-plain"}:
            errors.append(f"{block_id}: unsupported parse format {block.get('format')!r}")
        if btype == "classify":
            labels = block.get("labels")
            descriptions = block.get("descriptions")
            if not isinstance(labels, list) or len(labels) < 2:
                errors.append(f"{block_id}: classify needs at least two labels")
            elif any(not isinstance(label, str) or not label.strip() for label in labels):
                errors.append(f"{block_id}: classify labels must be non-empty strings")
            elif len({label.strip().casefold() for label in labels}) != len(labels):
                errors.append(f"{block_id}: classify labels must be unique")
            if not isinstance(descriptions, list):
                errors.append(f"{block_id}: classify descriptions must be a list")
            elif isinstance(labels, list) and len(descriptions) != len(labels):
                errors.append(f"{block_id}: descriptions must align with labels")
        if btype == "extract":
            fields = block.get("fields")
            keys = _check_extract_fields(fields, block_id, errors)
            table_keys = _check_extract_tables(block.get("tables"), block_id, errors)
            if "tables" in block and not isinstance(block.get("tables"), list):
                errors.append(f"{block_id}: tables must be a list when present")
            if not keys and not table_keys:
                errors.append(f"{block_id}: extract needs at least one field or table")
            if keys & set(table_keys):
                errors.append(f"{block_id}: field and table keys must be distinct")
        if btype == "followup":
            if not isinstance(block.get("prompt"), str) or not block["prompt"].strip():
                errors.append(f"{block_id}: followup prompt must be non-empty")
        if btype == "review":
            if not isinstance(block.get("instruction"), str) or not block["instruction"].strip():
                errors.append(f"{block_id}: review instruction must be non-empty")
            if not isinstance(block.get("editable"), bool):
                errors.append(f"{block_id}: review editable must be boolean")
        if btype == "check":
            rules = block.get("rules")
            if not isinstance(rules, list) or not rules:
                errors.append(f"{block_id}: check needs at least one rule")
                continue
            seen_rule_ids: set[str] = set()
            seen_calc_keys: set[str] = set()
            for r_index, rule in enumerate(rules):
                r_loc = f"{block_id}.rules[{r_index}]"
                if not isinstance(rule, dict):
                    errors.append(f"{r_loc}: rule must be an object")
                    continue
                missing_rule = RULE_FIELDS - set(rule)
                extra_rule = set(rule) - RULE_FIELDS
                if missing_rule or extra_rule:
                    errors.append(
                        f"{r_loc}: rule fields differ; missing={sorted(missing_rule)}, extra={sorted(extra_rule)}"
                    )
                rid = rule.get("id")
                if not isinstance(rid, str) or not rid.strip():
                    errors.append(f"{r_loc}: rule id must be non-empty")
                elif rid in seen_rule_ids:
                    errors.append(f"{r_loc}: duplicate rule id {rid!r}")
                else:
                    seen_rule_ids.add(rid)
                if rule.get("op") not in RULE_OPS:
                    errors.append(f"{r_loc}: unsupported check op {rule.get('op')!r}")
                if rule.get("severity") not in {"fail", "flag"}:
                    errors.append(f"{r_loc}: severity must be fail or flag")
                calc = rule.get("calc")
                if not isinstance(calc, str) or not calc.strip():
                    errors.append(f"{r_loc}: calc formula must be non-empty")
                    continue
                key = rule.get("key")
                if not isinstance(key, str) or not _IDENTIFIER_RE.fullmatch(key):
                    errors.append(f"{r_loc}: calc key must be an identifier, got {key!r}")
                elif key in seen_calc_keys:
                    errors.append(f"{r_loc}: duplicate calc key {key!r}")
                else:
                    seen_calc_keys.add(key)
                if not isinstance(rule.get("label"), str) or not rule["label"].strip():
                    errors.append(f"{r_loc}: label must be non-empty")
                for function_name in _FUNCTION_RE.findall(calc):
                    if function_name not in FORMULA_FUNCTIONS:
                        errors.append(
                            f"{r_loc}: unsupported formula function {function_name!r}"
                        )

    if errors:
        return errors

    # Explicit dependency wiring: every block after a document must have valid
    # after references, no cycles, and the declared order must be topological.
    deps: dict[str, list[str]] = {}
    position = {block["id"]: index for index, block in enumerate(blocks)}
    for index, block in enumerate(blocks):
        block_id = block["id"]
        after = block.get("after")
        if not isinstance(after, list) or any(not isinstance(v, str) for v in after):
            errors.append(f"{block_id}: after must be a list of block ids")
            after = []
        unique_after = list(dict.fromkeys(after))
        if len(unique_after) != len(after):
            errors.append(f"{block_id}: after contains duplicate block ids")
        for dep in after:
            if dep == block_id:
                errors.append(f"{block_id}: block cannot depend on itself")
            elif dep not in by_id:
                errors.append(f"{block_id}: after references unknown block {dep!r}")
            elif position[dep] >= index:
                errors.append(f"{block_id}: after dependency {dep!r} is not earlier in the workflow")
        deps[block_id] = [dep for dep in unique_after if dep in by_id and dep != block_id]

    def ancestors(block_id: str) -> set[str]:
        seen: set[str] = set()
        stack = list(deps.get(block_id, []))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(deps.get(current, []))
        return seen

    # Document references and block-specific references.
    for block in blocks:
        block_id = block["id"]
        btype = block["type"]
        if btype in {"parse", "classify", "extract", "followup", "ask", "section"}:
            doc = block.get("doc")
            if doc not in by_id:
                errors.append(f"{block_id}: doc references unknown block {doc!r}")
            elif by_id[doc]["type"] not in {"document", "split"}:
                errors.append(f"{block_id}: doc must reference a document or split block, got {by_id[doc]['type']}")
            if doc in by_id and doc not in ancestors(block_id):
                errors.append(f"{block_id}: doc block {doc!r} is not an ancestor via after")
        if btype == "split":
            doc = block.get("doc")
            if doc not in by_id or by_id[doc]["type"] != "document":
                errors.append(f"{block_id}: split must read a document block")
            if block.get("method") not in {"auto", "types", "pages"}:
                errors.append(f"{block_id}: unsupported split method")
            if not isinstance(block.get("types"), list):
                errors.append(f"{block_id}: split types must be a list")
            if not isinstance(block.get("perDocument"), bool):
                errors.append(f"{block_id}: split perDocument must be boolean")
        if btype == "foreach":
            source = block.get("source")
            if source not in by_id:
                errors.append(f"{block_id}: foreach source references unknown block {source!r}")
            elif source not in ancestors(block_id):
                errors.append(f"{block_id}: foreach source must be an ancestor")
            if not isinstance(block.get("cap"), int) or not 1 <= block["cap"] <= 50:
                errors.append(f"{block_id}: foreach cap must be between 1 and 50")
            body = block.get("body")
            if not isinstance(body, list) or not body:
                errors.append(f"{block_id}: foreach body must be non-empty")
            else:
                for child in body:
                    if not isinstance(child, dict):
                        errors.append(f"{block_id}: foreach body entries must be blocks")
                        continue
                    if child.get("type") not in {
                        "ask",
                        "followup",
                        "parse",
                        "extract",
                        "classify",
                        "section",
                        "check",
                    }:
                        errors.append(f"{block_id}: unsupported foreach body type {child.get('type')!r}")
                    if child.get("type") == "review":
                        errors.append(f"{block_id}: review cannot be inside foreach")
        if btype == "subflow":
            if not isinstance(block.get("ref"), str) or not block["ref"].strip():
                errors.append(f"{block_id}: subflow ref must be non-empty")
            if not isinstance(block.get("bind"), (dict, list)):
                errors.append(f"{block_id}: subflow bind must be an object or list")
        if block.get("when") is not None:
            _verify_when(block, by_id, ancestors, errors)

    # Check formulas: resolve block.field references against earlier facts and
    # verify functions/key specifications.
    for block in blocks:
        if block["type"] != "check":
            continue
        block_id = block["id"]
        ancestors_set = ancestors(block_id)
        own_keys_so_far: set[str] = set()
        for rule in block["rules"]:
            calc = rule["calc"]
            for prefix, member in _BLOCK_REF_RE.findall(calc):
                if prefix not in by_id:
                    errors.append(
                        f"{block_id}/{rule['id']}: formula references unknown block {prefix!r}"
                    )
                    continue
                if prefix != block_id and prefix not in ancestors_set:
                    errors.append(
                        f"{block_id}/{rule['id']}: formula references non-ancestor block {prefix!r}"
                    )
                    continue
                target = by_id[prefix]
                target_type = target["type"]
                if prefix == block_id:
                    if member not in own_keys_so_far:
                        errors.append(
                            f"{block_id}/{rule['id']}: formula references own calc key {member!r} before it is computed"
                        )
                    continue
                if target_type == "extract":
                    field_keys = {field["key"] for field in target["fields"]}
                    table_keys = {table["key"] for table in target.get("tables", [])}
                    if member not in field_keys and member not in table_keys:
                        errors.append(
                            f"{block_id}/{rule['id']}: formula references unknown extract member {prefix}.{member}"
                        )
                elif target_type == "classify":
                    if member not in {"label", "reason"}:
                        errors.append(
                            f"{block_id}/{rule['id']}: formula references unknown classify member {prefix}.{member}"
                        )
                elif target_type == "check":
                    calc_keys = {r["key"] for r in target["rules"] if r.get("calc") is not None}
                    if member not in calc_keys:
                        errors.append(
                            f"{block_id}/{rule['id']}: formula references unknown calc key {prefix}.{member}"
                        )
                elif target_type == "document":
                    if member not in {"document_type", "is_expected", "reason"}:
                        errors.append(
                            f"{block_id}/{rule['id']}: formula references unknown document fact {prefix}.{member}"
                        )
                else:
                    errors.append(
                        f"{block_id}/{rule['id']}: formula references unsupported fact source {prefix!r} ({target_type})"
                    )
            own_keys_so_far.add(rule["key"])

        decision_rules = [r for r in block["rules"] if r.get("key") == "decision"]
        if decision_rules:
            formula = decision_rules[0]["calc"]
            for decision in DECISIONS:
                if f'"{decision}"' not in formula:
                    errors.append(
                        f"{block_id}: final decision formula must contain literal {decision!r}"
                    )

    # Required DocTrust pipeline stages, IDs, and ordering:
    # INPUT -> PARSE -> CLASSIFY -> EXTRACT -> VALIDATE -> EVIDENCE CHECK
    # -> DECISION -> HUMAN REVIEW.
    expected_sequence = [
        ("document", "input_document"),
        ("parse", "parse_document"),
        ("classify", "classify_document"),
        ("extract", "extract_marksheet"),
        ("check", "validate_marksheet"),
        ("extract", "extract_evidence"),
        ("followup", "evidence_review_notes"),
        ("check", "verify_evidence"),
        ("check", "decision"),
        ("review", "human_review"),
    ]
    actual_sequence = [(block["type"], block["id"]) for block in blocks]
    if actual_sequence != expected_sequence:
        errors.append(
            "workflow block sequence must be exactly "
            f"{expected_sequence}; got {actual_sequence}"
        )
    if not any(
        r.get("key") == "decision"
        for b in blocks
        if b["type"] == "check"
        for r in b.get("rules", [])
    ):
        errors.append("workflow needs a check rule with calc key 'decision'")
    if blocks[-1]["type"] != "review":
        errors.append("workflow should end with the human review block")

    # Decision facts must be represented only by the exact uppercase enum.
    for block in blocks:
        for rule in block.get("rules", []):
            if rule.get("key") == "decision" and rule.get("op") == "equals":
                if rule.get("value") != "ACCEPT":
                    errors.append(f"{block['id']}: decision rule value must be ACCEPT")
    return errors


def _verify_when(
    block: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    ancestors: Any,
    errors: list[str],
) -> None:
    block_id = block["id"]
    when = block["when"]
    if not isinstance(when, dict):
        errors.append(f"{block_id}: when must be null or an object")
        return
    if when.get("otherwise") is True:
        return
    if "items" in when:
        if when.get("mode") not in {"all", "any"}:
            errors.append(f"{block_id}: when group mode must be all or any")
        items = when.get("items")
        if not isinstance(items, list) or not items:
            errors.append(f"{block_id}: when group needs non-empty items")
        return
    if "ask" in when:
        return
    ref = when.get("block")
    if ref not in by_id:
        errors.append(f"{block_id}: when references unknown block {ref!r}")
    elif ref not in ancestors(block_id):
        errors.append(f"{block_id}: when block {ref!r} must be an ancestor")
    if when.get("op") not in {
        None,
        "contains",
        "not_contains",
        "equals",
        "not_equals",
        "present",
        "missing",
        "at_least",
        "at_most",
    }:
        errors.append(f"{block_id}: unsupported when op {when.get('op')!r}")


def verify_workflow_file(path: Path | str) -> list[str]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"could not read workflow JSON: {exc}"]
    return verify_workflow(data)


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    workflow_path = root / "playground_workflow" / "workflow.json"
    errors = verify_workflow_file(workflow_path)
    if errors:
        print(f"INVALID: {len(errors)} workflow schema/connection error(s)")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"OK: {workflow_path} passes schema and connection verification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

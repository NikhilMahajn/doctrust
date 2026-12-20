---
name: academic-validation
description: |-
  Implement DocTrust's deterministic academic verification rules for marks
  arithmetic, percentages, credits, student identity, document completeness, and
  cross-document consistency using pure Python and Decimal. Use when adding or
  changing validation rules, policy configuration, verdict logic, or validation
  tests; do not use for Patram inference, extraction merging, evaluation metrics,
  or Streamlit UI work.
---

# Academic Validation

## Purpose

Turn evidence-backed extraction results into deterministic verification findings. Validation uses explicit document values and versioned institutional policy only; it never calls a language model, never assumes grading conventions, and never approves missing, unreadable, conflicting, or policy-unknown cases.

## Activate This Skill When

- Implementing or modifying marks, totals, percentage, credit, grade, or result validation.
- Implementing identity matching, required-field/pages completeness checks, or cross-document consistency rules.
- Defining validation findings, policy inputs, verdict aggregation, or review triggers.
- Adding table-driven tests for arithmetic boundaries, identity normalization, or uncertain statuses.

Do not activate for Patram requests (`@patram-integration`), page extraction/merge (`@document-ai-extraction`), evaluation metrics (`@reliability-evaluation`), or UI review screens (`@doctrust-ui`).

## Rule Engine Boundary

Place validation in pure, deterministic modules separate from Patram clients, extraction prompts, and UI. A rule receives typed extraction outputs plus a versioned policy object and returns structured findings. It performs no network or model calls and has no hidden global configuration.

Use stable rule identifiers and result states such as `pass`, `fail`, and `needs_review` (plus explicit `not_applicable` only when the policy defines applicability). Each finding includes:

- `rule_id` and policy version.
- Outcome and machine-readable reason code.
- The exact input values, field statuses, and document/page evidence references used.
- A concise explanation safe to show a reviewer.
- No invented defaults for missing inputs.

Aggregate findings into a document decision without hiding any non-pass finding. Approval is possible only when all required rules pass, every critical field is `present` with evidence, all required pages were read, and no unreadable/conflicting/unknown-policy condition exists. Route uncertainty to review; expert rejection requires an explicit deterministic rule in policy.

## Implementation Workflow

1. **Load versioned policy explicitly.**
   - Represent policy as typed, validated configuration: required fields, document types, grading/rounding rules, pass criteria, identity normalization options, cross-document comparison rules, and source/version metadata.
   - Read grading scales, pass thresholds, rounding modes, credit weights, grade-to-percentage conversions, and tolerances only from supplied policy. Never assume a 10-point CGPA scale, 4.0 scale, 9.5 multiplier, 33/40 pass mark, grace marks, best-of-subject rule, or university-specific formula.
   - When a rule needs a policy value that is absent, ambiguous, or incompatible with the document, emit `needs_review` with `missing_policy` or `ambiguous_policy`; do not guess or use a common default.

2. **Check completeness and evidence prerequisites.**
   - Validate required fields per document type, required pages/sections, and successful page coverage before arithmetic.
   - Treat `missing` required fields as incomplete/failing per explicit policy, `unreadable` as needing review, and `conflicting` as needing review or rejection only when policy explicitly says so. Never map any of these to zero, blank, or pass.
   - Verify critical fields have valid page evidence. A field without evidence is not validated.

3. **Validate marks and percentages deterministically.**
   - Parse numeric values to `Decimal` from validated strings; never use binary `float` for marks, totals, percentages, credits, or comparisons. Reject unparsable or ambiguous numeric text.
   - Check per-component rules: non-negative marks, obtained marks not exceeding maximum marks, subject totals equal the sum of components, and aggregate totals equal the sum of included subjects. Use exact equality by default; any tolerance must be explicitly configured with a documented meaning, never a casual epsilon.
   - Compute percentage only when the denominator is positive and policy defines the formula, e.g. `(obtained / maximum) * 100`. Keep numerator/denominator and exact unrounded value in findings; apply rounding only with the policy's rounding mode and precision at the defined stage.
   - Compute credits, weighted averages, SGPA/CGPA, or grade conversions only when the exact formula, weights, scale, and grade table are supplied by policy. Otherwise mark the derived check `needs_review`.
   - Do not apply grade mappings, distinctions, divisions, or classification labels without explicit policy tables.

4. **Validate identity conservatively.**
   - Preserve display values; compare using documented normalization only: Unicode normalization such as NFKC, trimming, collapsing internal whitespace, and case folding where appropriate.
   - Treat roll/registration numbers as identifiers: preserve leading zeros, remove separators only if policy explicitly permits, and require exact normalized equality for automatic acceptance. Do not fuzzy match identifiers automatically.
   - Do not automatically approve name variants caused by initials, middle names, transliteration, spelling differences, or ordering. Flag them as `needs_review` with both values; never auto-reject solely from a fuzzy score unless policy explicitly defines that deterministic rule.
   - Include institution/program identity checks when those identifiers are part of the verification requirement.

5. **Validate across documents deterministically.**
   - Match document pairs by explicit identifiers (student/registration ID plus institution and document type), not by name alone. Record unmatched or ambiguous links as `needs_review`.
   - Compare shared fields required by policy: identity, institution, program, semester/year, subject codes/names, marks/maximums, credits, grades/results, and dates. Normalize only through documented field normalizers and compare exact values or policy-defined formulas.
   - When documents conflict, emit `conflicting`/`fail` findings with both source documents and evidence. Never silently prefer a "primary" document unless policy specifies source precedence and records it in the finding.
   - Compare grades, marks, and percentages across documents only through an explicit policy conversion table. If one document has a grade and another a percentage without policy, mark the comparison indeterminate/review.
   - Do not require fields that policy does not require for that document type.

6. **Aggregate the verdict and preserve auditability.**
   - Compute a deterministic overall outcome from rule outcomes using explicit precedence: explicit failure rules, then review conditions, then pass. Never let a pass in one rule mask a failure or unresolved uncertainty in another.
   - Represent any uncertain or incomplete input as review, never approval. Keep every finding, including warnings and passes, in the validation result for UI and evaluation.
   - Make rule outputs stable across runs: deterministic ordering, stable reason codes, UTC timestamps only at orchestration boundaries, immutable result models.

## Project-Specific Coding Standards

- Use Python 3.11+ type hints, Pydantic v2 immutable/validated models for findings and policy, and `decimal.Decimal` for all marks/percentage/credit arithmetic.
- Keep each rule a small pure function with explicit inputs and outputs; keep aggregation and policy loading separate from rule math.
- Avoid locale-dependent parsing and implicit number/date coercion. Parse Indian/international comma formats only with explicit documented parsing rules; if ambiguous, flag uncertainty.
- Never put magic thresholds, grade tables, or institution assumptions in rule functions. Load them from versioned policy data with source metadata.
- Do not call Patram or any LLM from validation code; do not perform file/network I/O inside individual rules.
- Reference evidence by document identifier, 1-based page, field name, and the original `EvidenceRef`; do not duplicate or rewrite evidence quotes.
- Keep validation independent from ground truth. Ground truth is only for evaluation comparison after predictions exist.

## Testing Requirements

Add relevant pytest tests with every validation change; arithmetic and verdict tests are mandatory.

- **Arithmetic tables:** exact sums, boundary marks (0, full marks, obtained > max, negative), component totals, multi-subject totals, zero/negative denominator, rounding at exact boundaries, and `0.1 + 0.2`-style Decimal precision traps.
- **Policy absence tests:** missing pass mark, missing grade scale, missing conversion table, missing credit weights, and ambiguous rounding rules must return `needs_review`, never a guessed verdict.
- **Identity tests:** whitespace/case/Unicode normalization, leading zeros preserved, separator policy, initials/middle-name differences and transliteration differences routed to review, and no fuzzy auto-approval.
- **Status tests:** missing, unreadable, conflicting, failed-page, and evidence-missing inputs produce the specified non-pass outcomes and never pass or get treated as zero.
- **Cross-document tests:** consistent matches, identifier mismatch, ambiguous document pairing, conflicting values retaining both evidence refs, source precedence only when policy permits, and grade-to-percentage comparisons blocked without conversion policy.
- **Verdict aggregation tests:** failures override passes; review conditions prevent approval; all-pass with complete evidence approves only under explicit policy.
- **Determinism/architecture tests:** same inputs produce identical findings; monkeypatch Patram/network functions to fail if called during validation.

## Common Failure Scenarios

- **Total marks do not sum to the printed aggregate:** emit an explicit arithmetic failure with component values and pages; do not adjust a component to make it fit.
- **Percentage is printed with different rounding:** compare using policy precision and report the rounding rule; do not silently use the printed value as proof of arithmetic.
- **Transcript uses grades and marksheet uses percentages:** require an explicit conversion policy; otherwise mark review.
- **Student name differs by middle name or diacritics:** flag for identity review with both normalized values, not automatic approval or rejection by similarity score.
- **Subject list is incomplete due to an unreadable page:** block completeness/aggregate approval pending review; do not treat omitted subjects as absent or zero.
- **Overwritten mark produces two candidates:** validation must see `conflicting` and route to review, not choose one.
- **Policy has a grade table but no pass threshold:** pass/fail rule returns `needs_review`; unrelated arithmetic can still report pass findings.
- **Document type has no required-field policy:** do not invent requirements; flag configuration/review until policy exists.

## Prohibitions

- Never use floating-point arithmetic for marks, percentages, totals, or credits.
- Never assume university grading conventions, scales, pass marks, rounding, grace rules, or conversions not supplied in explicit policy.
- Never call an LLM or Patram inside validation; validation must be deterministic Python.
- Never silently approve missing, unreadable, conflicting, incomplete, evidence-less, or policy-unknown information.
- Never replace uncertain values with defaults, zeros, or "most likely" values.
- Never overwrite cross-document conflicts or hide source values.
- Never use fuzzy identity matching to auto-approve or auto-reject without an explicit deterministic policy rule.
- Never use ground truth as validation input.
- Never merge validation changes without relevant pytest tests.

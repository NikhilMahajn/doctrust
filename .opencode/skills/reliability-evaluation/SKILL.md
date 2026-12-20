---
name: reliability-evaluation
description: |-
  Build and run DocTrust's reproducible reliability evaluation harness for real
  pipeline executions, defining baseline comparisons, accepted accuracy,
  coverage, false acceptance, review rate, abstention, and auditable run
  artifacts without fabricated metrics or ground-truth leakage. Use when adding
  evaluation datasets, metrics, baseline comparisons, reporting, or evaluation
  tests; do not use for extraction prompts or UI chart styling.
---

# Reliability Evaluation

## Purpose

Measure DocTrust honestly on frozen datasets using actual pipeline executions. Produce reproducible predictions, ground-truth joins, denominators, baseline comparisons, and reports so accuracy and abstention claims can be audited. No metric exists until it is computed from a real run.

## Activate This Skill When

- Implementing or changing the evaluation harness, prediction export, ground-truth join, or metric computation.
- Adding baselines or comparing pipeline variants.
- Defining evaluation manifests, run metadata, or report artifacts.
- Writing pytest tests for metric formulas, denominator edge cases, or leakage prevention.
- Reporting DocTrust results to reviewers or in documentation.

Do not activate for runtime extraction/validation logic (`@document-ai-extraction`, `@academic-validation`), Patram client behavior (`@patram-integration`), synthetic fixture generation (`@synthetic-document-testing`), or UI visualization (`@doctrust-ui`).

## Evaluation Contract

Keep inference separate from scoring:

1. **Input dataset**: frozen cases with stable `case_id`, document paths, and a manifest containing SHA-256 hashes. Ground truth lives in a separate file/directory, never in inference inputs or prompts.
2. **Execution**: run the real DocTrust pipeline (Patram 1.5, extraction, validation) on every case. Save raw outputs, statuses, evidence, review reasons, errors, and run metadata before loading ground truth for scoring.
3. **Scoring**: join predictions to ground truth by `case_id` only after inference. Reject missing, duplicate, or extra case IDs unless explicitly reported as coverage gaps; never silently drop them.
4. **Artifacts**: write immutable run directory with `manifest.json`, `predictions.jsonl`, `metrics.json`, and a human-readable report. Every metric carries numerator, denominator, sample count, metric definition version, and undefined/null when denominator is zero.

Define mutually exclusive item outcomes from the actual system result, for example:

- `auto_accept`: system approves/verifies without human review.
- `auto_reject`: system deterministically rejects under explicit policy.
- `review`: system routes to human review due to uncertainty/abstention.
- `error`: pipeline failed before a valid verdict (transport, parse, runtime failure).

Map outcomes from explicit typed verdicts, not fuzzy string matching. For verification tasks, define correctness per `case_id` against ground truth before computing rates. Record how `auto_reject` correctness is scored separately from accepted accuracy.

## Metric Definitions

Define and implement these exact formulas over `N` total evaluation items (including reviews and errors in `N`). Use integer counts and `Decimal`/fractions for ratios; convert to float only for display with labeled rounding. Return `null`/`N/A` when a denominator is zero; never report 0 or 100 for an empty denominator.

- **Coverage**: `auto_accept_count / N` (or explicitly document if your pipeline defines coverage as all automated verdicts `(auto_accept + auto_reject) / N`; pick one in the metric spec and label it consistently). Use `auto_accept / N` as DocTrust's default automation coverage, and report `auto_decision_coverage = (auto_accept + auto_reject) / N` separately if needed.
- **Accepted accuracy**: `correct_auto_accept / auto_accept_count`. This is the precision of automated approvals. Undefined when `auto_accept_count == 0`.
- **False acceptance**: report both clearly named quantities: `false_acceptance_rate = incorrect_auto_accept / auto_accept_count` (share of approvals that are wrong; complement of accepted accuracy) and `false_acceptance_volume = incorrect_auto_accept / N` (unconditional wrong-approval risk). State denominators in every report.
- **Review rate**: `review_count / N`, the share of items routed to human review.
- **Abstention rate**: `abstain_count / N`, where `abstain_count` is the count of items where the system withheld an automated accept/reject decision due to insufficient evidence (missing, unreadable, conflicting, or incomplete coverage). If all review routing is treated as abstention, state that and show the equality; otherwise keep review rate (all human-routed items) and abstention rate (evidence-based non-decisions) distinct using explicit reason codes.
- Also report raw counts, `error_rate = error_count / N`, and optionally rejection precision/coverage. Never change a denominator silently.

## Implementation Workflow

1. **Freeze the evaluation dataset.**
   - Store dataset manifest with case IDs, input paths/hashes, ground-truth path/hash, document types, tags, and expected-status annotations. Validate with Pydantic.
   - Use a manifest schema version and reject duplicate `case_id` values, path traversal, missing files, or hash mismatches.
   - Keep ground truth out of the inference loader. Pass only PDF paths and schema/prompt metadata to the pipeline.

2. **Run the real pipeline and persist predictions.**
   - Create a unique `run_id` with UTC start time, git commit, Patram model identifier, prompt/schema versions, configuration hash (excluding secrets), code dependency versions, random seed if used, and dataset manifest hash.
   - Execute all cases (or an explicitly labeled partial run with a recorded case subset). For each case record `case_id`, final outcome, field statuses, validation findings, evidence references, review reason, error class/message (redacted), latency, and raw artifact pointer.
   - Never invent predictions, simulate outputs, or patch missing cases with favorable defaults. API failures become `error` outcomes and count in `N`.

3. **Implement baselines cleanly.**
   - Compare at least: a trivial/no-validation baseline if available, Patram extraction with minimal handling, and the full DocTrust pipeline. Choose baselines that actually run on the same frozen cases with the same input images/document settings; document every difference in config.
   - Never use literature numbers, guessed baselines, or re-labeled runs as comparison data. Every baseline row must correspond to a stored run artifact with a `run_id`.
   - Do not change the full pipeline between baseline and DocTrust runs unless the change itself is the variable being evaluated and is recorded in the manifest.

4. **Score after inference.**
   - Load predictions and ground truth separately, validate schemas, join by `case_id`, and verify set equality (or report missing/extra cases explicitly).
   - Compute outcomes and metrics with pure functions over typed records. Keep accepted/incorrect logic explicit and tested; handle field-level and document-level correctness separately when both are reported.
   - Include reviews, abstentions, errors, and rejected cases in `N`; never silently exclude them. If a pre-registered exclusion rule exists, record it with counts and apply identically to all systems.
   - Round only for display and label rounding; use pandas for tabular aggregation when helpful, but derive rates from counts and test formulas independently.

5. **Emit reproducible reports.**
   - Write `metrics.json` with metric name, formula/version, numerator, denominator, value (or null), and definitions. Write a human report with dataset hash, run IDs, N, counts, baseline table, and explicit limitations.
   - Keep raw predictions and evidence available for audit under access controls. Redact credentials and sensitive document content from generally shared reports.
   - State clearly when an evaluation is synthetic-only, small, partial, or executed with mocked infrastructure; never present it as a real-world benchmark.

6. **Verify reproducibility.**
   - Re-running scoring on the same frozen predictions must produce identical metrics. Re-running inference with deterministic settings should record seeds/model versions; if outputs differ, report variance rather than averaging away a failing case.
   - Keep scoring code independent of network/Patram clients so it can be rerun offline.

## Project-Specific Coding Standards

- Use Python 3.11+, type hints, Pydantic models for manifest/prediction/ground-truth/metric records, and `Decimal`/exact fractions for rate computation. Use pandas for aggregation/report tables, not as the source of truth for formulas.
- Keep metric functions pure and accept explicit outcome records/counts. No hidden global dataset paths, no hardcoded metric results, no mutable module-level caches.
- Define metric names once as constants with documented formulas and denominators; reuse them across JSON, reports, tests, and UI contracts.
- Store run artifacts in timestamped/run-ID directories; do not overwrite prior runs. Paths use `pathlib.Path`; timestamps are UTC ISO-8601.
- Do not let evaluation code import prompt builders with ground-truth fields or feed ground truth into pipeline calls. Enforce separation in loaders and tests.
- Mark live-endpoint evaluation tests/suites opt-in via environment configuration; never commit evaluation credentials or real student documents.

## Testing Requirements

Add relevant pytest tests for every evaluation change.

- **Formula tests:** hand-constructed outcome tables covering known numerators/denominators; verify accepted accuracy, coverage, both false-acceptance definitions, review rate, abstention rate, and error rate exactly, including zero accepted items returning null rather than 0/1.
- **Denominator/edge tests:** all-review, all-error, empty dataset behavior (reject empty evaluation unless explicitly testing), single-item datasets, and division boundaries.
- **Manifest tests:** duplicate case IDs rejected, missing/hash-mismatched files rejected, path traversal rejected, run metadata required fields validated.
- **Isolation tests:** a ground-truth sentinel must never appear in requests captured from the inference path; assert scoring joins only by `case_id`.
- **Reproducibility tests:** identical predictions produce identical metrics JSON; rounding affects only display fields; baseline configs are recorded; no metric can be emitted without a stored run/prediction source.
- **Integration tests:** run the harness end-to-end on small deterministic fixtures; tests requiring live Patram must be opt-in and skipped without explicit config. Never write tests that assert invented benchmark values.

## Common Failure Scenarios

- **One item times out:** record `error`, keep it in `N`, and report it in counts; never drop it or rerun only that item and overwrite the run silently.
- **Ground truth accidentally passed to extraction:** fail the isolation test and fix the loader/prompt boundary; do not merely hide the field in output.
- **Denominator zero:** report metric as null/N/A with the zero count; do not coerce to 0% or 100%.
- **Baseline was run on a different dataset or prompt version:** label runs incomparable and rerun on the frozen manifest; do not place results in the same comparison table as equivalent.
- **Partial evaluation requested for debugging:** label `partial`, list excluded case IDs/count, and do not publish it as final metrics.
- **Metric looks surprisingly high:** verify join cardinality, outcome mapping, label schema, and no ground-truth leakage before reporting; never tune labels post hoc to improve numbers.
- **Two documents or fields are marked wrong but classification aggregate hides it:** publish field- and document-level views with counts and evidence so failures are inspectable.

## Prohibitions

- Never fabricate, estimate, copy, or manually edit metrics, predictions, or benchmark claims. Results must come from real execution and stored artifacts.
- Never use ground truth in model inference prompts or tuning feedback during evaluation.
- Never claim state-of-the-art performance or general real-world reliability from synthetic, partial, or mocked runs without explicit scope and evidence.
- Never drop errors, abstentions, reviews, or failed cases from denominators, and never cherry-pick cases or baselines after seeing results.
- Never compare runs on different datasets, manifests, prompts, or configurations without labeling the comparison invalid.
- Never emit a metric without numerator, denominator, and definition/version; never report 0 for an undefined denominator.
- Never overwrite prior run artifacts or present mocked predictions as Patram outputs.
- Never commit real personal academic documents, API keys, or confidential evaluation data.
- Never merge evaluation changes without relevant pytest tests.

# DocTrust Playground workflow specification

This document describes the verified-format BharatGen Playground workflow
artifact in `playground_workflow/workflow.json` for academic marksheet
verification with **Patram 1.5**. It records the schema and execution behavior
that were checked against the production Playground client bundle and builder
page, and it separates those verified format facts from live inference, which
requires an authenticated Playground session and a configured Patram 1.5
endpoint.

## 1. Source of truth and verification boundary

Playground supports client-side workflow import and export:

- The builder page contains a JSON download control (`[data-download]`) and an
  import file input (`[data-import-file]`) accepting `.json` and
  `application/json`.
- Playground's production code parses version-2 workflows with
  `{id, name, blocks, version: 2}` and strips/normalises optional fields.
- Import regenerates the workflow `id`, caps the name at 80 characters, accepts
  1 to 60 blocks, rejects versions newer than 2, rejects duplicate block ids,
  unknown references, and dependency cycles, and topologically orders blocks.
- Client state is held in browser `localStorage` (`studio_workflows` and the
  draft key `patram15.builder.draft`). No server-side workflow upload is needed
  for import.
- The `/vision` route is login-gated; the artifact was initially verified with
  the production JavaScript parser/validator/evaluator functions plus
  unauthenticated UI inspection. An authenticated operator run on the clean
  synthetic fixture was later saved to
  `workflow_result/DocTrust-academic-marksheet-verification.json`; that single
  run is real Patram 1.5 output, not a benchmark.
- `playground_workflow/validation/verify_workflow.py` repeats deterministic
  schema and connection checks locally for the repository CI/test suite.

The production parser accepted `workflow.json` with no import problems, and the
runtime block/connection validator reported no problems when `input_document`
was bound to an uploaded file. The saved live clean-case run is discussed in
section 11; its discovery about `"none"` fact normalisation is incorporated in
the current workflow schema and checks.

## 2. Top-level artifact shape

```json
{
  "id": "doctrust-marksheet-verification",
  "name": "DocTrust academic marksheet verification",
  "blocks": [ ... ],
  "version": 2
}
```

On import Playground replaces `id` with a generated id; the explicit `id` is
kept in the repository artifact for readability. Imported blocks are validated
at run time as well as at import time. In particular, a `document` block needs
an uploaded file, sample, or batch before execution; the artifact intentionally
leaves `sample` and `fileName` as `null`, so the operator attaches a marksheet
in the Playground UI.

Supported normalized block types are `document`, `ask`, `followup`, `parse`,
`extract`, `classify`, `split`, `section`, `check`, `review`, `foreach`, and
`subflow`. `translate` and `digitize` are not available. There is **no**
`decision` block type: decisions are computed as typed `check` facts and then
routed through a human `review` block.

For this artifact the normalized fields are:

- `document`: `id, title, type, expected, verify, onMismatch, sample, fileName, after`
- `parse`: `id, title, type, doc, pages, format, when, after`
- `classify`: `id, title, type, doc, pages, labels, descriptions, when, after`
- `extract`: `id, title, type, doc, pages, fields, [tables], when, after`
- `followup`: `id, title, type, doc, pages, prompt, useEarlier, when, after`
- `check`: `id, title, type, rules, when, after`
- `review`: `id, title, type, instruction, editable, when, after`

`after` is the explicit dependency list. The production dependency logic also
adds implicit dependencies from `doc`, `foreach.source`, and `subflow.bind`.
Every formula block reference must be in the block's ancestor dependency
closure; a check block's later calc rules may reference its own earlier calc
keys as `<checkBlockId>.<key>`.

## 3. Pipeline stages and connections

The workflow is a deterministic left-to-right chain with explicit `after`
links:

| # | Stage | Block id | Type | Key configuration |
|---|---|---|---|---|
| 1 | INPUT | `input_document` | `document` | Expected `academic marksheet`, `verify: true`, `onMismatch: "go"`; operator uploads the file |
| 2 | PARSE | `parse_document` | `parse` | Reads all pages of `input_document`, Markdown (`md`) format |
| 3 | CLASSIFY | `classify_document` | `classify` | Labels `academic_marksheet` and `unrelated_document` with descriptions |
| 4 | EXTRACT | `extract_marksheet` | `extract` | Typed scalar fields plus `subjects` table |
| 5 | VALIDATE | `validate_marksheet` | `check` | Deterministic arithmetic, identity, completeness, and page checks produce flags and calc facts |
| 6 | EVIDENCE CHECK | `extract_evidence` → `evidence_review_notes` → `verify_evidence` | `extract` → `followup` → `check` | Structured page evidence/legibility fields, narrative human-readable check, then evidence flags |
| 7 | DECISION | `decision` | `check` | Computes `abstain_required`, `review_required`, and `decision` facts |
| 8 | HUMAN REVIEW | `human_review` | `review` | Editable terminal human gate; approve, edit, or reject |

All stages intentionally read the original `input_document` (the Playground
document model allows ordinary document-using blocks to point at a document or
split block, not at a parsed block). The `parse` block records a parsed page
representation; typed extraction and evidence reading use Patram 1.5 page-image
inference, not the parsed text layer.

### Document verification behavior

The `document` block asks Patram to verify the expected document description
and records `document_type` and `is_expected` facts. Setting `onMismatch: "go"`
is deliberate: an unexpected document must continue to classification so the
workflow can produce an explicit `ABSTAIN` decision. Setting `onMismatch:
"stop"` would halt before classification and would not expose the decision
enum. The document verification facts do not replace classification or
evidence checks.

## 4. Extraction schema and prompts

`extract_marksheet` reads all supplied pages with Patram 1.5 and requests:

- `student_name` (`str`)
- `student_id` (`str`)
- `institution_name` (`str`)
- `secondary_student_name` (`str`) — only when the name appears a second time
- `secondary_student_id` (`str`) — only when the ID appears a second time
- `total_obtained` (`num`)
- `total_max` (`num`)
- `percentage` (`num`)
- `page_number` (`num`) — highest printed page number visible
- `stated_total_pages` (`num`) — total pages stated on the document
- `declared_total_credits` (`num`) — optional credits total
- `subjects` table with columns `subject_name` (`str`), `max_marks` (`num`),
  `obtained_marks` (`num`), `credits` (`num`)

Every hint explicitly says to preserve printed values and use `null` when a
value is absent/unreadable; the platform extraction prompt states that values
not on the page must be null. The table hint excludes header rows, total rows,
and remarks.

Playground does not provide an arbitrary prompt-override field for `classify`
or `extract`. Instead, it automatically constructs the classification prompt
from `labels` and `descriptions`, and the extraction/table prompts from the
typed fields, columns, and hints. `prompts/extraction.txt` and
`prompts/classification.txt` record the exact schema and policy for manual
review or non-Playground invocation; they never contain fixture answers or
ground truth.

## 5. Validation stage (`validate_marksheet`)

Check rules use the normalized fields `id, field, op, value, value2, other,
severity, calc, key, label`. For a calc rule the formula result is stored in the
check block's facts under `key`, and `op`/`value` turn it into a finding. All
validation failures use `severity: "flag"` so they produce the Playground
`refer` status and require human review rather than silently approving.

Rules compute 0 when a condition passes and 1 when it fails:

| Calc key | Checks |
|---|---|
| `required_identity_missing` | Student name, student ID, and institution name are present |
| `required_totals_missing` | `total_obtained`, `total_max`, and `percentage` are present |
| `total_obtained_within_max` | Totals are non-negative and obtained does not exceed maximum |
| `subject_rows_missing` | At least one subject row is present |
| `subject_columns_incomplete` | Every row has subject name, max marks, and obtained marks |
| `subject_marks_invalid` | Every subject mark is non-negative and obtained ≤ max |
| `subject_obtained_total_mismatch` | Sum of subject obtained marks equals declared total obtained |
| `subject_max_total_mismatch` | Sum of subject maximum marks equals declared total maximum |
| `percentage_mismatch` | Percentage is in 0–100 and matches declared totals within rounding |
| `page_incomplete` | Printed page number and stated total pages exist and agree |
| `secondary_name_conflict` | Secondary name, when present, agrees with primary name |
| `secondary_id_conflict` | Secondary ID, when present, agrees with primary ID |
| `credits_total_mismatch` | Declared total credits, when present, equals subject credits sum |
| `validation_violation` | Sum of all validation flags, exposed for the decision stage |

Formulas use only supported Playground formula functions (`count`, `sum`,
`abs`, `round`, `howmany`, `if`) and supported field references. Values are
never corrected or rewritten by the check block; findings and facts record the
condition result.

## 6. Evidence verification stage and its limits

Playground extraction facts contain typed values but **no built-in per-field
bounding boxes, page references, or confidence values**. To keep evidence
verification explicit and separate from arithmetic validation, the workflow
uses three blocks:

1. `extract_evidence` (`extract`): requests visible evidence strings
   (`evidence_*`, formatted as `page N: "visible text"`), document legibility
   (`clear`/`low`/`unreadable`), conflicting-evidence findings, and
   difficult-to-read fields. The platform extraction prompt instructs the model
   to use `null` for values not on the page; the field hints explain that
   legibility/flags are assessments of the supplied page images.
2. `evidence_review_notes` (`followup`, `useEarlier: true`): asks Patram to
   compare the page images against the extracted JSON and state page numbers,
   quotes, missing/uncertain/contradictory values, and legibility in plain
   structured text. Follow-up answers do **not** become arbitrary machine
   facts in Playground; this narrative supports the human reviewer and is not
   used by the check formulas.
3. `verify_evidence` (`check`): computes 0/1 flags for unreadable legibility,
   non-clear legibility, missing `"page"` evidence strings for each required
   field/table/credits, reported conflicts, and reported low-confidence fields.
   `legibility_unreadable` is used by the decision block to abstain; the
   aggregate `evidence_violation` routes non-clear or missing evidence to
   review.

The follow-up prompt is stored in `workflow.json`; the equivalent complete
policy and field schema are in `prompts/evidence_verification.txt`. A model's
own confidence score is never accepted as proof: evidence must include a page
reference and visible supporting text, and human review remains mandatory.

### Playground extraction normalisation of clear-state strings

Playground normalises extracted string facts before storing them. Its
normalisation treats blank values and the literal tokens `null`, `none`,
`n/a`, `na`, `nil`, `-`, and `--` as `null`. Consequently, asking Patram to
answer `"none"` for "no conflict" or "no uncertain fields" causes the stored
fact to be `null`, which the evidence checks correctly treat as missing
evidence and route to review. The workflow therefore asks for non-null phrases:

- `evidence_conflicts`: reply exactly `no conflict found` when clear; the
  check accepts a value containing `no conflict` or `no contradict`.
- `low_confidence_fields`: reply exactly `no uncertain fields` when clear; the
  check accepts a value containing `no uncertain` or `no low`.

The check formulas deliberately do not accept the literal `"none"` string; a
`null`/missing value must continue to produce a review flag rather than being
silently treated as clear.

Known limitations of this Playground representation:

- Derived legibility/confidence-like assessments are requested through typed
  extraction hints, not a separate vision-confidence channel. If Patram returns
  `null` for such an assessment, the evidence check flags non-clear/missing
  evidence and routes to human review rather than accepting.
- There is no structured bbox/confidence sidecar in native Playground facts.
  The standalone Python validator supports an optional evidence sidecar with
  per-field status, readability, confidence, page number, quote, optional
  `bounding_box`, and observed `value`, and it flags low confidence even when a
  quote is present.
- Follow-up narrative is shown to the reviewer, not parsed into facts.

## 7. Decision stage

The `decision` check block computes two helper facts from earlier facts and
then the exact decision enum:

```text
abstain_required =
  if(classify_document.label == "academic_marksheet",
     if(verify_evidence.legibility_unreadable == 0,
        if(howmany(count(extract_marksheet.student_name) > 0,
                   count(extract_marksheet.student_id) > 0) == 0, 1, 0),
        1),
     1)

review_required =
  if(decision.abstain_required == 1, 0,
     if(validate_marksheet.validation_violation
        + verify_evidence.evidence_violation > 0, 1, 0))

decision =
  if(decision.abstain_required == 1, "ABSTAIN",
     if(decision.review_required == 1, "SEND_FOR_REVIEW", "ACCEPT"))
```

The final rule compares `decision == "ACCEPT"` with `severity: "flag"`. The
computed fact `decision.decision` is always one of the exact required strings
`ACCEPT`, `SEND_FOR_REVIEW`, or `ABSTAIN`; the rule outcome is `refer` unless
it is `ACCEPT`, so non-accepted cases cannot pass silently. `ABSTAIN` takes
precedence over `SEND_FOR_REVIEW`; an unrelated/unreadable marksheet is not
reported as accepted or merely mismatched.

## 8. Human review stage

`human_review` is a terminal `review` block with `editable: true`. It instructs
the reviewer to inspect page images, extracted values, validation findings,
evidence findings, and the evidence narrative, and to approve only when the
visible evidence supports an `ACCEPT` decision. Editing fields reruns
dependent checks; rejecting/stopping prevents silent approval. The block has no
`ports` configuration, so a rejection stops the workflow as documented by the
Playground review semantics. Review blocks cannot be placed inside `foreach`.

## 9. Deterministic Python validator

`validation/validation.py` is standalone, pure Python/Pydantic v2, and makes no
network or model calls. It is used for local unit tests and evaluation of
recorded facts; it is not a substitute for Patram visual reading.

Key contracts:

- `ValidationPolicy` is immutable and versioned
  (`doctrust-marksheet-policy-v1`). It lists required identity/total/page
  fields, expected/abstention labels, `percentage_precision=2`,
  `percentage_tolerance=0.01`, `min_confidence=0.85`, evidence requirement,
  page-count requirement, core-identity abstention, and optional credits check.
- `validate_marksheet(observation, policy=None)` accepts a mapping with
  `classification`, `extraction`, optional `pages.page_count`, and optional
  `evidence` (`document.legibility`, `fields`), or facts via
  `observation_from_workflow_facts(...)`.
- Numeric values are parsed to `Decimal`; arithmetic and percentage rounding
  use `Decimal` and `ROUND_HALF_UP`. Non-numeric values are rejected, never
  coerced or corrected. Negative values and obtained > max are failures.
- Results contain immutable `ValidationFinding` entries with rule id, category,
  outcome (`pass`/`fail`/`needs_review`), reason code, field names, inputs, and
  evidence references; `ValidationResult` contains the exact decision,
  decision reasons, field statuses, and computed values.
- Decision aggregation: an abstention failure (unrelated document, unreadable
  document, or no readable core identity) produces `ABSTAIN`; any other
  non-pass finding produces `SEND_FOR_REVIEW`; only all-pass produces `ACCEPT`.
- Required evidence covers required identity fields, totals, page fields,
  secondary identity when present, subject rows, and optional declared credits.
  Missing records/quotes/page references, non-clear readability, uncertain or
  conflicting status, invalid/low confidence, and contradictory observed values
  all require review. Confidence alone cannot satisfy evidence.

The Playground check block and the Python validator implement the same policy
concepts independently; drift is caught by tests that run the ten synthetic
recorded cases through Python and by the production-JS computed-decision check
performed for this artifact.

## 10. Synthetic fixtures and ground truth isolation

`scripts/generate_synthetic_marksheets.py` deterministically generates ten
one-page synthetic PDFs with fictional data into `sample_input/` under opaque
names `marksheet_01.pdf` through `marksheet_10.pdf`. Expected metadata,
extraction/evidence fixtures, reason codes, and scenario names are stored only
in `sample_expected_output/ground_truth.json` and are never embedded in PDF
text, PDF metadata, prompts, or `workflow.json`.

The generator uses ReportLab for clean text receipts/marksheets and Pillow
rasterisation for blurred, skewed, and difficult-to-read variants. Generation
is byte-for-byte repeatable (`invariant=1` and fixed pixel data); tests compare
regenerated bytes against committed fixtures.

The ground truth isolates these scenarios: clean, blurred, skewed, missing
student ID, incorrect subject total, incorrect percentage, conflicting student
identity, missing page, unrelated document, and difficult-to-read marks. The
expected decision mapping is documented in `README.md` and asserted by tests.
Never upload `ground_truth.json` to Playground or paste its contents into a
prompt.

## 11. Verification performed and commands

Local checks:

```bash
python -m py_compile playground_workflow/validation/validation.py \
  playground_workflow/validation/verify_workflow.py \
  scripts/generate_synthetic_marksheets.py
python -m json.tool playground_workflow/workflow.json > /dev/null
python playground_workflow/validation/verify_workflow.py
pytest
```

`verify_workflow.py` checks exact normalized block fields, supported block
types, rule schema/ops/functions, references, ancestor dependency closure,
same-block calc ordering, exact stage sequence/ids, decision enum literals, and
the export version.

Production bundle checks performed outside the repository (the bundle is not
committed here) used Playwright with the local Chrome executable and the
production JavaScript module:

1. Imported `workflow.json` with the production parser; import problems were
   empty.
2. Ran the production runtime block/connection validator with
   `input_document` bound to an uploaded file; runtime problems were empty.
3. Fed the ten recorded ground-truth fact sets to the production check
   evaluator; all ten computed the expected `decision.decision` values.

Those ten recorded fact sets are **synthetic validation/formula checks**, not
live Patram 1.5 inference outputs.

### Saved operator Playground run

The operator ran the workflow on the clean synthetic fixture (`marksheet_01`)
in an authenticated BharatGen Playground session and saved the result as
`workflow_result/DocTrust-academic-marksheet-verification.json`. Findings from
that real run:

- All document, parse, classification, extraction, and validation stages ran
  with Patram 1.5 and returned status `done` with no errors.
- Classification was `academic_marksheet`.
- The live `extract_marksheet` facts matched the clean ground-truth extraction
  exactly, including all four subject rows and totals.
- Every deterministic validation calc fact was `0` (`validation_violation: 0`).
- Evidence quotes and `document_legibility: "clear"` were present and correct.
- The extraction text contained `"evidence_conflicts": "none"` and
  `"low_confidence_fields": "none"`, but Playground's extraction normaliser
  stored both facts as `null`. The pre-fix check formulas therefore flagged
  `evidence_conflicts_found: 1`, `low_confidence_reported: 1`,
  `evidence_violation: 2`, and computed `decision: "SEND_FOR_REVIEW"`.
- The operator approved the `human_review` block (`approved: true`,
  `outcome: "approve"`).

The workflow and prompt files have been updated to use the non-null clear-state
phrases described in section 6, and regression tests assert that these phrases
are used and that `"none"` is not accepted by the formulas. The saved result
predates this fix; a fresh live run of the clean fixture is required to verify
that its computed decision becomes `ACCEPT`. This single result does not
establish live accuracy, latency, or review rates across the ten cases.

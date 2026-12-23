# DocTrust Playground workflow

This directory contains the verified-format BharatGen Playground workflow for
academic marksheet verification using **Patram 1.5** for all visual document
reading. It includes the importable workflow JSON, prompt policies,
deterministic validation logic, ten synthetic marksheet PDFs with isolated
ground truth, and schema/connection verifiers and tests.

**Important boundary:** the expected decisions below come from deterministic
Python validation and production-JavaScript formula/check evaluation over
synthetic recorded observations, not from a benchmark of live Patram 1.5
accuracy. One operator-run Playground result for the clean synthetic fixture is
saved under `workflow_result/`. It confirmed live Patram extraction matched the
clean fixture observation and exposed a Playground extraction-normalisation
detail (the literal string `"none"` becomes a `null` fact), which has been
fixed in the evidence hints/checks. The saved result predates that fix and is
not a claim of broad live accuracy or benchmark results.

## Contents

```text
playground_workflow/
├── README.md                         # This overview
├── workflow_spec.md                  # Verified schema, formulas, limitations
├── workflow.json                     # Importable Playground workflow (version 2)
├── manual_import_guide.md            # Login, import, upload, run, review steps
├── prompts/
│   ├── classification.txt            # Classification prompt policy
│   ├── extraction.txt                # Typed extraction/table prompt schema
│   └── evidence_verification.txt     # Evidence extraction/follow-up policy
├── validation/
│   ├── validation.py                 # Deterministic Python/Decimal validator
│   └── verify_workflow.py            # Static schema/connection verifier
├── sample_input/
│   └── marksheet_01.pdf … marksheet_10.pdf   # Synthetic documents
├── sample_expected_output/
│   ├── ground_truth.json             # Isolated expectations (never model input)
│   └── README.md
└── workflow_result/
    └── DocTrust-academic-marksheet-verification.json  # One saved operator Playground run
```

## Workflow stages

The workflow uses the exact block types and normalized fields accepted by the
Playground version-2 workflow parser:

1. **INPUT** — `input_document` (`document`): expects an academic marksheet;
   `onMismatch: "go"` allows mismatches to reach classification and abstain.
2. **PARSE** — `parse_document` (`parse`): reads all supplied pages in Markdown
   format.
3. **CLASSIFY** — `classify_document` (`classify`): chooses
   `academic_marksheet`, `unrelated_document`, or `other`.
4. **EXTRACT** — `extract_marksheet` (`extract`): typed identity, totals,
   percentage, page marker, credits, and `subjects` table fields with null for
   unseen/unreadable values.
5. **VALIDATE** — `validate_marksheet` (`check`): deterministic arithmetic,
   identity, subject completeness, percentage, credits, and page checks;
   failures are `flag` severity so they route to human review.
6. **EVIDENCE CHECK** — `extract_evidence` (`extract`) →
   `evidence_review_notes` (`followup`) → `verify_evidence` (`check`): page
   quotes, legibility, missing/uncertain/conflicting evidence, and a narrative
   verification note for the reviewer. Model confidence alone is not proof.
7. **DECISION** — `decision` (`check`): computes exact facts
   `decision.decision` ∈ `{ACCEPT, SEND_FOR_REVIEW, ABSTAIN}` from
   `abstain_required` and `review_required`.
8. **HUMAN REVIEW** — `human_review` (`review`, editable): approves, edits, or
   rejects/stops; uncertain values are never silently approved.

Playground has no `decision` block type. The exact decision enum is computed by
the final check block and exposed in its facts; the review block is the human
gate. See `workflow_spec.md` for exact block fields, formula language,
dependency rules, and evidence-layer limitations.

## Decision semantics

- `ACCEPT`: academic marksheet, legible, required identity present, all
  deterministic validation checks pass, and all evidence checks pass.
- `SEND_FOR_REVIEW`: readable marksheet with a validation mismatch, missing or
  incomplete field/subject/page record, conflicting identity, or missing,
  low-confidence, uncertain, non-clear, or contradictory evidence.
- `ABSTAIN`: unrelated/non-marksheet classification, unreadable document
  legibility, or no readable core student identity.

The Python validator and the Playground check block make these decisions
independently from the same recorded observations. The Python validator uses
`Decimal` arithmetic and an immutable versioned policy
(`doctrust-marksheet-policy-v1`) and never corrects a value.

## Synthetic test fixtures

Ten one-page fictional PDFs are under `sample_input/` with opaque filenames.
Expected scenario metadata, extraction/evidence observations, reason codes, and
expected decisions live only in
`sample_expected_output/ground_truth.json`. The PDFs never contain expected
labels, decisions, or ground-truth markers, and the prompt files never contain
fixture answers.

| Case | Scenario | Expected decision |
|---|---|---|
| `case_01` | clean | `ACCEPT` |
| `case_02` | blurred | `ABSTAIN` |
| `case_03` | skewed | `ACCEPT` |
| `case_04` | missing student ID | `SEND_FOR_REVIEW` |
| `case_05` | incorrect subject total | `SEND_FOR_REVIEW` |
| `case_06` | incorrect percentage | `SEND_FOR_REVIEW` |
| `case_07` | conflicting student identity | `SEND_FOR_REVIEW` |
| `case_08` | missing page | `SEND_FOR_REVIEW` |
| `case_09` | unrelated document | `ABSTAIN` |
| `case_10` | difficult-to-read marks | `SEND_FOR_REVIEW` |

The mapping is for human evaluation only. Do not upload `ground_truth.json` to
Playground or paste its contents into prompts or model inputs. Regenerate the
fixtures deterministically with:

```bash
python scripts/generate_synthetic_marksheets.py
```

`scripts/generate_synthetic_marksheets.py` builds text-native marksheets for
the clean variants and rasterised blurred/skewed/partially obscured variants
for the visual corruption cases. Regeneration is byte-for-byte repeatable and
tested.

## Running and verifying locally

From the repository root, with the project virtual environment active:

```bash
python -m py_compile playground_workflow/validation/validation.py \
  playground_workflow/validation/verify_workflow.py \
  scripts/generate_synthetic_marksheets.py
python -m json.tool playground_workflow/workflow.json > /dev/null
python playground_workflow/validation/verify_workflow.py
pytest
```

`verify_workflow.py` checks the exact normalized schema, supported block and
check-rule fields, block/document/ancestor connections, formula functions and
field references, calc-key ordering, pipeline stage sequence, version, and
decision enum literals. The pytest suite covers validation rules, sync of
fixtures and ground truth, determinism, prompt/ground-truth isolation, and the
ten synthetic expected decisions.

## Importing into Playground

Follow `manual_import_guide.md`. In short:

1. Sign in and open the authenticated Playground builder (`/vision`).
2. Import `workflow.json` through the JSON file input or paste it into the
   builder's import/Share JSON control. Import regenerates the workflow id.
3. Attach one synthetic PDF in the `input_document` block (the artifact leaves
   `sample`/`fileName` null so the operator chooses the file).
4. Run the workflow so Patram 1.5 performs page-image reading, then inspect the
   `decision` check facts and complete the `human_review` block.
5. Optionally use Download JSON to inspect the re-exported normalized format.

Never put fixture answers, expected labels, or ground-truth JSON into document
uploads, extraction hints, follow-up prompts, or retry feedback.

## Connecting a real Patram 1.5 server

The Playground workflow artifact contains no credentials and no hardcoded
endpoint. The authenticated BharatGen Playground uses its configured Patram 1.5
vision endpoint server-side for page-image reading. For DocTrust's own
OpenAI-compatible vLLM integration, configure the deployment locally from
`.env.example` (never commit `.env` or real keys):

- `PATRAM_BASE_URL`: OpenAI-compatible vLLM base URL ending in `/v1`
- `PATRAM_API_KEY`: local secret value
- `PATRAM_MODEL`: deployed Patram 1.5 model identifier
- `PATRAM_TIMEOUT_SECONDS`, `PATRAM_MAX_RETRIES`, `PATRAM_PAGE_RENDER_DPI`:
  inference request controls

Do not substitute PDF text extraction, another OCR path, or a different model
for Patram visual page reading. This directory's validator makes no network
calls; live workflow execution must be run and judged in the authenticated
Playground/Patram environment. No live Patram success or live metrics are
claimed here.

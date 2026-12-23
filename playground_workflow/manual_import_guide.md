# Manual Playground import and run guide

This guide explains how to import and run
`playground_workflow/workflow.json` in the authenticated BharatGen Playground
with Patram 1.5. It does not include credentials. The Playground builder is
login-gated: an unauthenticated request to `/vision` redirects to
`/login?next=%2Fvision`, so sign in with an authorised account first.

## 1. Open the authenticated Playground

1. Sign in to the BharatGen Playground in your browser.
2. Open the Vision/Playground builder at `/vision`.

The builder stores workflows and drafts in browser storage (`studio_workflows`
and `patram15.builder.draft`). Import is client-side JSON processing; no
secrets or API keys are present in `workflow.json`.

## 2. Import `workflow.json`

Choose either supported import path:

### Option A — Import the JSON file

1. Locate the builder's **Import** control. Its file input accepts `.json` and
   `application/json`.
2. Select:

   ```text
   playground_workflow/workflow.json
   ```

3. Wait for the builder to show the imported workflow. Playground validates the
   JSON, ignores the file's `id` and generates a new workflow id, and should
   display the imported name **DocTrust academic marksheet verification** with
   ten blocks.

### Option B — Use the Share/JSON control

If you prefer not to use the file picker, or want to copy a workflow out:

1. Use the builder's **Share** view and **Copy as JSON** to obtain the current
   workflow object.
2. Paste the contents of `playground_workflow/workflow.json` into the JSON
   import/open control (or use the file picker as in Option A).
3. Open the resulting workflow. The expected imported block order is:

   ```text
   input_document (document)
   parse_document (parse)
   classify_document (classify)
   extract_marksheet (extract)
   validate_marksheet (check)
   extract_evidence (extract)
   evidence_review_notes (followup)
   verify_evidence (check)
   decision (check)
   human_review (review)
   ```

If import is rejected, check that the whole file was pasted (not a partial
object), `version` is `2`, and no block was edited into an unsupported type or
duplicate id. The workflow has 10 blocks, below the 60-block Playground limit.

## 3. Verify the imported blocks

Before running:

- `input_document` should expect **academic marksheet**, have verification
  enabled, and have **on mismatch: go**. Do not change this to `stop`: allowing
  the workflow to continue lets classification produce an explicit `ABSTAIN`
  decision for unrelated documents.
- `classify_document` should have two labels: `academic_marksheet` and
  `unrelated_document`, each with its description.
- `extract_marksheet` should show the typed fields and the `subjects` table
  columns from `workflow.json`.
- `validate_marksheet` should show the deterministic check rules, including
  required identity, totals, subject sums, percentage, pages, identity
  conflicts, credits, and the aggregate `validation_violation` rule.
- `extract_evidence` should show the evidence quote, legibility, conflict, and
  low-confidence fields.
- `evidence_review_notes` should have **use earlier results** enabled and the
  evidence verification follow-up prompt.
- `verify_evidence` should show the evidence flags and `evidence_violation`.
- `decision` should show `abstain_required`, `review_required`, and the
  `decision` calc rule with the exact strings `ACCEPT`, `SEND_FOR_REVIEW`, and
  `ABSTAIN`.
- `human_review` should be the terminal editable review block.

The artifact intentionally has `sample: null` and `fileName: null` on the
document block. Playground requires a document sample/file/batch at execution
time, so attach a marksheet yourself in the next step.

## 4. Attach a synthetic marksheet

1. Select `input_document` in the builder/run view.
2. Upload **one** PDF from `playground_workflow/sample_input/`, for example
   `marksheet_01.pdf`.
3. Confirm the page preview renders and the document type is a single PDF.

Upload the PDF only. Never upload `sample_expected_output/ground_truth.json`,
paste expected decisions, or add answer hints to prompts/hints/retry feedback.
Ground truth is for human comparison after the run.

For a full check of the workflow, run each of `marksheet_01.pdf` through
`marksheet_10.pdf` one at a time and record the results separately. Do not feed
all ten as one document unless you deliberately want a single batch-level
observation; the workflow is designed for one marksheet per run.

## 5. Run with Patram 1.5

1. Ensure the Playground workspace is configured with its Patram 1.5
   OpenAI-compatible vision endpoint. Playground page reading must use Patram
   1.5 rendered-page inference; do not switch to PDF text extraction, another
   OCR path, or another model.
2. Run the workflow.
3. Follow the stages as they execute. Patram reads rendered page images for
   document verification, classification, extraction, evidence extraction, and
   the evidence follow-up. Check blocks are deterministic and do not call a
   language model.
4. Open the result/facts for the `decision` check block. The fact
   `decision.decision` must be exactly one of:

   - `ACCEPT`
   - `SEND_FOR_REVIEW`
   - `ABSTAIN`

   Also inspect `decision.abstain_required`,
   `decision.review_required`, `validate_marksheet.validation_violation`,
   `verify_evidence.evidence_violation`, and the individual rule findings.
   Check oversight displays platform outcomes `approve`, `refer`, and `reject`;
   only `ACCEPT` should result in `approve` in the final decision block, while
   validation/evidence problems use `flag` so they show as `refer` and require
   review.

5. **If the workflow pauses at `human_review`:** this is expected. Inspect the
   page preview, extracted values, validation findings, evidence quotes, and
   evidence review notes. Approve only when visible evidence supports an
   `ACCEPT` decision and there are no unresolved flags. Edit only to correct a
   clear transcription mistake, allowing dependent checks to rerun. Reject or
   stop if any value is missing, uncertain, contradictory, unreadable, or
   unsupported. Editing/review must never invent a missing value.

6. Optionally export the finished workflow with **Download JSON** to inspect the
   normalized schema or compare it with the committed artifact. Export is
   client-side and uses the same version-2 workflow shape.

## 6. Compare with the isolated expectations

After recording results, compare them by case id against
`sample_expected_output/ground_truth.json` and the summary table in `README.md`.
Keep the comparison manual or in a separate evaluation harness; never expose
the expectation file to Patram prompts or uploaded documents.

The expected decisions are synthetic validation expectations:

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

Synthetic expected decisions are not evidence of live model accuracy. Report
live run results separately and retain the actual run artifacts before making
any accuracy, coverage, or review-rate claim.

## 7. Connecting the real Patram 1.5 vLLM server (self-hosted path)

The Playground-hosted builder uses its server-side Patram 1.5 vision endpoint.
If you are running DocTrust's own backend or a self-hosted Playground against a
local OpenAI-compatible vLLM server:

1. Copy `.env.example` to `.env` locally (never commit `.env`, keys, or real
   documents).
2. Set at least:

   ```dotenv
   PATRAM_BASE_URL=http://localhost:8000/v1
   PATRAM_API_KEY=your-local-secret
   PATRAM_MODEL=patram-1.5
   PATRAM_TIMEOUT_SECONDS=120
   PATRAM_MAX_RETRIES=2
   PATRAM_PAGE_RENDER_DPI=200
   ```

   Use the actual host, key, and deployed model name for your server. Do not
   hardcode credentials in workflow JSON, prompts, or source files.
3. Ensure the backend renders PDF pages to images (for example with PyMuPDF at
   the configured DPI) and sends those page images to the Patram 1.5
   OpenAI-compatible chat-completions endpoint with schema-constrained
   extraction fields. Do not send PDF text layers or use another OCR/model path
   as a shortcut.
4. If your Playground deployment proxies to a custom inference server, configure
   that server/proxy through its deployment environment rather than embedding
   endpoint URLs or tokens in the browser workflow. The workflow artifact itself
   contains neither.
5. Verify connectivity with a small, non-sensitive test document first and log
   only non-sensitive metadata (do not log credentials or uploaded document
   contents). A failure to authenticate or connect is an infrastructure error;
   it must not be silently converted into `ACCEPT` or into a fabricated
   extraction.

One operator-run Playground result for the clean synthetic fixture is saved at
`playground_workflow/workflow_result/DocTrust-academic-marksheet-verification.json`.
It contains real Patram 1.5 output for that single run and is not a benchmark.
The repository's local tests verify deterministic validation, schema/connection
checks, fixture isolation, and synthetic expected decisions; live results for
the other nine cases should be recorded separately before making any accuracy
or review-rate claim.

## 8. Troubleshooting

- **Redirected to `/login`:** sign in first; the Playground is login-gated.
- **Import rejected:** validate the file is complete JSON with `version: 2`,
  1–60 blocks, unique ids, supported block types, and no unknown references or
  cycles. Run `python playground_workflow/validation/verify_workflow.py`.
- **Run will not start:** attach a PDF to `input_document`; imported artifacts
  leave sample/file blank for the operator.
- **Workflow waits at the end:** `human_review` is a human gate. Approve, edit,
  or reject/stop explicitly; do not bypass it.
- **Blurred case not `ABSTAIN`:** inspect `extract_evidence.document_legibility`
  and `verify_evidence.legibility_unreadable`; if legibility is returned as
  `null` or `low`, the evidence check routes to `SEND_FOR_REVIEW` rather than
  silently accepting. Treat that as a conservative review result and inspect
  the page manually.
- **Unrelated document:** classification should be `unrelated_document`; if
  Patram returns `other`, `decision.decision` still becomes `ABSTAIN` because
  the classification is not `academic_marksheet`. Review the classification
  reason if this occurs.
- **Clean case flagged for conflicts/low confidence:** check the saved
  `extract_evidence.facts`. If the model wrote literal `none`, Playground
  normalises it to `null` and the workflow conservatively reviews the case.
  Re-import the current workflow, whose hints ask for `no conflict found` and
  `no uncertain fields`, and rerun; do not remove the evidence flags or edit
  facts to force acceptance.

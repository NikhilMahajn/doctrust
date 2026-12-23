# Isolated synthetic expectations

`ground_truth.json` is the isolated expectation file for the ten synthetic
marksheet fixtures in `../sample_input/`. It is intended only for human
comparison, local tests, and future evaluation harnesses.

Do **not** upload this file to Playground, paste it into prompts or extraction
hints, attach it to a document run, or include it in retry feedback. The model
must read only rendered page images from the uploaded PDF.

The file contains:

- `schema_version` and a description of the isolation rule
- one entry per case with opaque `case_id` (`case_01` … `case_10`) and
  `scenario`
- `input_file` pointing to the corresponding PDF under `../sample_input/`
- `expected_decision`: exactly `ACCEPT`, `SEND_FOR_REVIEW`, or `ABSTAIN`
- `expected_reason_codes`: deterministic validator reason codes that must be
  present (used as a subset check; some cases have additional findings)
- synthetic `classification`, `page_count`, `extraction`, and `evidence`
  observations used for deterministic validation checks

These observations were authored as synthetic validation/formula fixtures. They
are **not** outputs from a live Patram 1.5 inference run. No live accuracy,
coverage, review-rate, or latency metric is implied. Live results must be
recorded separately after running the workflow against a configured Patram 1.5
endpoint.

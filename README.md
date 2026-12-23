# DocTrust

DocTrust is an academic document verification system built around **Patram 1.5** for visual document understanding. This repository contains the Python project scaffold, version CLI, data contracts, and a verified-format BharatGen Playground workflow for academic marksheet verification with deterministic validation, evidence checks, synthetic fixtures, and tests. A live Patram 1.5 inference client has not yet been wired into the CLI/application; the Playground workflow is importable and its schema/formula behavior has been verified locally, but no live Patram inference results are claimed.

## Requirements

- Python 3.11 or newer
- Access to a Patram 1.5 OpenAI-compatible vLLM endpoint (for future extraction work)

## Project Structure

```text
doctrust/
├── src/doctrust/       # Installable Python package
├── tests/              # Pytest test suite
├── scripts/            # Project utility scripts
├── data/               # Local input data (ignored except .gitkeep)
├── evaluation/         # Evaluation datasets, runs, and reports
├── demo/               # Demo assets and scripts
├── docs/               # Project documentation
├── .opencode/skills/   # Project-specific agent skills
├── playground_workflow/ # Verified Playground workflow, prompts, validator, synthetic fixtures
├── scripts/            # Synthetic fixture generator and utilities
├── .env.example        # Environment configuration placeholders
├── AGENTS.md           # Permanent project rules
└── pyproject.toml      # Packaging, dependencies, and pytest config
```

## Installation

Create and activate a virtual environment, then install DocTrust in editable mode with development dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Alternatively, with `uv`:

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

Copy the environment template and replace placeholders locally:

```bash
cp .env.example .env
```

Never commit `.env` or real API keys.

## Running the CLI

Print the installed DocTrust version:

```bash
doctrust
doctrust --version
python -m doctrust
```

All three forms print `DocTrust 0.1.0` for the initial scaffold.

## Playground Workflow

The academic marksheet workflow and its supporting materials live under
`playground_workflow/`:

- `workflow.json` — importable BharatGen Playground workflow (version 2)
- `workflow_spec.md` — verified schema, block graph, formulas, and limitations
- `manual_import_guide.md` — login/import/upload/run/review instructions
- `prompts/` — Patram 1.5 classification, extraction, and evidence policies
- `validation/validation.py` — deterministic Python/`Decimal` validation
- `validation/verify_workflow.py` — static schema/connection verifier
- `sample_input/` — ten synthetic PDFs with opaque filenames
- `sample_expected_output/ground_truth.json` — isolated expectations (never model input)

Start with `playground_workflow/README.md`. The workflow requires a Patram 1.5
endpoint and does not claim live inference results; see the manual import guide
for connecting the authenticated Playground or a self-hosted Patram server.

## Running Tests

```bash
pytest
```

Pytest is configured in `pyproject.toml` with `tests/` as the test path and strict marker handling. Future live-endpoint tests should use the `integration` marker and be skipped unless explicitly configured. The current suite includes deterministic validation tests, workflow schema/connection tests, synthetic fixture isolation/determinism tests, and model-contract/CLI tests.

## Environment Variables

| Variable | Purpose |
|---|---|
| `PATRAM_BASE_URL` | Patram 1.5 OpenAI-compatible endpoint base URL |
| `PATRAM_API_KEY` | Patram endpoint API key |
| `PATRAM_MODEL` | Deployed Patram model identifier |
| `PATRAM_TIMEOUT_SECONDS` | Request timeout in seconds |
| `PATRAM_MAX_RETRIES` | Maximum transient retry attempts |
| `PATRAM_PAGE_RENDER_DPI` | Page rasterization DPI for visual reading |
| `DOCTRUST_ENV` | Runtime environment label |
| `DOCTRUST_MAX_UPLOAD_MB` | Maximum uploaded PDF size |

## Project Rules

See `AGENTS.md` for permanent project constraints. In particular, Patram 1.5 must perform all document reading, ground truth must stay separate from model inputs, and arithmetic checks must use deterministic Python rules.

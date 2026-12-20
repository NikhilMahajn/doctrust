# DocTrust Agent Rules

These rules are permanent project constraints and apply to every change in this repository. Read the relevant skill in `.opencode/skills/<skill-id>/SKILL.md` before changing a subsystem.

## Non-Negotiable Rules

1. **Patram 1.5 must perform all document reading.** Use the configured official Patram 1.5 OpenAI-compatible vLLM endpoint with rendered page images for document understanding.
2. **Never use DeepSeek as the document extraction model.** DeepSeek is only a coding assistant.
3. **Never use PDF text extraction as a substitute for Patram's visual reading.** Do not bypass page-image inference with PDF text layers, regex parsing, or another OCR path in the extraction pipeline.
4. **Keep ground truth separate from model inputs.** Never place ground truth, expected labels, or answer hints in inference prompts, retry feedback, or document fixtures sent to the model.
5. **Use deterministic Python rules for arithmetic checks.** Marks, totals, percentages, credits, and similar calculations must use deterministic Python logic (prefer `Decimal`), not language-model judgment.
6. **Write tests for all important business logic.** Every behavior change must include relevant pytest tests and pass the suite.
7. **Never hardcode API keys.** Load credentials from environment variables or a secret store; never commit `.env`, keys, or real documents.
8. **Do not invent missing document values.** Distinguish missing, unreadable, and conflicting information, preserve page evidence, and never silently approve uncertain values.

## Working Agreements

- Keep runtime configuration documented in `.env.example` with placeholder values only.
- Do not claim metrics or benchmark results unless they come from real stored executions.
- Protect uploaded documents and credentials; avoid logging sensitive content.

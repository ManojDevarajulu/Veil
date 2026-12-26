# Security Policy

Veil is designed for local-first PHI/PII de-identification and reversible restoration.

## Data handling guarantees

- **Zero egress in browser preview (`VITE_DEMO_MODE=true`):** the GitHub Pages build performs zero network requests (enforced at build time by `frontend/plugins/hardenBundle.ts`).
- **In-memory restoration maps:** `token_map` values produced by `veil_redact` and the browser **Restore AI reply** panel stay strictly in process/browser memory. Veil never writes raw identifiers or `token_map` entries to disk, `localStorage`, or logs.
- **Fail-closed MCP behavior:** if a detector raises an exception during `veil_redact`, the tool returns an error without passing raw input text through. With `strict_review: true`, `veil_redact` also blocks returning `redacted_text` whenever ambiguous spans (`needs_review_count > 0`) are present.
- **PHI-free audit output:** `veil_audit` returns only a SHA-256 digest of the input text, character count, and finding counts by category.

## Important limitations

- Veil is an engineering tool, not a HIPAA certification, BAA, or legal compliance guarantee.
- Always run a human review step on clinical notes before sending text to any external model provider.
- The browser preview uses pattern rules only; the local Python app supports combining rules with an optional clinical NER model.

## Reporting a vulnerability

Please open a private security advisory on GitHub (`Security` → `Report a vulnerability`) or contact the repository maintainer directly. Do not include real PHI in any issue or reproduction.

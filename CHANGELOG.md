# Changelog

## 0.1.0a7 — 2026-12-19 · Alpha

- Preserve deterministic merge ordering and reject overlapping input roots.
- Add a separate optional enum-only advisory CLI, vendor-neutral adapter interface and deterministic fallback.
- Add an explicitly opted-in NVIDIA Nemotron Decision adapter against the verified official schema; one synthetic hosted request verified the response contract.
- Cover timeout, malformed responses, unknown classifications, fallback, privacy and independent core validation without new dependencies.
- Keep mandatory repair and review classifications local and attribute them to deterministic rules.
- Reject a passing check with a nonempty or malformed `problems` field, including in standalone validation. Older manifests without this optional field remain supported.

## 0.1.0a6 — multi-check evidence candidate (unreleased, included in a7)

- Add policy-bound evidence merge with same-commit validation and original input preservation.
- Add negative regression coverage for duplicate, incomplete, changed and failed evidence.

## 0.1.0a5 — initial public alpha

- Offline validation of required checks, exit codes, SHA-256 artifact digests and source commit bindings.
- Explicit-command evidence collection in a reviewed, isolated Git checkout.
- Guarded unittest runner rejecting empty or entirely skipped test suites.
- Three CLI commands: agentguard, agentguard-collect, agentguard-test.
- Regression tests and installed-package smoke tests covering successful and rejected evidence.
- Apache License 2.0.

Earlier development iterations are not imported into this public repository. This is an alpha; see SECURITY.md for trust boundaries.

# Changelog

## 0.1.0a9 — 2026-12-24 · Alpha candidate

- Add an optional [Trusted Acceptance Contract](docs/acceptance-contract.md). `agentguard --contract` binds a Git commit, the raw policy file, the required-check list and declared source-file SHA-256 digests, then runs the existing validator. This static check does not execute commands.
- Add `agentguard-accept`. It runs only the contract commands through the existing collector, rechecks the checkout, contract, policy and source bindings, and returns PASS only for that fresh execution.
- Keep the 0.1.0a8 commands, manifests and policies valid when `--contract` is omitted.
- Document placement and the unverified operating-system permission boundary in [ADR 0001](docs/adr/0001-acceptance-contract.md) and the [candidate notes](docs/releases/v0.1.0a9.md).

## 0.1.0a8 — 2026-12-22 · Alpha

- Add optional `agentguard-collect --repro-policy` and `agentguard-compare` for a pinned regression probe across two revisions.
- Require the configured defect output and corrected output in separate intact records. Existing validation and merge policies are unchanged.
- Check exact printable Unicode observations before encoding. The v2 runner rejects ambiguous surrogate strings and requires fresh comparison evidence.
- Reject symlink merge roots, dangling output links and pre-existing collector manifests. Check merge ancestry by filesystem identity.
- Reject overlapping directory aliases and duplicate collector options. Preserve `--repo` abbreviations and give probes stable Python arguments.
- Include a [local Git demonstration](docs/before-after.md) and [Alpha notes](docs/releases/v0.1.0a8.md).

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

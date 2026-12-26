# Master TODO increment proposal for 0.1.0a9

This file is a proposal for the maintainer's Master TODO. It does not edit that register, the release register, or any repository outside this candidate.

## Record as done in the candidate, pending independent review

1. Add `agentguard/contract.py` and the optional `validate()` contract arguments. Static mode rejects an in-checkout contract, symlinks, policy-byte mismatch, commit mismatch, source-digest mismatch and a check list that is not exactly the policy list.
2. Preserve every existing test path that does not pass a contract.
3. Document that P0 does not execute `commands` and does not read `HEAD`. See [the acceptance contract](acceptance-contract.md) and [ADR 0001](adr/0001-acceptance-contract.md).
4. Add `agentguard-accept`. It calls the existing collector with the contract argv only, then the contract-aware validator. It rejects a caller command, a caller timeout and a prewritten manifest. Failure keeps collector evidence and does not report acceptance PASS.
5. Extend installed-package smoke with help text, one synthetic PASS and one source-binding failure.
6. Keep Nemotron advisory out of the acceptance decision.

## Record as still open

1. Independent review of the candidate diff by someone who cannot modify the contract or the acceptance entrypoint used for that review.
2. A deployment-specific check that the contract, policy and `agentguard-accept` binary are not writable by the coding agent. Path placement outside the Git checkout is implemented as a precondition and is not that operating-system proof.
3. The controller's real `source_bindings` list for production tests, runner configuration and CI files. The candidate does not guess that list.
4. Decision to tag or publish `v0.1.0a9`. This proposal does not authorize a tag, a merge to the default branch, or a release.

## Explicitly deferred (P2)

- Detached signatures over the contract.
- Reading GitHub or GitLab check APIs.
- Writing a command hash into ordinary collector manifests and treating that field as a control.
- Any NOCA, OpenShell, Docker, Go or model-assessor integration.
- Changes to the authoritative Master TODO that this proposal is asking the maintainer to make by hand.

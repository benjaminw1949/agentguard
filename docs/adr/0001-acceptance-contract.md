# ADR 0001: Trusted Acceptance Contract lives outside the coding agent

## Status

Accepted for the local 0.1.0a9 candidate. This candidate is not a published release.

## Context

AgentGuard 0.1.0a8 treats the policy and `--expected-commit` as caller input. The validator checks a manifest and artifact digests. It does not rehash the Git tree, and the collector manifest does not store argv. A coding agent that can commit can weaken a test, delete one test, replace a policy with another valid policy, point collection at a command that does not run the tests, or edit the in-repo CI workflow. A matching log and digest can be produced by an untrusted writer.

The release control has to stay outside that agent's write authority. A path that merely sits outside the checkout does not prove the operating system enforces that split.

## Decision

Add an optional version-1 contract file and two calls that share its schema:

- `agentguard --contract` performs static binding, then the existing `validate()`. It does not execute `commands`.
- `agentguard-accept` executes only `commands` through the existing collector, rechecks the original contract bytes, policy bytes, `HEAD`, worktree and source digests, then validates only the evidence that this run wrote.

The contract pins the commit, the policy file's raw SHA-256, the exact `required_checks` list and the SHA-256 of each declared source file. The controller decides which tests, runner wrapper, configuration and CI files are in `source_bindings`. Validation fails closed on missing, corrupt, inconsistent and illegal paths. Historical commands and manifests stay valid when the new flags are absent.

No model, badge or advisory classification is an acceptance input. `decision.py`, the comparison record format and the merge layout are unchanged. No new runtime dependency is added.

## Non-goals

- Proving files that the contract does not list.
- Authenticating the person who wrote the contract.
- Treating a digest as formal correctness or as authorization to merge or deploy.
- Detecting a malicious interpreter whose own bytes are not a bound file.
- Detached signatures, a Git host check API, or storing an argv hash in ordinary manifests as a security claim.
- Importing NOCA, OpenShell, Pydantic, Go, Docker or a model assessor.

## Consequences

The release controller stores the contract outside the candidate checkout and runs `agentguard-accept` from an entrypoint the coding agent cannot replace. The code rejects an in-checkout contract path so that configuration error fails closed.

Operators still have to enforce the permission boundary in the operating system. This candidate verifies the path checks and does not verify a separate user or immutable mount. Until that isolation is shown for a deployment, the deployment is not a complete trusted execution environment.

P0 and P1 remain distinct. A static PASS does not mean the contract command ran. A nested collector `pass` does not mean `agentguard-accept` returned PASS.

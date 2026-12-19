# A portable workflow for coding agents

The agent proposes a patch and a test plan. A trusted runner supplies the approved command, policy and expected Git commit. A reviewer inspects the code and actual logs before any merge. A model response or an agent's status message cannot replace these steps.

## Three instruction examples

These are project instructions for a human-supervised CLI handoff. Native agent execution, hook behavior and instruction loading have **not been tested**. Merge the appropriate example into your existing guidance after review. Keep approval and credentials outside the agent's control.

### Codex

In [AGENTS.md](https://developers.openai.com/codex/guides/agents-md/), for a Python project with unittest discovery:

> Run the guarded tests in the approved checkout. Report the candidate commit, changed files, exact test command and failures. Hand the patch to the trusted collection job. Do not edit its policy or claim acceptance from local test output.

### Claude Code

In [CLAUDE.md](https://code.claude.com/docs/en/memory), for a repair after an interrupted test:

> Check the current branch, commit and uncommitted changes before editing. Read the last sanitized failure excerpt. Fix only the approved regression and report what remains unverified. Ask the runner to collect fresh evidence for the new commit. Preserve earlier logs.

### OpenCode

In [AGENTS.md](https://opencode.ai/docs/rules/), for a task resumed by a different model:

> Compare the handoff commit and actual checkout. Stop on unexpected edits and ask the controller for an isolated checkout. Report which checks completed and which lack evidence. Never infer success from a previous session or retry a merge.

## Runner example using this repository

Use the [installed commands](../README.md) in a clean, reviewed AgentGuard checkout. This exercise collects two real checks. It uses the checkout's HEAD only as a local demonstration. In CI pin the expected revision and reviewed commands independently. For another Python project substitute its approved test and documentation commands and external policy.

```sh
EXPECTED_COMMIT="$(git rev-parse HEAD)"
RUN="$(mktemp -d)"
TEST_EVIDENCE="$RUN/tests"
DOC_EVIDENCE="$RUN/docs"
COMBINED="$RUN/combined"
POLICY="$RUN/policy.json"
printf '%s\n' '{"required_checks":["unit-tests","documentation-links"],"require_commit":true,"require_exit_code":true}' > "$POLICY"
agentguard-collect --repo "$PWD" --check unit-tests --expected-commit "$EXPECTED_COMMIT" --output "$TEST_EVIDENCE" -- agentguard-test --start-directory tests
agentguard-collect --repo "$PWD" --check documentation-links --expected-commit "$EXPECTED_COMMIT" --output "$DOC_EVIDENCE" -- python3 scripts/check_links.py
agentguard-merge --input "$TEST_EVIDENCE" --input "$DOC_EVIDENCE" --output "$COMBINED" --policy "$POLICY" --expected-commit "$EXPECTED_COMMIT"
agentguard --policy "$POLICY" --evidence "$COMBINED/manifest.json" --root "$COMBINED" --expected-commit "$EXPECTED_COMMIT"
```

Stop on any error. Expect two passing records and final `PASS`. Inspect both original `check.log` files. The documentation check scans simple relative inline file links in tracked Markdown and fails on missing targets or zero links. It skips URLs and standalone anchors. The guarded unittest runner rejects empty and entirely skipped suites. For other frameworks use a reviewed command with equivalent safeguards.

## Merge and recovery rules

- Collect each check at the same approved commit. Use distinct, non-overlapping input roots and a new output outside the checkout and inputs. Symlink aliases do not make overlapping paths independent.
- The merger requires exactly the policy's check set and integer zero exit codes. It rejects duplicate checks, stale commits, reported problems and changed digests. It copies verified artifacts to numbered paths in check-name and source-path order, preserving inputs.
- Limits are 64 checks, 128 artifacts, 64 MiB per artifact and 256 MiB in total. Validate the combined result separately.
- On quota loss, interruption or a failed hook, record the task, approved commit, policy, completed commands, evidence locations and remaining work. The next operator checks actual state and revalidates complete records. Use fresh directories for missing or failed checks. A new commit requires renewed review and evidence. See the [failure and recovery demo](quickstart.md).
- On a lost merge or release response, query the authoritative PR, tag and release before retrying. Preserve conflicting worktrees. AgentGuard does not schedule, lock, authenticate reviewers or authorize retries.

## Trust boundary

The collector runs the explicit command with the runner's privileges and environment. Use disposable isolated runners without secrets. Never execute agent-generated shell strings or unreviewed code with privileged credentials. A clean checkout cannot rule out ignored files, transient writes or malicious concurrent writers. Timeouts terminate the direct child and may leave descendants running. Inspect logs privately. See [SECURITY.md](../SECURITY.md).

For Python projects use a fresh checkout without old bytecode caches. A rapid same-size edit can reuse a stale module from an ignored cache. Disabling bytecode writes alone does not prevent reading an existing cache. Use a narrow bytecode ignore rule or disable bytecode writes on the reviewed runner. Keep checks for tracked changes enabled.

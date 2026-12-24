# Contributing

Report a reproducible problem or workflow need through the [issue templates](https://github.com/benjaminw1949/agentguard/issues/new/choose). Include version, Python and OS, a minimal synthetic example, expected and actual behavior, exit codes and a sanitized excerpt. For sensitive reports follow [SECURITY.md](SECURITY.md). Never attach credentials, personal data, commercial code or private logs.

## Before opening a pull request

Use a focused branch and describe the problem and acceptance criteria. Keep the core offline, preserve the Python 3.10 floor and avoid new runtime dependencies. Add a regression that fails before the fix, then run from the repository root:

```sh
python3 -m agentguard.test_runner --start-directory tests
python3 scripts/check_links.py
```

For packaging or CLI changes, install from the reviewed source using the [README](README.md) environment steps. With that environment active, run:

```sh
python3 scripts/smoke_installed.py --bin-dir "$VIRTUAL_ENV/bin"
```

Describe negative cases and any unverified integrations in the PR. Include only sanitized results. Review third-party licenses before proposing external code.

## Maintainer release checklist

- [ ] Confirm the intended scope, clean checkout, full base and head IDs, protected branch requirements and independent review for the actual changes. Reuse a valid review only within its recorded scope. Resolve blockers and check changed code again.
- [ ] Match version, changelog, README, security boundaries, Apache license, Python floor and entry points. Check for unintended files, personal metadata and secrets.
- [ ] Run the full suite, negative controls, [two-check workflow](docs/agent-workflow.md), quickstart recovery and clean wheel install. Inspect the wheel contents and logs. Check CI against the current PR and the merged tree before tagging.
- [ ] Confirm release authority. Tag the verified merge commit, mark alpha builds as prereleases, and verify the public tag, release assets and downloaded installation. Stop on a conflicting tag or changed tree.
- [ ] For a Trusted Acceptance Contract, keep the contract, policy and `agentguard-accept` entrypoint outside the coding agent's write authority. Treat `agentguard --contract` and `agentguard-accept` as different controls. See [the acceptance contract](docs/acceptance-contract.md).
- [ ] Record the reviewer, scope, revision, result, CI and verification links. Keep private evidence outside Git. Record reproducible feedback once, prioritize safety and correctness, and close the iteration when its acceptance criteria are met.

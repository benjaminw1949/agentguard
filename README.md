# ORQANTA AgentGuard
Vendor-neutral offline release-evidence validation for engineering and AI-assisted development. Verify required check declarations, artifact SHA-256 values, and an independently supplied source commit. Python 3.10+, no runtime dependencies.

## Install from a reviewed source checkout
Clone the public repository and review the version before installation. Git and Python 3.10 or later are required for the evidence collector.
```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install .
agentguard --help
agentguard-collect --help
agentguard-test --help
agentguard-merge --help
```

## Evaluate the tool

Try the [five-minute local evaluation](docs/quickstart.md). Report reproducible defects and feature requests through the repository issue templates.

See a [maintainer-run engineering case study](docs/case-study-pr1.md) for an actual project change evaluated with multiple checks.

## Run from source
```sh
python3 -m agentguard.test_runner --start-directory tests
python3 -m agentguard --policy examples/policy.json --evidence examples/evidence.json --root examples
```
The example is synthetic. Exit 0 means required declarations and digests match; exit 1 means validation failed.

## Actual CI evidence
From a committed clean checkout, use a fresh evidence folder outside the repository:
```sh
EVIDENCE="$(mktemp -d)/evidence"
python3 scripts/collect_test_evidence.py --output "$EVIDENCE"
python3 -m agentguard --policy policies/ci.json --evidence "$EVIDENCE/manifest.json" --root "$EVIDENCE" --expected-commit "$(git rev-parse HEAD)"
```
The collector runs the project's actual test suite, captures its output, checks the checkout before and after execution, and binds a numeric exit code to the evidence. See [the portable AI-assisted workflow](docs/agent-workflow.md) for use in other Git projects. The included GitHub Actions configuration runs this workflow; remote execution must be verified separately.

## Trust model
See SECURITY.md. A digest verifies integrity relative to a declaration, not authenticity. The commit field is not signed provenance. This tool does not run or orchestrate AI models. No Codex, Claude Code or OpenCode API integration is claimed. Use a trusted isolated producer and separately approved policy.

## License and status
Licensed under Apache License 2.0; see [LICENSE](LICENSE). The license covers this standalone project only and does not grant trademark rights or rights in other ORQANTA products. The initial public version is an alpha prerelease. No external adoption, funding, or sponsorship is claimed. See [SECURITY.md](SECURITY.md) for reporting guidance.

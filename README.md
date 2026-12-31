# AgentGuard by ORQANTA

**The Governance and Execution Safety Layer for Autonomous AI Coding Agents**

AgentGuard checks whether the required checks for a specific Git commit have passing records and intact artifacts. It runs offline on Python 3.10+ with no runtime dependencies. This alpha covers evidence collection, merging and validation. Your runner still owns isolation, review and authorization.

## Try it without installing

From a reviewed checkout, run this synthetic example in a POSIX shell. No account, API key or agent is required.

```sh
python3 -m agentguard --policy examples/policy.json --evidence examples/evidence.json --root examples
```

Expect `"status": "PASS"` and exit 0. An invalid record returns `FAIL` and exit 1. The [five-minute walkthrough](docs/quickstart.md) runs a real test, breaks it, rejects stale evidence and recovers.

For a bug fix, try [Before/After Evidence Verification](docs/before-after.md) to check a specific wrong result and its correction across two revisions. Use the same reviewed probe, a fresh run ID and separate protected directories. Recollect both phases with the v2 runner if you used an earlier candidate. See the [0.1.0a8 Alpha notes](docs/releases/v0.1.0a8.md).

The [v0.1.0a9 GitHub prerelease](https://github.com/benjaminw1949/agentguard/releases/tag/v0.1.0a9) includes the optional [Trusted Acceptance Contract](docs/acceptance-contract.md). The [0.1.0a9 candidate notes](docs/releases/v0.1.0a9.md) preserve the prepublication state. The install commands below select the published a9 alpha from GitHub, not PyPI.

## Install the Alpha

Start in a fresh directory with Git and Python 3.10+ including `venv`. Review the [release](https://github.com/benjaminw1949/agentguard/releases) and source before installation. Building from source may download setuptools.

```sh
git clone --branch v0.1.0a9 --depth 1 https://github.com/benjaminw1949/agentguard.git
cd agentguard
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install .
agentguard --help
agentguard-collect --help
agentguard-test --help
agentguard-merge --help
agentguard-decision --help
agentguard-compare --help
agentguard-accept --help
```

For an offline installation, use the downloaded release wheel in a fresh, activated environment, from the directory containing the wheel.

```sh
python3 -m pip install --no-index --no-deps ./orqanta_agentguard-0.1.0a9-py3-none-any.whl
```

## How it works

```text
Reviewed Git checkout + approved command
                 |
        agentguard-collect   (one isolated run per check)
                 |
         manifests + logs
                 |
        agentguard-merge     (optional, same commit only)
                 |
                 v
Trusted policy + expected commit -> agentguard -> PASS or FAIL -> reviewer
```

The [CI starter](docs/ci-starter.md) documents a synthetic evaluation and bounded compatibility checks. The [portable workflow](docs/agent-workflow.md) includes Codex, Claude Code and OpenCode instruction examples. They use the same CLI. The separate [advisory command](docs/advisory-decision.md) defaults to local rules. Its experimental NVIDIA adapter requires explicit opt-in and cannot change the gate.

The experimental [offline NOCA audit summary](docs/noca-audit.md) reads saved event pages and grants no authority. AgentGuard does not run it automatically. **Never configure it as a required check.** Even an empty page exits 0 and can yield a passing collector record.

## Check this repository

Run from a clean, committed checkout with a fresh evidence directory outside it. This self-check uses the checkout's own HEAD for demonstration. A release controller must supply an independently approved revision.

```sh
EVIDENCE="$(mktemp -d)/evidence"
python3 scripts/collect_test_evidence.py --output "$EVIDENCE"
python3 -m agentguard --policy policies/ci.json --evidence "$EVIDENCE/manifest.json" --root "$EVIDENCE" --expected-commit "$(git rev-parse HEAD)"
```

The collector records the test log, numeric exit code and Git state before and after execution. The [maintainer case study](docs/case-study-pr1.md) shows why two independent checks can be useful. See [contributing](CONTRIBUTING.md) for the test suite, release checklist and feedback process.

## Trust and license

A digest checks integrity relative to a declaration. A dishonest producer can fabricate both. Use a trusted isolated producer and a separately approved policy. A pass alone never authorizes a merge or deployment. Static `--contract` validation does not execute tests; live acceptance is `agentguard-accept`. Digests, green badges, agent reports and the advisory command do not authorize a release. See [security and reporting](SECURITY.md).

[Apache-2.0](LICENSE) covers this standalone project only. It grants no rights to other ORQANTA products or trademarks.

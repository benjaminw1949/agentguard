# CI starter: try AgentGuard on a reviewed Python project

Begin with a disposable, synthetic evaluation. First review the [five-minute local exercise](quickstart.md) and the [portable installed-smoke workflow](../.github/workflows/portable-smoke.yml). The latter installs AgentGuard, runs its existing synthetic Git fixtures and checks both successful and rejected results.

The starter does not need an AI model, secrets or privileged credentials. Installation from source can fetch the declared build dependency; the installed CLI and synthetic tests run locally without runtime dependencies. Review and checksum the published wheel if you need a fully offline installation.

## Minimal reviewed CI checklist

1. In a fresh, isolated runner, set up a supported Python and install a reviewed AgentGuard version. Pin GitHub Actions to reviewed commits. For public PR tests use the normal `pull_request` event, read-only repository permissions and checkout with credentials disabled. Do not run untrusted candidate code in a privileged workflow.
2. For this repository, run `python scripts/smoke_installed.py` using the Python environment in which AgentGuard was installed. The script finds that environment's installed launchers; `--bin-dir` remains available for an explicitly chosen scripts directory.
3. For your own reviewed project, adapt the approved commands and required check set from the [runner example](agent-workflow.md). Keep the policy and evidence directory outside the checkout. Supply the separately approved commit and inspect the actual logs. A successful exit status indicates a declared verification result, not release authorization.
4. Record the actual runner OS, Python version, check names, exit status and candidate commit. Run the full applicable tests on the reviewed candidate; do not substitute a smoke check for the project's complete suite.

## Compatibility coverage

The proposed matrix is deliberately bounded: Linux/Python 3.10, 3.12 and 3.14; macOS/Python 3.11; Windows/Python 3.13. The smoke covers installed launcher selection, paths containing spaces and the existing synthetic evidence checks. It is not an exhaustive OS and Python cross-product. Check the actual workflow run results before claiming any hosted combination is verified. The existing [full evidence validation workflow](../.github/workflows/ci.yml) remains separate and unchanged.

Keep authorization outside the agent, preserve failure evidence, and follow the [security limits](../SECURITY.md). This guide does not claim native agent or hook integration has been tested.

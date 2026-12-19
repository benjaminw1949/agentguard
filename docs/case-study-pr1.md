# Case study: checking the actual onboarding change

## Scope and context

This is a maintainer-run, retrospective evaluation of the real [onboarding pull request #1](https://github.com/benjaminw1949/agentguard/pull/1), not a synthetic claim of external adoption. The PR was already merged; this check did not gate its original merge. It tests how a future maintainer could bind different acceptance checks to the same reviewed source commit.

Evaluated commit: `a1cca84003c43a73a1d55b7d4b11f5774aebd32d` (December 14, 2026).
Previous release commit: `ec63cb7eb1f6b97563df27a8249b7d99f8533d69`.

## Actual observed results

| Scenario | Observed result |
| --- | --- |
| Guarded unit test suite | 45/45 passed in 8.932 s |
| Tracked Markdown documents scanned | 10 |
| Relative inline Markdown file links checked | 4; 0 failures |
| Combined required checks and expected commit | PASS |
| Valid evidence checked against previous release commit | FAIL: commit mismatch |
| Controlled alteration of copied documentation log | FAIL: digest mismatch |
| Required documentation check removed from copied manifest | FAIL: missing or non-pass status |
| Checkout after evaluation | Clean |

Total elapsed evaluation time was 10.66 seconds on the maintainer's local environment. This is an observation, not a performance benchmark. The two positive evidence logs had SHA-256 digests ab1ea18ccc789615430d946e8622e19adb1d99894acf30044f49d7dbc1fa7480 and f99e2f18789ee54e21045a5735e14297b31f4f5e5af67d2585beb704ca7cffa9 respectively. Raw local logs are not published. Separate [main CI](https://github.com/benjaminw1949/agentguard/actions/runs/49225323536) also passed; that CI did not execute the additional link check described here.

## Reproduction

In a fresh reviewed checkout of the evaluated commit, run the guarded suite through the collector and a reviewed relative Markdown link check through a second collector invocation. The link check scans tracked Markdown files for inline relative file links, skips external URLs and standalone anchors, requires each local target to be tracked, and returns nonzero if no local links are found or any are missing.

Use separate fresh evidence directories outside the repository and a reviewed policy requiring both checks:

```json
{"required_checks":["unit-tests","documentation-links"],"require_commit":true,"require_exit_code":true}
```

Collect each check at the same independently approved commit. A trusted operator combines the two manifests, preserving each status, numeric exit code and digest, and places each original log under its distinct subdirectory in a new evidence root. Change only the artifact path to the corresponding subdirectory. Validate against the combined policy and expected commit. For negative tests, use copies of evidence; do not change original logs. See the [portable workflow](agent-workflow.md) for the CLI syntax.

## Limits and follow-up

The link check does not verify external websites, Markdown anchors, all Markdown syntax, or accessibility. The combined evidence is not signed and relies on a trusted producer. The exercise validates this project's own workflow, not external adoption. It also exposes a usability opportunity: a first-class way to combine multiple checks without manually assembling manifests. The evaluated revision lacked this feature. See the [multi-check workflow](agent-workflow.md) for the subsequent merger.

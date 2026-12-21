# Before/After Evidence Verification

Use this optional check when a bug has a specific, repeatable wrong output. For example, an addition function subtracts instead. A generic exit 1 would also cover a broken import. AgentGuard requires a complete observation of the particular wrong value and then the exact expected value from the same reviewed probe.

## Local demonstration

Run this block with the [installed Alpha CLI](../README.md) in a POSIX shell. It creates a disposable repository, takes IDs directly from Git for the demo and keeps evidence outside the checkout.

```sh
set -eu
demo="$(mktemp -d)"
mkdir "$demo/project"
cd "$demo/project"
git init -q
cat > repro.py <<'PY'
from arithmetic import add

def observe():
    return str(add(5, 2))
PY
printf 'def add(a, b): return a - b\n' > arithmetic.py
git add repro.py arithmetic.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm "Reproduce wrong sum"
before="$(git rev-parse HEAD)"
policy="$demo/comparison.json"
python3 - > "$policy" <<'PY'
import hashlib, json, secrets
from pathlib import Path
print(json.dumps(dict(check="addition", run=secrets.token_hex(16),
                      probe_sha256=hashlib.sha256(Path("repro.py").read_bytes()).hexdigest(),
                      defect="3", expected="7")))
PY
rc=0
agentguard-collect --repo "$PWD" --check addition --repro-policy "$policy" \
  --expected-commit "$before" --output "$demo/before" || rc=$?
test "$rc" -eq 1
cat "$demo/before/check.log"
printf 'def add(a, b): return a + b\n' > arithmetic.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qam "Fix addition"
after="$(git rev-parse HEAD)"
agentguard-collect --repo "$PWD" --check addition --repro-policy "$policy" \
  --expected-commit "$after" --output "$demo/after"
cat "$demo/after/check.log"
agentguard-compare --policy "$policy" \
  --baseline "$demo/before" --baseline-commit "$before" \
  --candidate "$demo/after" --candidate-commit "$after"
```

Expect collection exits 1 and 0, observations `3` and `7`, then comparison `PASS` and exit 0. Swap the directories while keeping the IDs fixed to see `FAIL` and exit 1. Specify each collector and comparator option once. Duplicates exit 2 before execution. Arguments after the ordinary collector’s `--` belong to the child command. The comparator only reads files. It never runs the probe.

## What to approve

- Supply two distinct full lowercase Git commit IDs from the same repository and object format (40 or 64 hex digits), independently of the evidence. The controller must verify the repository, objects, ordering and intended change.
- Approve the five policy fields above separately from the checkout under test. Use a fresh unique `run` per pair and retain it externally. Both `check` and `run` start with an ASCII letter or digit and allow letters, digits, dots, underscores and hyphens up to 64 characters. Pin the lowercase SHA-256 of reviewed `repro.py` bytes. Use distinct nonempty printable strings up to 256 characters for `defect` and `expected`. Use public synthetic values only. Arguments and logs can expose them.
- Review all executable code. Collection runs the fixed Python runner with `-I -B`, a 300-second timeout and the checkout as working directory. The regular file `repro.py` (at most 64 KiB) must define a synchronous zero-argument `observe()` that returns a string without writing output. Let exceptions propagate. Never translate infrastructure errors to the defect value. Keep inputs, dependencies and interpreter identical in fresh isolated environments without cached bytecode. The source pin covers only the probe. Review imports and changes to dependencies separately.

The runner sets `sys.argv` to `["repro.py"]` and normalizes `sys.orig_argv` before loading the probe or its imports. Revision metadata stays in the runner record. The operating system may still expose process arguments. Code can also observe Git state, checkout paths, environment variables, installed packages and the clock. Control these inputs and review the probe for dependencies on them.

## Exact comparison contract

Runner `repro.py:observe/v2` requires a built-in string of 1–256 printable Python Unicode code points for each observation and target. Surrogate code points are invalid before serialization. A genuine supplementary character is one code point. A valid JSON escape pair in the policy denotes that same character. No normalization, case folding or whitespace trimming occurs. For example, composed and decomposed accents are distinct. Pin the Python version because its Unicode database determines printability.

The policy hash covers the parsed five-field object serialized by Python's `json.dumps` with sorted keys, ASCII escapes and default separators, without a newline. The log uses the same serialization for the full runner record with one final LF. Its SHA-256 covers those exact bytes. Both digest and bytes must match the independently reconstructed record. Earlier v1 records cannot qualify. Recollect both phases.

## What the result means

Collect outside the checkout. The collector and comparator check existing directory identities, including alternate capitalization on case-insensitive volumes. Each phase needs a separate, non-overlapping directory with a collector manifest for exactly one check and one regular `check.log`. Policy and manifest JSON are limited to 1 MiB each. The verifier checks the entire canonical runner record against the approved check, run, revision, probe, policy and expected observation. It reads at most the expected record length plus one byte for that comparison. The baseline must have exit 1 with only the collector's nonzero-exit problem. The candidate must have exit 0, no problems and pass ordinary validation. Extra output, missing records, timeouts, other mismatches and legacy or merged manifests cannot qualify. Keep ordinary multi-check [validation and merge](agent-workflow.md) separate.

Trust the producer and protect the evidence directories against writes during and after collection. A fresh run ID detects accidental reuse across runs. Replays under a reused ID and coherent forgeries of manifests and logs are indistinguishable from genuine records. Hashes do not authenticate producers. The runner provides no sandbox. Git snapshots cannot exclude ignored files or transient edits. A match cannot establish intent, causality, general correctness or authority to merge.

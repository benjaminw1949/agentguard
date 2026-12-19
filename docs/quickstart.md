# Five-minute local evaluation

Use a POSIX shell with Git, Python 3.10+ and the [installed CLI](../README.md). Keep the same shell open for the three blocks. Everything runs in a new temporary directory with synthetic data. You do not need an agent, a network connection or a model key.

## 1. Check a real test

```sh
DEMO="$(mktemp -d)"
mkdir "$DEMO/project"
cd "$DEMO/project"
git init -q
mkdir tests
printf '__pycache__/\n*.pyc\n' > .gitignore
cat > tests/test_demo.py <<'PYTEST'
import unittest
from arithmetic import add

class Demo(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(add(2, 2), 4)
PYTEST
printf 'def add(a, b): return a + b\n' > arithmetic.py
git add .gitignore arithmetic.py tests/test_demo.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm "Add a tested function"
POLICY="$DEMO/policy.json"
printf '%s\n' '{"required_checks":["unit-tests"],"require_commit":true,"require_exit_code":true}' > "$POLICY"
collect_demo() {
  PYTHONDONTWRITEBYTECODE=1 agentguard-collect --repo "$PWD" --output "$DEMO/$1" --check unit-tests --expected-commit "$EXPECTED_COMMIT" -- agentguard-test --start-directory tests
}
validate_demo() {
  agentguard --policy "$POLICY" --evidence "$DEMO/$1/manifest.json" --root "$DEMO/$1" --expected-commit "$EXPECTED_COMMIT"
}
EXPECTED_COMMIT="$(git rev-parse HEAD)"
collect_demo first
validate_demo first
```

The collector disables bytecode writes for this fresh fixture so rapid edits cannot reuse a stale test module. This setting alone does not prevent reading an existing cache. Start with a fresh checkout.

Expect one passing test and a final `PASS`. Open `$DEMO/first/check.log` to see what actually ran. The demo trusts its own fixture commit. In production use a separately approved commit and policy.

## 2. Break the code and try the old evidence

```sh
printf 'def add(a, b): return a - b\n' > arithmetic.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qam "Introduce a regression"
EXPECTED_COMMIT="$(git rev-parse HEAD)"
expect_rejection() {
  if "$@"; then
    echo "Unexpected success" >&2
    return 1
  else
    test "$?" -eq 1
  fi
}
expect_rejection validate_demo first
expect_rejection collect_demo broken
expect_rejection validate_demo broken
cat "$DEMO/broken/check.log"
```

Expect a commit mismatch on the old evidence, then failed collection and failed validation. Each rejection exits 1. The new log shows `0 != 4`. Stop if any check unexpectedly passes.

## 3. Fix and recollect

```sh
printf 'def add(a, b): return a + b\n' > arithmetic.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qam "Restore addition"
EXPECTED_COMMIT="$(git rev-parse HEAD)"
collect_demo repaired
validate_demo repaired
printf 'Evidence retained in %s\n' "$DEMO"
```

Expect `PASS` on the new commit. Each attempt has its own directory. If interrupted, inspect the checkout and existing logs, confirm the approved commit, and use a fresh output name for any incomplete run. Never edit a failing manifest into a passing one.

See [agent handoff and multi-check acceptance](agent-workflow.md) and [security limits](../SECURITY.md). This exercise uses local evidence and makes no claim about third-party use.

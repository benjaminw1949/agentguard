# Five-minute local evaluation

Use a disposable Git project with synthetic tests. This demonstrates the software's behavior, not third-party adoption or production attestation.

Prerequisites: Git, Python 3.10+, and a reviewed installation of AgentGuard. Follow the installation instructions in README.md. Keep your activated environment outside the disposable project.

```sh
mkdir agentguard-demo
cd agentguard-demo
git init
mkdir tests
printf '__pycache__/\n*.pyc\n' > .gitignore
cat > tests/test_demo.py <<'PYTEST'
import unittest

class Demo(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(2 + 2, 4)
PYTEST
git add .gitignore tests/test_demo.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -m "Synthetic evaluation"
EXPECTED_COMMIT="$(git rev-parse HEAD)"
OUT="$(mktemp -d)/evidence"
POLICY="$(dirname "$OUT")/policy.json"
printf '%s\n' '{"required_checks":["unit-tests"],"require_commit":true,"require_exit_code":true}' > "$POLICY"
agentguard-collect --repo "$PWD" --output "$OUT" --check unit-tests --expected-commit "$EXPECTED_COMMIT" -- agentguard-test --start-directory tests
agentguard --policy "$POLICY" --evidence "$OUT/manifest.json" --root "$OUT" --expected-commit "$EXPECTED_COMMIT"
```

The expected validation result is PASS. For a negative case, replace the assertion with a failing assertion, commit the change, use a new evidence directory and update the expected commit. Collection and subsequent validation should both return nonzero exit codes. Inspect the actual logs in the evidence directory.

Review the trust boundaries in SECURITY.md. Never treat a successful local demonstration as a signed attestation. If you identify a genuine limitation, report a sanitized reproducible example using the issue templates.

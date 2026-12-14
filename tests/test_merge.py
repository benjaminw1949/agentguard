import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from agentguard.cli import load, validate
from agentguard.merge import merge

HEAD = "a" * 40
POLICY = {"required_checks": ["tests", "docs"], "require_commit": True, "require_exit_code": True}


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.a = self.make("a", "tests")
        self.b = self.make("b", "docs")
        self.output = self.base / "merged"

    def make(self, folder, name, commit=HEAD, code=0, status="pass"):
        root = self.base / folder
        root.mkdir()
        data = b"actual log"
        (root / "check.log").write_bytes(data)
        record = {"status": status, "exit_code": code, "artifacts": [{"path": "check.log", "sha256": hashlib.sha256(data).hexdigest()}], "problems": []}
        (root / "manifest.json").write_text(json.dumps({"commit": commit, "checks": {name: record}}))
        return root

    def modify(self, root, fn):
        p = root / "manifest.json"
        data = json.loads(p.read_text())
        fn(data)
        p.write_text(json.dumps(data))

    def reject(self, sources=None, policy=POLICY, output=None):
        with self.assertRaises(ValueError):
            merge(sources or [self.a, self.b], output or self.output, policy, HEAD)
        self.assertFalse(self.output.exists())

    def test_success_preserves_originals(self):
        before = (self.a / "manifest.json").read_bytes()
        result = merge([self.a, self.b], self.output, POLICY, HEAD)
        self.assertEqual(load(self.output / "manifest.json"), result)
        self.assertEqual(validate(POLICY, result, self.output, HEAD), [])
        self.assertEqual((self.a / "manifest.json").read_bytes(), before)
        self.assertEqual(len({r["artifacts"][0]["path"] for r in result["checks"].values()}), 2)

    def test_duplicate_check(self):
        self.modify(self.b, lambda x: x["checks"].update(tests=x["checks"].pop("docs")))
        self.reject()

    def test_mismatched_commit(self):
        self.modify(self.b, lambda x: x.update(commit="b" * 40))
        self.reject()

    def test_tampered_log(self):
        (self.b / "check.log").write_text("changed")
        self.reject()

    def test_failed_check(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(status="fail", exit_code=1))
        self.reject()

    def test_false_exit_code(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(exit_code=False))
        self.reject()

    def test_declared_problems(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(problems=["unexpected"]))
        self.reject()

    def test_missing_required_check(self):
        self.reject(policy={"required_checks": ["tests", "docs", "lint"]})

    def test_unexpected_check(self):
        self.reject(policy={"required_checks": ["tests"]})

    def test_unknown_policy(self):
        self.reject(policy={**POLICY, "typo": True})

    def test_duplicate_directory(self):
        self.reject(sources=[self.a, self.a])

    def test_output_inside_input(self):
        self.reject(output=self.a / "out")

    def test_existing_output(self):
        self.output.mkdir()
        (self.output / "sentinel").write_text("preserve")
        with self.assertRaises(ValueError):
            merge([self.a, self.b], self.output, POLICY, HEAD)
        self.assertEqual((self.output / "sentinel").read_text(), "preserve")

    def test_symlink_artifact(self):
        (self.b / "check.log").unlink()
        (self.b / "check.log").symlink_to(self.a / "check.log")
        self.reject()


if __name__ == "__main__":
    unittest.main()

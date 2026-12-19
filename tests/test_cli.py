import hashlib
import tempfile
import unittest
from pathlib import Path
from agentguard.cli import load, validate

class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.file = self.root / "test.log"
        self.file.write_text("synthetic test passed")
        self.sha = hashlib.sha256(self.file.read_bytes()).hexdigest()
        self.policy = {"required_checks": ["tests"]}
        self.evidence = {"checks": {"tests": {"status": "pass", "artifacts": [{"path": "test.log", "sha256": self.sha}]}}}

    def check(self):
        return validate(self.policy, self.evidence, self.root)

    def test_pass(self):
        self.assertEqual(self.check(), [])

    def test_missing_check(self):
        self.evidence["checks"] = {}
        self.assertTrue(self.check())

    def test_failed_status(self):
        self.evidence["checks"]["tests"]["status"] = "fail"
        self.assertTrue(self.check())

    def test_pass_cannot_contradict_collector_problems(self):
        record = self.evidence["checks"]["tests"]
        for problems in (["checkout changed during command"], None, False, {}, ""):
            with self.subTest(problems=problems):
                record["problems"] = problems
                self.assertTrue(self.check())
        record["problems"] = []
        self.assertEqual(self.check(), [])

    def test_no_artifacts(self):
        self.evidence["checks"]["tests"]["artifacts"] = []
        self.assertTrue(self.check())

    def test_tampered(self):
        self.file.write_text("changed")
        self.assertTrue(self.check())

    def test_missing_file(self):
        self.file.unlink()
        self.assertTrue(self.check())

    def test_parent_escape(self):
        self.evidence["checks"]["tests"]["artifacts"][0]["path"] = "../test.log"
        self.assertTrue(self.check())

    def test_absolute_path(self):
        self.evidence["checks"]["tests"]["artifacts"][0]["path"] = str(self.file)
        self.assertTrue(self.check())

    def test_symlink(self):
        (self.root / "link.log").symlink_to(self.file)
        self.evidence["checks"]["tests"]["artifacts"][0]["path"] = "link.log"
        self.assertTrue(self.check())

    def test_duplicate_artifact(self):
        records = self.evidence["checks"]["tests"]["artifacts"]
        records.append(dict(records[0]))
        self.assertTrue(self.check())

    def test_duplicate_policy(self):
        self.policy["required_checks"].append("tests")
        self.assertTrue(self.check())

    def test_duplicate_json(self):
        self.file.write_text('{"checks": {}, "checks": {}}')
        with self.assertRaises(ValueError):
            load(self.file)

if __name__ == "__main__":
    unittest.main()

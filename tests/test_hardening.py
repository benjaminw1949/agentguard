import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agentguard.cli import artifact_path, digest, load, validate

class HardeningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "a").write_bytes(b"evidence")
        self.commit = "a" * 40
        self.policy = {"required_checks": ["tests"], "require_commit": True}
        self.evidence = {"commit": self.commit, "checks": {"tests": {"status": "pass", "artifacts": [{"path": "a", "sha256": hashlib.sha256(b"evidence").hexdigest()}]}}}

    def test_commit_pass(self):
        self.assertEqual(validate(self.policy, self.evidence, self.root, self.commit), [])

    def test_commit_mismatch(self):
        self.assertIn("commit mismatch", validate(self.policy, self.evidence, self.root, "b"*40))

    def test_commit_required(self):
        self.assertTrue(validate(self.policy, self.evidence, self.root))

    def test_short_commit(self):
        self.assertTrue(validate(self.policy, self.evidence, self.root, "abc"))

    def test_invalid_policy_boolean(self):
        self.policy["require_commit"] = "false"
        self.assertTrue(validate(self.policy, self.evidence, self.root, self.commit))

    def test_alias_path(self):
        with self.assertRaises(ValueError):
            artifact_path(self.root, "./a")

    def test_backslash(self):
        with self.assertRaises(ValueError):
            artifact_path(self.root, "dir\\a")

    def test_directory(self):
        (self.root / "dir").mkdir()
        with self.assertRaises(ValueError):
            artifact_path(self.root, "dir")

    def test_nested_symlink(self):
        (self.root / "dir").mkdir()
        (self.root / "dir" / "a").write_bytes(b"x")
        (self.root / "link").symlink_to(self.root / "dir")
        with self.assertRaises(ValueError):
            artifact_path(self.root, "link/a")

    def test_size_limit(self):
        with patch("agentguard.cli.MAX_ARTIFACT", 1):
            with self.assertRaises(ValueError):
                digest(self.root / "a")

    def test_invalid_json_constant(self):
        (self.root / "a").write_text('{"invalid": NaN}')
        with self.assertRaises(ValueError):
            load(self.root / "a")

    def test_json_size_limit(self):
        with patch("agentguard.cli.MAX_JSON", 1):
            with self.assertRaises(ValueError):
                load(self.root / "a")

    def test_root_not_dir(self):
        self.assertTrue(validate(self.policy, self.evidence, self.root / "a", self.commit))

if __name__ == "__main__":
    unittest.main()

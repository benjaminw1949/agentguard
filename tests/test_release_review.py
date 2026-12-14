import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from agentguard.cli import validate
from agentguard.collect import snapshot

ROOT = Path(__file__).resolve().parents[1]

class ReviewRegression(unittest.TestCase):
    def test_unknown_policy_keys(self):
        errors = validate({"required_checks":["tests"], "require_exit_codes":True}, {"checks":{}}, ROOT)
        self.assertTrue(any("unknown policy keys" in e for e in errors))

    def test_empty_suite_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(ROOT / "scripts/run_tests.py"), "--start-directory", tmp], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("No tests discovered", result.stderr)

    def test_skipped_suite_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_skipped.py").write_text("import unittest\nclass Test(unittest.TestCase):\n    @unittest.skip('fixture')\n    def test_skip(self): pass\n")
            result = subprocess.run([sys.executable, str(ROOT / "scripts/run_tests.py"), "--start-directory", tmp], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)

    def test_packaged_runner_empty_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-m", "agentguard.test_runner", "--start-directory", tmp], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("No tests discovered", result.stderr)

    def test_packaged_runner_all_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_skipped.py").write_text("import unittest\nclass Test(unittest.TestCase):\n    @unittest.skip('fixture')\n    def test_skip(self): pass\n")
            result = subprocess.run([sys.executable, "-m", "agentguard.test_runner", "--start-directory", tmp], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)

    def test_packaged_runner_real_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_real.py").write_text("import unittest\nclass Test(unittest.TestCase):\n    def test_sum(self): self.assertEqual(2+2,4)\n")
            result = subprocess.run([sys.executable, "-m", "agentguard.test_runner", "--start-directory", tmp], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)

    def test_submodule_ignore_dirty_cannot_hide_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            child, parent = base / "child", base / "parent"
            def git(repo, *args):
                return subprocess.check_output(["git", "-C", str(repo), *args], text=True, stderr=subprocess.STDOUT)
            for repo in (child, parent):
                repo.mkdir()
                git(repo, "init", "-q")
                git(repo, "config", "user.name", "Fixture")
                git(repo, "config", "user.email", "fixture@example.invalid")
                git(repo, "config", "commit.gpgsign", "false")
                (repo / "tracked.txt").write_text("original")
                git(repo, "add", "tracked.txt")
                git(repo, "commit", "-qm", "fixture")
            git(parent, "-c", "protocol.file.allow=always", "submodule", "add", str(child), "nested")
            git(parent, "commit", "-qam", "submodule")
            git(parent, "config", "submodule.nested.ignore", "dirty")
            self.assertFalse(snapshot(parent)[1])
            (parent / "nested" / "tracked.txt").write_text("changed")
            self.assertTrue(snapshot(parent)[1])

if __name__ == "__main__":
    unittest.main()

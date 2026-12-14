import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from agentguard.collect import collect
from agentguard.cli import validate

class CollectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "tracked.txt").write_text("initial")
        self.git("add", "tracked.txt")
        self.git("commit", "-qm", "fixture")
        self.head = self.git("rev-parse", "HEAD")
        self.out = self.base / "out"
        self.policy = {"required_checks": ["tests"], "require_commit": True, "require_exit_code": True}

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def run_check(self, source):
        return collect(self.repo, self.out, "tests", self.head, [sys.executable, "-c", source])

    def test_success(self):
        manifest, code = self.run_check("print('real subprocess')")
        self.assertEqual(code, 0)
        self.assertEqual(validate(self.policy, manifest, self.out, self.head), [])
        self.assertIn("real subprocess", (self.out / "check.log").read_text())

    def test_failed_command(self):
        manifest, code = self.run_check("raise SystemExit(7)")
        self.assertEqual(code, 1)
        self.assertEqual(manifest["checks"]["tests"]["exit_code"], 7)
        self.assertTrue(validate(self.policy, manifest, self.out, self.head))

    def test_dirty_checkout(self):
        (self.repo / "tracked.txt").write_text("changed")
        with self.assertRaises(ValueError):
            self.run_check("pass")
        self.assertFalse(self.out.exists())

    def test_wrong_commit(self):
        with self.assertRaises(ValueError):
            collect(self.repo, self.out, "tests", "0"*40, [sys.executable, "-c", "pass"])

    def test_output_inside_checkout(self):
        with self.assertRaises(ValueError):
            collect(self.repo, self.repo / "evidence", "tests", self.head, [sys.executable, "-c", "pass"])

    def test_output_exists(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            self.run_check("pass")

    def test_checkout_changed(self):
        manifest, code = self.run_check("from pathlib import Path; Path('tracked.txt').write_text('changed')")
        self.assertEqual(code, 1)
        self.assertIn("checkout changed during command", manifest["checks"]["tests"]["problems"])

    def test_commit_changed(self):
        manifest, code = self.run_check("import subprocess; subprocess.run(['git','commit','--allow-empty','-qm','new'],check=True)")
        self.assertEqual(code, 1)
        self.assertIn("checkout changed during command", manifest["checks"]["tests"]["problems"])

    def test_nonexistent_command(self):
        manifest, code = collect(self.repo, self.out, "tests", self.head, [str(self.base / "missing")])
        self.assertEqual(code, 1)
        self.assertIsNone(manifest["checks"]["tests"]["exit_code"])

    def test_timeout(self):
        manifest, code = collect(self.repo, self.out, "tests", self.head, [sys.executable, "-c", "import time; time.sleep(5)"], 1)
        self.assertEqual(code, 1)
        self.assertIn("command timed out", manifest["checks"]["tests"]["problems"])

    def test_status_exit_code_conflict(self):
        manifest, _ = self.run_check("pass")
        manifest["checks"]["tests"]["exit_code"] = 1
        self.assertTrue(validate(self.policy, manifest, self.out, self.head))

    def test_missing_exit_code(self):
        manifest, _ = self.run_check("pass")
        del manifest["checks"]["tests"]["exit_code"]
        self.assertTrue(validate(self.policy, manifest, self.out, self.head))

    def test_false_is_not_zero(self):
        manifest, _ = self.run_check("pass")
        manifest["checks"]["tests"]["exit_code"] = False
        self.assertTrue(validate(self.policy, manifest, self.out, self.head))

if __name__ == "__main__":
    unittest.main()

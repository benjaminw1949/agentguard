import hashlib
import json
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

    def test_output_under_checkout_alias(self):
        alias = self.base / "REPO"
        if not alias.exists():
            alias = self.repo
        self.assertTrue(alias.samefile(self.repo))
        (self.repo / ".gitignore").write_text("results/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore results")
        head = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "outside the checkout"):
            collect(self.repo, alias / "results" / "nested", "tests", head,
                    [sys.executable, "-c", "pass"])
        self.assertFalse((self.repo / "results").exists())

    def test_stable_probe_arguments_across_revisions(self):
        probe = b"""import sys
from product import args

def observe():
    return str(args == sys.argv == ['repro.py'] and
               sys.orig_argv[1:] == ['-I', '-B', 'repro.py'])
"""
        (self.repo / "repro.py").write_bytes(probe)
        (self.repo / "product.py").write_text("import sys\nargs = sys.argv.copy()\n")
        policy = dict(check="tests", run="trial", expected="True", defect="False",
                      probe_sha256=hashlib.sha256(probe).hexdigest())
        for revision in ("one", "two"):
            (self.repo / "tracked.txt").write_text(revision)
            self.git("add", ".")
            self.git("commit", "-qm", revision)
            head = self.git("rev-parse", "HEAD")
            out = self.base / revision
            _, code = collect(self.repo, out, "tests", head, [], repro_policy=policy)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads((out / "check.log").read_bytes())["commit"], head)

    def test_duplicate_options_never_run_probe(self):
        probe = b"from pathlib import Path\nPath('../ran').touch()\ndef observe(): return 'ok'\n"
        (self.repo / "repro.py").write_bytes(probe)
        self.git("add", "repro.py")
        self.git("commit", "-qm", "probe")
        policy = dict(check="tests", run="trial", expected="ok", defect="bad",
                      probe_sha256=hashlib.sha256(probe).hexdigest())
        good, bad = self.base / "good.json", self.base / "bad.json"
        good.write_text(json.dumps(policy))
        bad.write_text(json.dumps(policy | dict(probe_sha256="0"*64)))
        for option, wrong in [("--repo", self.base), ("--output", self.base / "other"),
                              ("--check", "other"), ("--expected-commit", self.head),
                              ("--repro-policy", bad), ("--timeout", "1")]:
            with self.subTest(option=option):
                out = self.base / option
                result = subprocess.run([
                    sys.executable, "-m", "agentguard.collect", f"{option}={wrong}",
                    "--repo", self.repo, "--output", out, "--check", "tests",
                    "--expected-commit", self.git("rev-parse", "HEAD"),
                    "--repro-policy", good, "--timeout", "300"],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("duplicate option", result.stderr)
                self.assertFalse(out.exists())
                self.assertFalse((self.base / "other").exists())
                self.assertFalse((self.base / "ran").exists())

    def test_repo_abbreviation_and_command_arguments(self):
        result = subprocess.run([
            sys.executable, "-m", "agentguard.collect", "--rep", self.repo,
            "--output", self.out, "--check", "tests", "--expected-commit", self.head,
            "--", sys.executable, "-c", "import sys; print(sys.argv[1:])", "--check", "other"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("['--check', 'other']", (self.out / "check.log").read_text())

    def test_output_link_never_creates_target(self):
        target = self.base / "outside"
        self.out.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.run_check("pass")
        self.assertFalse(target.exists())

    def test_never_overwrite_manifest_link(self):
        source = self.base / "protected"
        source.write_text("original")
        with self.assertRaises(FileExistsError):
            self.run_check("from pathlib import Path; Path('../out/manifest.json').symlink_to('../protected')")
        self.assertEqual(source.read_text(), "original")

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

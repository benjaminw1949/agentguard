"""Verify packaged commands from outside the source tree using temporary Git fixtures."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", required=True, type=Path)
    args = parser.parse_args()
    bin_dir = args.bin_dir.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="agentguard-smoke-") as tmp:
        base = Path(tmp)
        repo = base / "target"
        repo.mkdir()
        tests = repo / "tests"
        tests.mkdir()
        (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        def git(*argv):
            return subprocess.check_output(["git", "-C", str(repo), *argv], text=True).strip()
        git("init", "-q")
        git("config", "user.name", "Smoke Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "commit.gpgsign", "false")
        policy = base / "policy.json"
        policy.write_text(json.dumps({"required_checks": ["unit-tests"], "require_commit": True, "require_exit_code": True}))
        cases = {
            "real": ("import unittest\nclass Sample(unittest.TestCase):\n    def test_sum(self): self.assertEqual(2+2,4)\n", 0),
            "empty": ("# No tests\n", 1),
            "skipped": ("import unittest\nclass Sample(unittest.TestCase):\n    @unittest.skip('fixture')\n    def test_skip(self): pass\n", 1),
        }
        for name, (source, expected) in cases.items():
            (tests / "test_sample.py").write_text(source)
            git("add", ".")
            git("commit", "-qm", name)
            head = git("rev-parse", "HEAD")
            out = base / name
            collected = subprocess.run([str(bin_dir / "agentguard-collect"), "--repo", str(repo), "--output", str(out), "--check", "unit-tests", "--expected-commit", head, "--", str(bin_dir / "agentguard-test"), "--start-directory", "tests"], cwd=base)
            if collected.returncode != expected:
                raise RuntimeError(f"{name}: collection returned {collected.returncode}, expected {expected}")
            validated = subprocess.run([str(bin_dir / "agentguard"), "--policy", str(policy), "--evidence", str(out / "manifest.json"), "--root", str(out), "--expected-commit", head], cwd=base)
            if validated.returncode != expected:
                raise RuntimeError(f"{name}: validation returned {validated.returncode}, expected {expected}")
            print(f"INSTALLED_SMOKE {name}: PASS", flush=True)
            if name == "real":
                second = base / "second"
                subprocess.run([str(bin_dir / "agentguard-collect"), "--repo", str(repo), "--output", str(second), "--check", "second-check", "--expected-commit", head, "--", str(bin_dir / "agentguard-test"), "--start-directory", "tests"], cwd=base, check=True)
                combined_policy = base / "combined-policy.json"
                combined_policy.write_text(json.dumps({"required_checks": ["unit-tests", "second-check"], "require_commit": True, "require_exit_code": True}))
                combined = base / "combined"
                subprocess.run([str(bin_dir / "agentguard-merge"), "--input", str(out), "--input", str(second), "--output", str(combined), "--policy", str(combined_policy), "--expected-commit", head], cwd=base, check=True)
                subprocess.run([str(bin_dir / "agentguard"), "--policy", str(combined_policy), "--evidence", str(combined / "manifest.json"), "--root", str(combined), "--expected-commit", head], cwd=base, check=True)
                print("INSTALLED_SMOKE merge: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

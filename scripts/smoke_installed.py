"""Verify packaged commands from outside the source tree using temporary Git fixtures."""
import argparse
import hashlib
import json
import os
import subprocess
import sysconfig
import tempfile
from pathlib import Path


def installed_command(bin_dir, name, *, windows=None):
    """Resolve only a launcher in the supplied scripts directory."""
    if windows is None:
        windows = os.name == "nt"
    launcher = bin_dir / (name + (".exe" if windows else ""))
    if not launcher.is_file():
        raise FileNotFoundError(f"Missing installed command: {launcher.name}")
    return str(launcher)


def smoke_noca_audit(base, *command):
    page = base / "private-events.json"
    raw = b'{"events":[{"seq":1,"kind":"audit","data":{"note":"private-payload"}}]}'
    page.write_bytes(raw)

    def run(*extra):
        result = subprocess.run([*command, "--events", str(page), *extra], cwd=base,
                                capture_output=True, text=True)
        if "private" in result.stdout + result.stderr:
            raise RuntimeError("NOCA audit exposed input or arguments")
        return result

    valid = run()
    summary = json.loads(valid.stdout)
    if (valid.returncode != 0 or summary.get("event_count") != 1
            or summary.get("advisory_only") is not True or summary.get("authorization") is not False
            or summary.get("source_authenticity") != "unverified"
            or summary.get("completeness") != "unverified"):
        raise RuntimeError("unexpected NOCA audit summary")
    invalid_args = run("private-extra.json")
    if invalid_args.returncode != 2 or invalid_args.stdout:
        raise RuntimeError("NOCA audit argument handling failed")
    page.write_bytes(raw.replace(b"private-payload", b"\xed\xa0\x80"))
    invalid = run()
    if invalid.returncode != 1 or json.loads(invalid.stdout) != {
            "status": "INVALID_INPUT", "advisory_only": True, "authorization": False}:
        raise RuntimeError("NOCA audit accepted malformed UTF-8 or returned the wrong error")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", type=Path,
                        help="installed scripts directory (defaults to the active Python environment)")
    args = parser.parse_args()
    bin_dir = (args.bin_dir or Path(sysconfig.get_path("scripts"))).resolve(strict=True)
    commands = {name: installed_command(bin_dir, name) for name in (
        "agentguard", "agentguard-accept", "agentguard-collect",
        "agentguard-decision", "agentguard-merge", "agentguard-noca-audit", "agentguard-test",
    )}
    help_run = subprocess.run([commands["agentguard-accept"], "--help"], capture_output=True, text=True)
    if help_run.returncode != 0 or "--contract" not in help_run.stdout or "--evidence" in help_run.stdout:
        raise RuntimeError("agentguard-accept help failed:\n" + help_run.stdout + help_run.stderr)
    print("INSTALLED_SMOKE accept-help: PASS", flush=True)
    with tempfile.TemporaryDirectory(prefix="agentguard smoke ") as tmp:
        base = Path(tmp)
        advisory = subprocess.run([commands["agentguard-decision"], "--validation", "fail",
                                   "--action", "delete", "--risk", "high"], cwd=base,
                                  capture_output=True, text=True, check=True)
        result = json.loads(advisory.stdout)
        if result != {"advisory_only": True, "classification": "repair_evidence",
                      "source": "deterministic", "reason": "local_rules"}:
            raise RuntimeError("unexpected installed advisory result")
        rejected = subprocess.run([commands["agentguard-decision"], "--validation", "private-invalid"],
                                  cwd=base, capture_output=True, text=True)
        if rejected.returncode != 2 or "private-invalid" in rejected.stdout + rejected.stderr:
            raise RuntimeError("installed advisory argument privacy failed")
        print("INSTALLED_SMOKE advisory: PASS", flush=True)
        smoke_noca_audit(base, commands["agentguard-noca-audit"])
        print("INSTALLED_SMOKE noca-audit: PASS", flush=True)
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
            collected = subprocess.run([commands["agentguard-collect"], "--repo", str(repo), "--output", str(out), "--check", "unit-tests", "--expected-commit", head, "--", commands["agentguard-test"], "--start-directory", "tests"], cwd=base)
            if collected.returncode != expected:
                raise RuntimeError(f"{name}: collection returned {collected.returncode}, expected {expected}")
            validated = subprocess.run([commands["agentguard"], "--policy", str(policy), "--evidence", str(out / "manifest.json"), "--root", str(out), "--expected-commit", head], cwd=base)
            if validated.returncode != expected:
                raise RuntimeError(f"{name}: validation returned {validated.returncode}, expected {expected}")
            print(f"INSTALLED_SMOKE {name}: PASS", flush=True)
            if name == "real":
                second = base / "second"
                subprocess.run([commands["agentguard-collect"], "--repo", str(repo), "--output", str(second), "--check", "second-check", "--expected-commit", head, "--", commands["agentguard-test"], "--start-directory", "tests"], cwd=base, check=True)
                combined_policy = base / "combined-policy.json"
                combined_policy.write_text(json.dumps({"required_checks": ["unit-tests", "second-check"], "require_commit": True, "require_exit_code": True}))
                combined = base / "combined"
                subprocess.run([commands["agentguard-merge"], "--input", str(out), "--input", str(second), "--output", str(combined), "--policy", str(combined_policy), "--expected-commit", head], cwd=base, check=True)
                subprocess.run([commands["agentguard"], "--policy", str(combined_policy), "--evidence", str(combined / "manifest.json"), "--root", str(combined), "--expected-commit", head], cwd=base, check=True)
                print("INSTALLED_SMOKE merge: PASS", flush=True)
                sample = tests / "test_sample.py"
                contract = {
                    "contract_version": 1,
                    "commit": head,
                    "policy_sha256": hashlib.sha256(policy.read_bytes()).hexdigest(),
                    "required_checks": ["unit-tests"],
                    "source_bindings": {"tests/test_sample.py": hashlib.sha256(sample.read_bytes()).hexdigest()},
                    "commands": {"unit-tests": [commands["agentguard-test"], "--start-directory", "tests"]},
                }
                contract_path = base / "contract.json"
                contract_path.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
                accepted = base / "accepted"
                ran = subprocess.run([commands["agentguard-accept"], "--contract", str(contract_path),
                                      "--source", str(repo), "--policy", str(policy), "--output", str(accepted)],
                                     cwd=base, capture_output=True, text=True)
                if ran.returncode != 0:
                    raise RuntimeError("accept smoke failed:\n" + ran.stdout + ran.stderr)
                accepted_result = json.loads(ran.stdout)
                if accepted_result.get("status") != "PASS" or accepted_result.get("mode") != "execute":
                    raise RuntimeError("unexpected accept result: " + ran.stdout)
                sample.write_text(sample.read_text() + "\n# weakened\n", encoding="utf-8")
                rejected = subprocess.run([commands["agentguard-accept"], "--contract", str(contract_path),
                                           "--source", str(repo), "--policy", str(policy), "--output", str(base / "rejected")],
                                          cwd=base, capture_output=True, text=True)
                if rejected.returncode == 0 or '"status": "PASS"' in rejected.stdout:
                    raise RuntimeError("weakened accept smoke returned success:\n" + rejected.stdout + rejected.stderr)
                print("INSTALLED_SMOKE accept: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

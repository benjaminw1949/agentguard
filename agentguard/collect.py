"""Collect evidence from an explicitly approved command in a clean Git checkout."""
import argparse
import json
import re
import subprocess
from pathlib import Path

from .cli import COMMIT, digest

CHECK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE, timeout=30).strip()

def snapshot(repo):
    return git(repo, "rev-parse", "--verify", "HEAD"), git(repo, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none")

def collect(repo, output, name, expected_commit, command, timeout=300):
    if not isinstance(name, str) or not CHECK.fullmatch(name):
        raise ValueError("invalid check name")
    if not isinstance(expected_commit, str) or not COMMIT.fullmatch(expected_commit):
        raise ValueError("expected commit must be a full lowercase Git object ID")
    if not command or any(not isinstance(x, str) or not x for x in command):
        raise ValueError("an explicit command is required")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("timeout must be an integer from 1 to 3600 seconds")
    repo = repo.resolve(strict=True)
    if Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo:
        raise ValueError("repo must be the Git checkout root")
    output = output.resolve()
    if output.is_relative_to(repo):
        raise ValueError("evidence directory must be outside the checkout")
    head, dirty = snapshot(repo)
    if head != expected_commit or dirty:
        raise ValueError("refusing to run in dirty or unexpected checkout")
    output.mkdir(parents=True, exist_ok=False)
    log = output / "check.log"
    code = None
    problems = []
    with log.open("xb") as stream:
        try:
            code = subprocess.run(command, cwd=repo, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            problems.append("command timed out")
        except OSError:
            problems.append("command could not start")
    try:
        end_head, end_dirty = snapshot(repo)
        if end_head != head or end_dirty:
            problems.append("checkout changed during command")
    except (OSError, subprocess.SubprocessError):
        problems.append("checkout could not be rechecked")
    artifacts = []
    try:
        artifacts.append({"path": log.name, "sha256": digest(log)})
    except (OSError, ValueError):
        problems.append("log is unavailable or exceeds digest limit")
    if code != 0:
        problems.append("command did not exit successfully")
    passed = not problems
    manifest = {"commit": head, "checks": {name: {"status": "pass" if passed else "fail", "exit_code": code, "artifacts": artifacts, "problems": problems}}}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest, 0 if passed else 1

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--check", required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        manifest, code = collect(args.repo, args.output, args.check, args.expected_commit, command, args.timeout)
        print(json.dumps(manifest, indent=2))
        return code
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "FAIL", "errors": [str(exc)]}, indent=2))
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

"""Collect evidence from an explicitly approved command in a clean Git checkout."""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import _probe
from .cli import COMMIT, SHA256, artifact_path, digest, load

NONZERO = "command did not exit successfully"
CHECK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"duplicate option {option_string}")
        setattr(namespace, self.dest, values)


def within_directory(path, root):
    """Compare resolved ancestors by identity, including across case aliases."""
    identity = root.stat()
    for ancestor in (path, *path.parents):
        try:
            current = ancestor.stat()
        except FileNotFoundError:
            # A fresh collection destination may have several missing parents.
            continue
        if os.path.samestat(identity, current):
            return True
    return False


def destination(path):
    """Resolve only existing parents. Never create a dangling link's target."""
    if path.is_symlink():
        raise ValueError("symlink output")
    suffix = []
    while True:
        try:
            path.lstat()
        except FileNotFoundError:
            if path == path.parent or path.name == "..":
                raise ValueError("ambiguous output path")
            suffix.append(path.name)
            path = path.parent
        else:
            return path.resolve(strict=True).joinpath(*reversed(suffix))


def read_repro_policy(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("comparison policy must be a regular file")
    return load(path)


def check_repro_policy(policy):
    if set(policy) != {"check", "run", "probe_sha256", "expected", "defect"} or any(
            not _probe.valid_text(v)
            for v in policy.values()):
        raise ValueError("invalid comparison policy fields or values")
    if not CHECK.fullmatch(policy["check"]) or not CHECK.fullmatch(policy["run"]):
        raise ValueError("invalid check or run ID")
    if not SHA256.fullmatch(policy["probe_sha256"]) or policy["defect"] == policy["expected"]:
        raise ValueError("require a probe SHA-256 and distinct defect and expected values")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE, timeout=30).strip()

def snapshot(repo):
    return git(repo, "rev-parse", "--verify", "HEAD"), git(repo, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none")

def collect(repo, output, name, expected_commit, command, timeout=300, *, repro_policy=None):
    if not isinstance(name, str) or not CHECK.fullmatch(name):
        raise ValueError("invalid check name")
    if not isinstance(expected_commit, str) or not COMMIT.fullmatch(expected_commit):
        raise ValueError("expected commit must be a full lowercase Git object ID")
    if repro_policy is not None:
        check_repro_policy(repro_policy)
        if command or name != repro_policy["check"] or timeout != 300:
            raise ValueError("comparison requires matching check, default timeout and no command")
        command = [sys.executable, "-I", "-B", str(Path(_probe.__file__).resolve()),
                   name, repro_policy["run"], expected_commit, repro_policy["probe_sha256"],
                   _probe.policy_digest(repro_policy), json.dumps(repro_policy["expected"])]
    if not command or any(not isinstance(x, str) or not x for x in command):
        raise ValueError("an explicit command is required")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("timeout must be an integer from 1 to 3600 seconds")
    repo = repo.resolve(strict=True)
    if Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo:
        raise ValueError("repo must be the Git checkout root")
    output = destination(output)
    if within_directory(output, repo):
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
        log = artifact_path(output, log.name)
        if repro_policy is not None:
            if code in (0, 1):
                expected = _probe.expected_record(repro_policy, head, baseline=code == 1)
                with log.open("rb") as stream:
                    if stream.read(len(expected) + 1) != expected:
                        problems.append("unexpected probe output")
        artifacts.append({"path": log.name, "sha256": digest(log)})
    except (OSError, ValueError):
        problems.append("log is unavailable or exceeds digest limit")
    if code != 0:
        problems.append(NONZERO)
    passed = not problems
    manifest = {"commit": head, "checks": {name: {"status": "pass" if passed else "fail", "exit_code": code, "artifacts": artifacts, "problems": problems}}}
    if repro_policy is not None:
        manifest["runner"] = _probe.RUNNER
    with (output / "manifest.json").open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(manifest, indent=2) + "\n")
    return manifest, 0 if passed else 1

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", "--rep", "--re", "--r", action=Once, required=True, type=Path)
    parser.add_argument("--output", action=Once, required=True, type=Path)
    parser.add_argument("--check", action=Once, required=True)
    parser.add_argument("--expected-commit", action=Once, required=True)
    parser.add_argument("--timeout", action=Once, type=int)
    parser.add_argument("--repro-policy", action=Once, type=Path, help="run the reviewed repro.py probe instead of a command")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    timeout = 300 if args.timeout is None else args.timeout
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        policy = None
        if args.repro_policy:
            policy = read_repro_policy(args.repro_policy)
        manifest, code = collect(args.repo, args.output, args.check, args.expected_commit, command, timeout, repro_policy=policy)
        print(json.dumps(manifest, indent=2))
        return code
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "FAIL", "errors": [str(exc)]}, indent=2))
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

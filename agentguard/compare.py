"""Verify a specific defect and its correction across two collected revisions."""
import argparse
import hashlib
import json
from pathlib import Path

from . import _probe
from .cli import COMMIT, artifact_path, load, validate
from .collect import NONZERO, Once, check_repro_policy, read_repro_policy, within_directory


def verify_phase(root, commit, policy, baseline):
    manifest = load(artifact_path(root, "manifest.json"))
    name = policy["check"]
    checks = manifest.get("checks")
    if manifest.get("commit") != commit:
        raise ValueError("commit mismatch")
    if (set(manifest) != {"commit", "checks", "runner"} or manifest["runner"] != _probe.RUNNER
            or not isinstance(checks, dict) or set(checks) != {name}):
        raise ValueError("expected one matching comparison check and runner")
    item = checks[name]
    code = 1 if baseline else 0
    if (not isinstance(item, dict) or set(item) != {"status", "exit_code", "problems", "artifacts"}
            or type(item["exit_code"]) is not int or item["exit_code"] != code
            or item["status"] != ("fail" if baseline else "pass")
            or item["problems"] != ([NONZERO] if baseline else [])):
        raise ValueError("incomplete or unexpected check outcome")

    # Require the entire runner output, including the independently pinned context.
    expected = _probe.expected_record(policy, commit, baseline)
    if item["artifacts"] != [{"path": "check.log", "sha256": hashlib.sha256(expected).hexdigest()}]:
        raise ValueError("expected one log for the configured run, probe and observation")
    with artifact_path(root, "check.log").open("rb") as stream:
        if stream.read(len(expected) + 1) != expected:
            raise ValueError("log damaged or unexpected output")
    if not baseline:
        errors = validate({"required_checks": [name], "require_exit_code": True}, manifest, root, commit)
        if errors:
            raise ValueError(", ".join(errors))


def verify(policy, baseline, baseline_commit, candidate, candidate_commit):
    check_repro_policy(policy)
    if (not COMMIT.fullmatch(baseline_commit) or not COMMIT.fullmatch(candidate_commit)
            or len(baseline_commit) != len(candidate_commit) or baseline_commit == candidate_commit):
        raise ValueError("require distinct full Git IDs of the same format")
    if baseline.is_symlink() or candidate.is_symlink():
        raise ValueError("symlink evidence root")
    before, after = baseline.resolve(strict=True), candidate.resolve(strict=True)
    if within_directory(before, after) or within_directory(after, before):
        raise ValueError("require separate non-overlapping evidence directories")
    for phase, root, commit in [("baseline", before, baseline_commit), ("candidate", after, candidate_commit)]:
        try:
            verify_phase(root, commit, policy, phase == "baseline")
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError(f"{phase}: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--policy", action=Once, required=True, type=Path)
    for phase in ("baseline", "candidate"):
        parser.add_argument("--" + phase, action=Once, required=True, type=Path)
        parser.add_argument("--" + phase + "-commit", action=Once, required=True)
    args = parser.parse_args(argv)
    try:
        policy = read_repro_policy(args.policy)
        verify(policy, args.baseline, args.baseline_commit, args.candidate, args.candidate_commit)
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"status": "FAIL", "errors": [str(exc)]}))
        return 1
    print(json.dumps({"status": "PASS", "check": policy["check"], "run": policy["run"],
                      "baseline": args.baseline_commit, "candidate": args.candidate_commit}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

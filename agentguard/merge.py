"""Combine verified, same-commit evidence without modifying the inputs."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from .cli import COMMIT, MAX_ARTIFACT, MAX_JSON, artifact_path, load, validate
from .collect import CHECK, destination, within_directory

MAX_CHECKS = 64
MAX_FILES = 128
MAX_TOTAL = 256 * 1024 * 1024


def merge(sources, output, policy, expected_commit):
    if not COMMIT.fullmatch(expected_commit):
        raise ValueError("expected commit must be a full lowercase Git object ID")
    if not 2 <= len(sources) <= MAX_CHECKS:
        raise ValueError("provide 2 to 64 evidence directories")
    roots = [p.resolve(strict=True) for p in sources]
    if len(set(roots)) != len(roots):
        raise ValueError("duplicate input directory")
    if any(within_directory(a, b) or within_directory(b, a)
           for i, a in enumerate(roots) for b in roots[i + 1:]):
        raise ValueError("overlapping input directories")
    if any(p.is_symlink() for p in sources):
        raise ValueError("symlink input directory")
    output = destination(output)
    # A new output cannot contain an existing root.
    if output.exists() or any(within_directory(output, r) for r in roots):
        raise ValueError("output must be new and separate from inputs")
    required = policy.get("required_checks")
    if not isinstance(required, list) or not required or any(not isinstance(n, str) or not CHECK.fullmatch(n) for n in required) or len(set(required)) != len(required):
        raise ValueError("policy requires unique, canonical check names")
    inputs = {}
    for root in roots:
        manifest = load(artifact_path(root, "manifest.json"))
        if manifest.get("commit") != expected_commit:
            raise ValueError("input commit mismatch")
        records = manifest.get("checks")
        if not isinstance(records, dict) or not records:
            raise ValueError("input has no checks")
        for name, item in records.items():
            if not CHECK.fullmatch(name) or name in inputs or len(inputs) >= MAX_CHECKS:
                raise ValueError("invalid, duplicate or excessive checks")
            strict = {"required_checks": [name], "require_commit": True, "require_exit_code": True}
            errors = validate(strict, manifest, root, expected_commit)
            if errors:
                raise ValueError("; ".join(errors))
            inputs[name] = (root, item)
    if set(inputs) != set(required):
        raise ValueError("input check set must match policy exactly")
    checks = {}
    files = []
    for name in sorted(inputs):
        root, item = inputs[name]
        artifacts = []
        for entry in sorted(item["artifacts"], key=lambda entry: entry["path"]):
            if len(files) >= MAX_FILES:
                raise ValueError("too many artifacts")
            dest = f"check-{len(checks)+1:03d}/artifact-{len(artifacts)+1:03d}"
            files.append((artifact_path(root, entry["path"]), dest, entry["sha256"]))
            artifacts.append({"path": dest, "sha256": entry["sha256"]})
        checks[name] = {"status": "pass", "exit_code": 0, "artifacts": artifacts, "problems": []}
    result = {"commit": expected_commit, "checks": checks}
    encoded = (json.dumps(result, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_JSON:
        raise ValueError("combined manifest exceeds size limit")
    output.mkdir(parents=True, exist_ok=False)
    try:
        total = 0
        for source, relative, expected in files:
            dest = output / relative
            dest.parent.mkdir(exist_ok=True)
            h = hashlib.sha256()
            size = 0
            with source.open("rb") as src, dest.open("xb") as dst:
                for block in iter(lambda: src.read(65536), b""):
                    size += len(block)
                    total += len(block)
                    if size > MAX_ARTIFACT or total > MAX_TOTAL:
                        raise ValueError("combined artifact size limit exceeded")
                    h.update(block)
                    dst.write(block)
            if h.hexdigest() != expected:
                raise ValueError("artifact changed while copying")
        errors = validate(policy, result, output, expected_commit)
        if errors:
            raise ValueError("; ".join(errors))
        (output / "manifest.json").write_bytes(encoded)
    except Exception:
        shutil.rmtree(output)
        raise
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--expected-commit", required=True)
    args = parser.parse_args(argv)
    try:
        manifest = merge(args.input, args.output, load(args.policy), args.expected_commit)
        print(json.dumps({"status": "PASS", "checks": sorted(manifest["checks"])}, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"status": "FAIL", "errors": [str(exc)]}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

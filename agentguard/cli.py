"""Validate local engineering evidence against an explicit policy."""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

MAX_JSON = 1_048_576
MAX_ARTIFACT = 64 * 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result

def reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)

def load(path):
    with path.open("rb") as f:
        raw = f.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("JSON input exceeds size limit")
    value = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value

def artifact_path(root, name):
    if not isinstance(name, str) or not name or "\\" in name:
        raise ValueError("invalid artifact path")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != name or not path.parts:
        raise ValueError("noncanonical or unsafe artifact path")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("root is not a directory")
    for i in range(1, len(path.parts) + 1):
        if root.joinpath(*path.parts[:i]).is_symlink():
            raise ValueError("symlink not permitted")
    result = root.joinpath(*path.parts).resolve(strict=True)
    if not result.is_relative_to(root) or not result.is_file():
        raise ValueError("not a regular file inside evidence root")
    return result

def digest(path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            size += len(block)
            if size > MAX_ARTIFACT:
                raise ValueError("artifact exceeds size limit")
            h.update(block)
    return h.hexdigest()

def validate(policy, evidence, root, expected_commit=None):
    errors = []
    unknown = sorted(set(policy) - {"required_checks", "require_commit", "require_exit_code"})
    if unknown:
        return ["unknown policy keys: " + ", ".join(unknown)]
    required = policy.get("required_checks")
    checks = evidence.get("checks")
    if (not isinstance(required, list) or not required or
        any(not isinstance(x, str) or not x.strip() for x in required) or
        len(set(required)) != len(required)):
        return ["policy required_checks must be a nonempty list of unique names"]
    if not isinstance(checks, dict):
        return ["evidence checks must be an object"]
    if expected_commit is not None:
        if not COMMIT.fullmatch(expected_commit):
            return ["expected commit must be a full lowercase Git object ID"]
        if evidence.get("commit") != expected_commit:
            errors.append("commit mismatch")
    elif policy.get("require_commit") is True:
        errors.append("policy requires --expected-commit from a trusted source")
    if "require_commit" in policy and type(policy["require_commit"]) is not bool:
        errors.append("require_commit must be boolean")
    if "require_exit_code" in policy and type(policy["require_exit_code"]) is not bool:
        errors.append("require_exit_code must be boolean")
    root = root.resolve(strict=True)
    if not root.is_dir():
        return errors + ["root is not a directory"]
    for name in required:
        item = checks.get(name)
        if not isinstance(item, dict) or item.get("status") != "pass":
            errors.append(name + ": missing or non-pass status")
            continue
        if item.get("problems", []) != []:
            errors.append(name + ": declared problems or invalid problems list")
            continue
        if policy.get("require_exit_code") is True or "exit_code" in item:
            code = item.get("exit_code")
            if type(code) is not int or code != 0:
                errors.append(name + ": missing or nonzero integer exit code")
                continue
        artifacts = item.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            errors.append(name + ": missing artifacts")
            continue
        seen = set()
        for entry in artifacts:
            if not isinstance(entry, dict):
                errors.append(name + ": invalid artifact record")
                continue
            path, expected = entry.get("path"), entry.get("sha256")
            if not isinstance(path, str) or not isinstance(expected, str) or not SHA256.fullmatch(expected):
                errors.append(name + ": invalid path or SHA-256")
                continue
            if path in seen:
                errors.append(name + ": duplicate artifact path")
                continue
            seen.add(path)
            try:
                if digest(artifact_path(root, path)) != expected:
                    errors.append(name + ": digest mismatch: " + path)
            except (OSError, ValueError, RuntimeError) as exc:
                errors.append(name + ": invalid artifact: " + path + " (" + str(exc) + ")")
    return errors

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--expected-commit")
    args = parser.parse_args(argv)
    try:
        errors = validate(load(args.policy), load(args.evidence), args.root, args.expected_commit)
    except (OSError, ValueError, RuntimeError) as exc:
        errors = [str(exc)]
    print(json.dumps({"status": "FAIL" if errors else "PASS", "errors": errors}, indent=2))
    return 1 if errors else 0

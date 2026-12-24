"""Bind an external acceptance contract to policy bytes and source files.

Static binding does not execute commands and does not prove which command
produced an existing manifest. Live execution belongs to ``agentguard-accept``.
"""
import hashlib
from pathlib import Path

from .cli import COMMIT, MAX_JSON, SHA256, artifact_path, digest, parse_json
from .collect import CHECK, within_directory

KEYS = {"contract_version", "commit", "policy_sha256", "required_checks", "source_bindings", "commands"}


def read_bounded(path):
    """Read one regular file once. Reject symlinks and oversized input."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("input must be a regular file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("JSON input exceeds size limit")
    return raw


def _valid_checks(value):
    return (isinstance(value, list) and bool(value) and
            all(isinstance(item, str) and CHECK.fullmatch(item) for item in value) and
            len(set(value)) == len(value))


def _valid_argv(value):
    return isinstance(value, list) and bool(value) and all(isinstance(item, str) and item for item in value)


def _location_errors(contract_path, source):
    if contract_path is None or source is None:
        return ["acceptance contract requires a contract path and source checkout"], None, None
    path = Path(contract_path)
    root = Path(source)
    if path.is_symlink():
        return ["contract path must not be a symlink"], None, None
    try:
        resolved = path.resolve(strict=True)
        root = root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return [str(exc)], None, None
    if not resolved.is_file():
        return ["contract path must be a regular file"], None, None
    if not root.is_dir():
        return ["source is not a directory"], None, None
    if within_directory(resolved, root):
        return ["contract must be outside the source checkout"], None, None
    return [], resolved, root


def _binding_errors(contract, policy, policy_bytes, source, expected_commit, contract_path):
    located, _resolved, root = _location_errors(contract_path, source)
    if located:
        return located
    if type(policy_bytes) is not bytes:
        return ["policy bytes are required"]
    if not isinstance(contract, dict) or not isinstance(policy, dict):
        return ["contract and policy must be objects"]
    unknown = sorted(set(contract) - KEYS)
    missing = sorted(KEYS - set(contract))
    if unknown or missing:
        errors = []
        if unknown:
            errors.append("unknown contract keys: " + ", ".join(unknown))
        if missing:
            errors.append("missing contract keys: " + ", ".join(missing))
        return errors
    parsed_policy = parse_json(policy_bytes)
    errors = []
    if parsed_policy != policy:
        errors.append("policy object does not match policy bytes")
    version = contract["contract_version"]
    if type(version) is not int or version != 1:
        errors.append("contract_version must be integer 1")
    commit = contract["commit"]
    if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        errors.append("contract commit must be a full lowercase Git object ID")
    elif expected_commit != commit:
        errors.append("expected commit does not match contract commit")
    declared = contract["policy_sha256"]
    if not isinstance(declared, str) or not SHA256.fullmatch(declared):
        errors.append("policy_sha256 must be a lowercase SHA-256")
    elif hashlib.sha256(policy_bytes).hexdigest() != declared:
        errors.append("policy bytes do not match policy_sha256")
    required = contract["required_checks"]
    if not _valid_checks(required):
        errors.append("contract required_checks must be unique canonical names")
    elif parsed_policy.get("required_checks") != required:
        errors.append("policy required_checks must equal the contract list")
    bindings = contract["source_bindings"]
    if not isinstance(bindings, dict) or not bindings:
        errors.append("source_bindings must be a nonempty object")
    else:
        for rel, expected in bindings.items():
            if type(rel) is not str or type(expected) is not str or not SHA256.fullmatch(expected):
                errors.append("invalid source binding")
                continue
            try:
                if digest(artifact_path(root, rel)) != expected:
                    errors.append("source digest mismatch: " + rel)
            except (OSError, ValueError, RuntimeError) as exc:
                errors.append("invalid source binding: " + rel + " (" + str(exc) + ")")
    commands = contract["commands"]
    if not isinstance(commands, dict) or any(type(key) is not str for key in commands):
        errors.append("commands must be an object")
    elif _valid_checks(required) and set(commands) != set(required):
        errors.append("commands must match required_checks exactly")
    elif _valid_checks(required):
        for name in required:
            if not _valid_argv(commands[name]):
                errors.append(name + ": command must be a nonempty list of nonempty strings")
    return errors


def binding_errors(contract, policy, policy_bytes, source, expected_commit, contract_path):
    """Return fail-closed contract errors. An empty list means the binding holds."""
    try:
        return _binding_errors(contract, policy, policy_bytes, source, expected_commit, contract_path)
    except (OSError, ValueError, RuntimeError) as exc:
        return [str(exc)]

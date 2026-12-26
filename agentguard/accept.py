"""Run the commands in an external acceptance contract, then validate their fresh evidence.

The contract supplies the commit, policy binding and commands. This command does not
accept a manifest path, a replacement command or a timeout override.
"""
import argparse
import json
import subprocess
from pathlib import Path

from .cli import MAX_JSON, load, parse_json, validate
from .collect import Once, collect, destination, git, snapshot, within_directory
from .contract import binding_errors, read_bounded
from .merge import merge


def _require_clean(source, commit):
    source = Path(source).resolve(strict=True)
    toplevel = Path(git(source, "rev-parse", "--show-toplevel")).resolve()
    if toplevel != source:
        raise ValueError("source must be the Git checkout root")
    head, dirty = snapshot(source)
    if head != commit or dirty:
        raise ValueError("refusing to accept a dirty or unexpected checkout")
    return source


def _manifest(path):
    if path.is_symlink():
        raise ValueError("symlink manifest")
    return load(path)


def _write_result(output, payload):
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_JSON:
        raise ValueError("acceptance result exceeds size limit")
    with (output / "acceptance.json").open("xb") as stream:
        stream.write(encoded)


def _finish(output, commit, checks, errors):
    status = "PASS" if not errors else "FAIL"
    payload = {"status": status, "errors": errors, "mode": "execute", "commit": commit, "checks": checks}
    _write_result(output, payload)
    return payload, 0 if status == "PASS" else 1


def accept(contract_path, source, policy_path, output, *, timeout=300):
    """Collect contract commands in a clean checkout and validate only that new evidence."""
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("timeout must be an integer from 1 to 3600 seconds")
    contract_path = Path(contract_path)
    policy_path = Path(policy_path)
    contract_bytes = read_bounded(contract_path)
    policy_bytes = read_bounded(policy_path)
    contract = parse_json(contract_bytes)
    policy = parse_json(policy_bytes)
    commit = contract.get("commit") if isinstance(contract, dict) else None
    if not isinstance(commit, str):
        commit = None
    errors = binding_errors(contract, policy, policy_bytes, source, commit, contract_path)
    if errors:
        raise ValueError("; ".join(errors))
    source = _require_clean(source, contract["commit"])
    output = destination(output)
    if output.exists() or within_directory(output, source):
        raise ValueError("output must be a new directory outside the checkout")
    resolved_contract = contract_path.resolve(strict=True)
    resolved_policy = policy_path.resolve(strict=True)
    if any(path == output or output in path.parents for path in (resolved_contract, resolved_policy)):
        raise ValueError("contract and policy must not be inside the acceptance output")
    checks = list(contract["required_checks"])
    commands = {name: list(contract["commands"][name]) for name in checks}
    output.mkdir(parents=True, exist_ok=False)
    (output / "checks").mkdir()
    produced = {}
    run_errors = []
    for name in checks:
        check_output = output / "checks" / name
        try:
            _manifest_obj, code = collect(source, check_output, name, contract["commit"], commands[name], timeout)
            produced[name] = check_output
            if code != 0:
                run_errors.append(name + ": command evidence is not a pass")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            run_errors.append(name + ": " + str(exc))
    # Rebind the original contract and policy bytes. A file replaced during the
    # run must not supply a new binding set that matches the mutated tree.
    recheck = []
    try:
        if read_bounded(contract_path) != contract_bytes:
            recheck.append("contract bytes changed during acceptance")
    except (OSError, ValueError, RuntimeError) as exc:
        recheck.append("contract could not be reread (" + str(exc) + ")")
    try:
        if read_bounded(policy_path) != policy_bytes:
            recheck.append("policy bytes changed during acceptance")
    except (OSError, ValueError, RuntimeError) as exc:
        recheck.append("policy could not be reread (" + str(exc) + ")")
    recheck.extend(binding_errors(contract, policy, policy_bytes, source, contract["commit"], contract_path))
    try:
        _require_clean(source, contract["commit"])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        recheck.append(str(exc))
    errors = run_errors + recheck
    if not errors:
        try:
            if len(checks) == 1:
                evidence_root = produced[checks[0]]
                evidence = _manifest(evidence_root / "manifest.json")
            else:
                evidence_root = output / "merged"
                merge([produced[name] for name in checks], evidence_root, policy, contract["commit"])
                evidence = _manifest(evidence_root / "manifest.json")
            errors.extend(validate(policy, evidence, evidence_root, contract["commit"],
                                   contract=contract, source=source, policy_bytes=policy_bytes,
                                   contract_path=contract_path))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            errors.append(str(exc))
    return _finish(output, contract["commit"], checks, errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", action=Once, required=True, type=Path)
    parser.add_argument("--source", action=Once, required=True, type=Path)
    parser.add_argument("--policy", action=Once, required=True, type=Path)
    parser.add_argument("--output", action=Once, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        payload, code = accept(args.contract, args.source, args.policy, args.output)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "FAIL", "errors": [str(exc)]}, indent=2))
        return 1
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

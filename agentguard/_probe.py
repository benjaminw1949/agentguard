"""Fixed comparison runner. Execute as an isolated script in the target checkout."""
import hashlib
import json
import sys
from pathlib import Path

RUNNER = "repro.py:observe/v2"


def valid_text(value):
    # JSON combines escaped UTF-16 surrogate pairs into a single scalar.
    # Reject surrogate code points before encoding, along with other values
    # outside the policy's printable observation domain.
    return type(value) is str and 1 <= len(value) <= 256 and value.isprintable()


def policy_digest(policy):
    if not all(valid_text(v) for v in policy.values()):
        raise ValueError("invalid comparison policy text")
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode("ascii")).hexdigest()


def record(check, run, commit, source_hash, policy_hash, expected, observed):
    if not valid_text(expected) or not valid_text(observed):
        raise ValueError("invalid observation")
    data = dict(runner=RUNNER, check=check, run=run, commit=commit,
                probe_sha256=source_hash, policy_sha256=policy_hash, expected=expected, observed=observed,
                outcome="equal" if observed == expected else "mismatch")
    return (json.dumps(data, sort_keys=True) + "\n").encode("ascii")


def expected_record(policy, commit, baseline):
    return record(policy["check"], policy["run"], commit, policy["probe_sha256"],
                  policy_digest(policy), policy["expected"],
                  policy["defect" if baseline else "expected"])


def main():
    check, run, commit, source_hash, policy_hash, encoded = sys.argv[1:]
    expected = json.loads(encoded)
    path = Path("repro.py")
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid probe")
    with path.open("rb") as stream:
        source = stream.read(65537)
    if len(source) > 65536 or hashlib.sha256(source).hexdigest() != source_hash:
        raise ValueError("unexpected probe source")
    # Keep collection metadata out of probe and application argument parsing.
    sys.argv = [str(path)]
    sys.orig_argv = [sys.executable, "-I", "-B", str(path)]
    sys.path.insert(0, str(Path.cwd()))
    namespace = {"__name__": "repro", "__file__": str(path.resolve())}
    exec(compile(source, str(path), "exec"), namespace)
    observed = namespace["observe"]()
    sys.stdout.buffer.write(record(check, run, commit, source_hash, policy_hash, expected, observed))
    return 0 if observed == expected else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        print("Probe did not complete", file=sys.stderr)
        code = 2
    sys.exit(code)

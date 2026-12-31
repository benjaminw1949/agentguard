"""Summarize a saved NOCA event page without executing or authorizing actions."""
import argparse
import hashlib
import json
import stat
from pathlib import Path

from .cli import MAX_JSON, parse_json
from .collect import Once

UPSTREAM_REVISION = "aed0646b0ff4baab6210825a62e873c46b3a8e36"
KNOWN_KINDS = ("audit", "created", "runner_acquired", "cleanup", "request_queued",
               "response_recorded", "request_superseded", "model_request_started",
               "progress")


def summarize(raw):
    # Bound bytes first. The JSON byte decoder also accepts UTF-16/32 and surrogates.
    if len(raw) > MAX_JSON:
        raise ValueError("JSON input exceeds size limit")
    document = parse_json(raw.decode("utf-8"))
    # Managed Go CLI prints the data object; native CLI prints an envelope.
    if set(document) == {"events"}:
        page = document
    elif (set(document) == {"command", "task_id", "ok", "data"}
          and document["command"] == "events"
          and document["ok"] is True
          and isinstance(document["task_id"], str)
          and document["task_id"]):
        page = document["data"]
    else:
        raise ValueError("invalid event envelope")
    if not isinstance(page, dict) or set(page) != {"events"}:
        raise ValueError("invalid event page")
    events = page["events"]
    if not isinstance(events, list) or len(events) > 1000:
        raise ValueError("invalid event list")
    counts = dict.fromkeys(KNOWN_KINDS, 0)
    unknown = 0
    first = previous = None
    for event in events:
        if not isinstance(event, dict) or set(event) != {"seq", "kind", "data"}:
            raise ValueError("invalid event record")
        seq, kind = event["seq"], event["kind"]
        if (type(seq) is not int or not 0 < seq <= 2**63 - 1
                or (previous is not None and seq <= previous)
                or not isinstance(kind, str) or not kind
                or not isinstance(event["data"], dict)):
            raise ValueError("invalid event fields or ordering")
        if first is None:
            first = seq
        previous = seq
        if kind in counts:
            counts[kind] += 1
        else:
            unknown += 1
    return {
        "schema": "agentguard.noca-audit-summary/v1",
        "upstream_reference_revision": UPSTREAM_REVISION,
        "advisory_only": True, "authorization": False,
        "completeness": "unverified", "source_authenticity": "unverified",
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "event_count": len(events), "first_seq": first, "last_seq": previous,
        "known_kind_counts": counts, "unknown_kind_count": unknown,
    }


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid NOCA audit arguments. Use --help.\n")


def main(argv=None):
    parser = PrivateParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--events", action=Once, required=True, type=Path,
                        help="local saved NOCA event page (JSON)")
    args = parser.parse_args(argv)
    try:
        path = args.events
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("not a regular file")
        with path.open("rb") as stream:
            raw = stream.read(MAX_JSON + 1)
        result = summarize(raw)
    except (OSError, ValueError, RecursionError):
        # Never echo a path, untrusted event payload, or exception details.
        print(json.dumps({"status": "INVALID_INPUT", "advisory_only": True,
                          "authorization": False}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

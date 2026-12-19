"""Optional advisory classification. Never validates evidence or grants authority."""
import argparse
import http.client
import json
import math
import os
from typing import Protocol

from agentguard.cli import reject_constant, unique_pairs

FIELDS = {
    "validation": ("pass", "fail", "unknown"),
    "action": ("read", "write", "delete", "unknown"),
    "risk": ("low", "high", "unknown"),
}
CLASSIFICATIONS = ("inspect_evidence", "manual_review", "repair_evidence")
MODEL = "nvidia/nemotron-3.5-decision-8b"
HOST = "integrate.api.nvidia.com"
MAX_RESPONSE = 16384


def sanitize(state):
    if type(state) is not dict or set(state) != set(FIELDS):
        raise ValueError("invalid enum state")
    if any(type(state[k]) is not str or state[k] not in values
           for k, values in FIELDS.items()):
        raise ValueError("invalid enum state")
    return {k: state[k] for k in FIELDS}


def fallback(state):
    if state["validation"] == "fail":
        return "repair_evidence"
    if state == {"validation": "pass", "action": "read", "risk": "low"}:
        return "inspect_evidence"
    return "manual_review"


class Adapter(Protocol):
    def classify(self, state: dict, timeout: float) -> str: ...


class NemotronDecision:
    """Fixed HTTPS destination; no redirects, environment proxies or retries."""

    def classify(self, state, timeout):
        state = sanitize(state)
        key = os.environ.get("NVIDIA_API_KEY", "")
        if not key or any(ord(c) < 33 or ord(c) > 126 for c in key):
            raise ValueError("credential unavailable")
        payload = {"model": MODEL, "state": json.dumps(state, sort_keys=True),
                   "questions": {"routine": {
                       "type": "noul",
                       "instructions": "Does this state warrant routine evidence inspection?",
                       "criteria": {"true": "Validation pass, read action, low risk.",
                                    "false": "Any other state requires manual review."}}}}
        connection = http.client.HTTPSConnection(HOST, timeout=timeout)
        try:
            connection.request("POST", "/v1/systemone", json.dumps(payload),
                               {"Authorization": "Bearer " + key,
                                "Content-Type": "application/json", "Accept": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("service unavailable")
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError("response too large")
            data = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
            if data["model"] != MODEL:
                raise ValueError("unexpected model")
            answer = data["answers"]["routine"]
            probability = answer["noul"]
            if (answer["type"] != "noul" or type(probability) not in (int, float)
                    or not math.isfinite(probability) or not 0 <= probability <= 1):
                raise ValueError("invalid answer")
            return "inspect_evidence" if probability >= 0.95 else "manual_review"
        finally:
            connection.close()


def decide(state, provider="deterministic", allow_network=False, timeout=5.0, adapter=None):
    state = sanitize(state)
    if provider not in ("deterministic", "nemotron") or type(allow_network) is not bool:
        raise ValueError("invalid decision options")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 30:
        raise ValueError("invalid timeout")
    classification, source, reason = fallback(state), "deterministic", "local_rules"
    # Only routine inspection can be escalated. Keep local decisions local.
    if provider == "nemotron" and classification == "inspect_evidence":
        reason = "network_disabled"
        if allow_network:
            try:
                candidate = (adapter if adapter is not None else NemotronDecision()).classify(
                    dict(state), timeout)
                if type(candidate) is not str or candidate not in CLASSIFICATIONS:
                    raise ValueError("unknown classification")
                classification, source, reason = candidate, "nemotron", "advisory_response"
            except Exception:
                # Provider text, headers, credentials and exception details are never output.
                reason = "adapter_unavailable"
    return {"advisory_only": True, "classification": classification,
            "source": source, "reason": reason}


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "invalid decision arguments; use --help\n")


def main(argv=None):
    parser = PrivateParser(description=__doc__, allow_abbrev=False)
    for field, values in FIELDS.items():
        parser.add_argument("--" + field, choices=values, required=True)
    parser.add_argument("--provider", choices=("deterministic", "nemotron"), default="deterministic")
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    try:
        result = decide({k: getattr(args, k) for k in FIELDS}, args.provider,
                        args.allow_network, args.timeout)
    except ValueError:
        parser.error("invalid options")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

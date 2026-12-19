import contextlib
import copy
import io
import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agentguard.cli import validate
from agentguard.decision import (CLASSIFICATIONS, HOST, MAX_RESPONSE, MODEL,
                                NemotronDecision, decide, main, sanitize)

STATE = {"validation": "pass", "action": "read", "risk": "low"}
SECRET = "private-value-never-print"


def response(probability=0.99):
    return {"model": MODEL, "answers": {"routine": {"type": "noul", "noul": probability}},
            "usage": {"input_tokens": 12, "output_tokens": 1}}


class DecisionTests(unittest.TestCase):
    def test_default_and_opt_in_are_offline(self):
        with patch("agentguard.decision.http.client.HTTPSConnection") as connect:
            self.assertEqual(decide(STATE)["classification"], "inspect_evidence")
            self.assertEqual(decide(STATE, "nemotron")["reason"], "network_disabled")
            decide(STATE, allow_network=True)
            connect.assert_not_called()

    def test_advisory_does_not_execute_or_change_permissions(self):
        with patch("subprocess.Popen", side_effect=AssertionError("execution forbidden")), patch(
                "os.chmod", side_effect=AssertionError("permission changes forbidden")):
            self.assertTrue(decide(STATE)["advisory_only"])
            adapter = Mock()
            adapter.classify.return_value = "manual_review"
            self.assertEqual(decide(STATE, "nemotron", True, adapter=adapter)["classification"],
                             "manual_review")

    def test_fallback_all_enum_combinations_and_model_cannot_soften(self):
        for validation, action, risk in itertools.product(
                ("pass", "fail", "unknown"), ("read", "write", "delete", "unknown"),
                ("low", "high", "unknown")):
            state = dict(validation=validation, action=action, risk=risk)
            local = decide(state)
            expected = ("repair_evidence" if validation == "fail" else
                        "inspect_evidence" if state == STATE else "manual_review")
            self.assertEqual(local["classification"], expected)
            adapter = Mock()
            adapter.classify.return_value = "inspect_evidence"
            result = decide(state, "nemotron", True, adapter=adapter)
            self.assertEqual(result["classification"], expected)
            if state == STATE:
                adapter.classify.assert_called_once_with(STATE, 5.0)
                self.assertEqual((result["source"], result["reason"]),
                                 ("nemotron", "advisory_response"))
            else:
                adapter.classify.assert_not_called()
                self.assertEqual(result, local)

    def test_unknown_classification_and_failures_fall_back_privately(self):
        for error in (TimeoutError(SECRET), OSError(SECRET), ValueError(SECRET)):
            adapter = Mock()
            adapter.classify.side_effect = error
            result = decide(STATE, "nemotron", True, adapter=adapter)
            self.assertEqual(result["reason"], "adapter_unavailable")
            self.assertEqual(result["classification"], "inspect_evidence")
            self.assertNotIn(SECRET, json.dumps(result))
        for unknown in (SECRET, None, [], {"classification": "inspect_evidence"}):
            adapter = Mock()
            adapter.classify.return_value = unknown
            self.assertEqual(decide(STATE, "nemotron", True, adapter=adapter)["reason"], "adapter_unavailable")

    def test_invalid_state_never_reaches_adapter(self):
        for state in (None, [], {**STATE, "prompt": SECRET}, {**STATE, "risk": SECRET},
                      {**STATE, "validation": True}, {"action": "read"}):
            adapter = Mock()
            with self.assertRaisesRegex(ValueError, "invalid enum state"):
                decide(state, "nemotron", True, adapter=adapter)
            adapter.classify.assert_not_called()

    def test_invalid_options(self):
        for timeout in (0, -1, 31, float("nan"), float("inf"), True, "5"):
            with self.assertRaises(ValueError):
                decide(STATE, timeout=timeout)
        with self.assertRaises(ValueError):
            decide(STATE, provider=SECRET)
        with self.assertRaises(ValueError):
            decide(STATE, allow_network=1)

    def call_transport(self, raw, status=200, failure=None):
        connection = Mock()
        connection.getresponse.return_value.status = status
        connection.getresponse.return_value.read.return_value = raw
        if failure:
            connection.getresponse.side_effect = failure
        with patch.dict("os.environ", {"NVIDIA_API_KEY": SECRET}), patch(
                "agentguard.decision.http.client.HTTPSConnection", return_value=connection) as connect:
            result = decide(STATE, "nemotron", True, timeout=0.25)
        connect.assert_called_once_with(HOST, timeout=0.25)
        connection.close.assert_called_once()
        self.assertNotIn(SECRET, json.dumps(result))
        return result, connection

    def test_official_wire_contract_sanitized_and_bounded(self):
        result, connection = self.call_transport(json.dumps(response()).encode())
        self.assertEqual(result["source"], "nemotron")
        args = connection.request.call_args.args
        self.assertEqual(args[:2], ("POST", "/v1/systemone"))
        payload = json.loads(args[2])
        self.assertEqual(set(payload), {"model", "state", "questions"})
        self.assertEqual(payload["model"], MODEL)
        self.assertEqual(json.loads(payload["state"]), STATE)
        self.assertNotIn(SECRET, args[2])
        self.assertEqual(args[3]["Authorization"], "Bearer " + SECRET)
        self.assertEqual(payload["questions"]["routine"]["type"], "noul")
        connection.getresponse.return_value.read.assert_called_once_with(MAX_RESPONSE + 1)
        result, _ = self.call_transport(json.dumps(response(0.94)).encode())
        self.assertEqual(result["classification"], "manual_review")

    def test_inclusive_threshold(self):
        result, _ = self.call_transport(json.dumps(response(0.95)).encode())
        self.assertEqual(result["classification"], "inspect_evidence")
        self.assertEqual(result["source"], "nemotron")

    def test_malformed_response(self):
        cases = [b"not json " + SECRET.encode(), b"[]", b"{}", b"null",
                 b"x" * (MAX_RESPONSE + 1), b'{"model":1,"model":2}']
        for value in (None, True, -0.1, 1.1, "yes", float("nan"), float("inf")):
            cases.append(json.dumps(response(value)).encode())
        for mutation in ({"model": "unknown"}, {"answers": {"routine": {"type": "unknown", "noul": 1}}}):
            cases.append(json.dumps({**response(), **mutation}).encode())
        for raw in cases:
            with self.subTest(raw=raw[:50]):
                self.assertEqual(self.call_transport(raw)[0]["reason"], "adapter_unavailable")

    def test_http_errors_no_redirect_and_timeout(self):
        for status in (301, 302, 400, 401, 403, 429, 500):
            result, connection = self.call_transport(SECRET.encode(), status)
            self.assertEqual(result["reason"], "adapter_unavailable")
            connection.getresponse.return_value.read.assert_not_called()
            connection.request.assert_called_once()
        self.assertEqual(self.call_transport(b"", failure=TimeoutError(SECRET))[0]["reason"],
                         "adapter_unavailable")

    def test_missing_or_bad_key_never_connects(self):
        for key in ("", "bad\r\nkey", "nonascii\u2603"):
            with patch.dict("os.environ", {"NVIDIA_API_KEY": key}), patch(
                    "agentguard.decision.http.client.HTTPSConnection") as connect:
                self.assertEqual(decide(STATE, "nemotron", True)["reason"], "adapter_unavailable")
                connect.assert_not_called()

    def test_cli_privacy_and_exit_semantics(self):
        base = ["--validation", "fail", "--action", "delete", "--risk", "high"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(base), 0)
        self.assertEqual(json.loads(out.getvalue())["classification"], "repair_evidence")
        for extra in (["--risk", SECRET], ["--unknown", SECRET], ["--timeout", SECRET],
                      ["--timeout", "nan"], ["--provider", SECRET]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit) as caught:
                    main(base + extra)
            self.assertEqual(caught.exception.code, 2)
            self.assertNotIn(SECRET, out.getvalue() + err.getvalue())

    def test_core_validation_stays_independent(self):
        root = Path(__file__).resolve().parents[1] / "examples"
        policy = json.loads((root / "policy.json").read_text())
        evidence = json.loads((root / "evidence.json").read_text())
        before = copy.deepcopy(evidence)
        with patch("agentguard.decision.NemotronDecision.classify", side_effect=AssertionError("core must stay offline")):
            self.assertEqual(validate(policy, evidence, root), [])
            evidence["checks"][next(iter(evidence["checks"]))]["status"] = "fail"
            self.assertTrue(validate(policy, evidence, root))
            decide(STATE)
            self.assertTrue(validate(policy, evidence, root))
        self.assertNotEqual(evidence, before)

    def test_module_command(self):
        result = subprocess.run([sys.executable, "-m", "agentguard.decision", "--validation", "unknown",
                                 "--action", "unknown", "--risk", "unknown"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(json.loads(result.stdout)["advisory_only"])

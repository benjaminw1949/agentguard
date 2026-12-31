import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentguard.cli import validate
from agentguard.noca_audit import summarize


BAD_UTF8 = b'{"events":[{"seq":1,"kind":"audit","data":{"private":"\xed\xa0\x80"}}]}'


def event(seq, kind="audit"):
    return {"seq": seq, "kind": kind, "data": {"private": "do not print"}}


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "agentguard.noca_audit", *args],
                          capture_output=True, text=True)


class NocaAuditTests(unittest.TestCase):
    def test_managed_event_page(self):
        raw = json.dumps({"events": [event(2), event(7, "request_queued"),
                                     event(9, "private custom kind")]}).encode()
        result = summarize(raw)
        self.assertEqual(result["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["event_count"], 3)
        self.assertEqual(result["known_kind_counts"]["audit"], 1)
        self.assertEqual(result["unknown_kind_count"], 1)
        self.assertEqual((result["first_seq"], result["last_seq"]), (2, 9))
        self.assertEqual(result["completeness"], "unverified")
        self.assertEqual(result["source_authenticity"], "unverified")
        self.assertIs(result["advisory_only"], True)
        self.assertIs(result["authorization"], False)
        self.assertNotIn("private", json.dumps(result))

    def test_native_envelope_and_empty_page(self):
        result = summarize(b'{"command":"events","task_id":"private","ok":true,"data":{"events":[]}}')
        self.assertIsNone(result["last_seq"])
        self.assertEqual(result["event_count"], 0)
        self.assertNotIn("private", json.dumps(result))
        self.assertTrue(validate({"required_checks": ["tests"]}, result, Path.cwd()))

    def test_byte_limit_counts_utf8_bytes(self):
        raw = json.dumps({"events": [event(1, "café")]}, ensure_ascii=False).encode()
        page = raw.ljust(1_048_576)
        self.assertEqual(summarize(page)["source_sha256"], hashlib.sha256(page).hexdigest())
        with self.assertRaises(ValueError):
            summarize(page + b" ")

    def test_event_count_limit(self):
        events = [event(n) for n in range(1, 1001)]
        self.assertEqual(summarize(json.dumps({"events": events}).encode())["event_count"], 1000)
        events.append(event(1001))
        with self.assertRaises(ValueError):
            summarize(json.dumps({"events": events}).encode())

    def test_sequence_limit(self):
        maximum = 2**63 - 1
        page = json.dumps({"events": [event(maximum)]}).encode()
        self.assertEqual(summarize(page)["last_seq"], maximum)
        with self.assertRaises(ValueError):
            summarize(json.dumps({"events": [event(maximum + 1)]}).encode())

    def test_strict_utf8(self):
        page = json.dumps({"events": [event(1)]})
        for raw in (BAD_UTF8, page.encode("utf-16"), page.encode("utf-32")):
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                summarize(raw)

    def test_reject_invalid_pages(self):
        for raw in [
            b'{"events":[],"events":[]}',
            b'{"events":[{"seq":1,"kind":"audit","data":{"value":NaN}}]}',
            b'{"events":[{"seq":1,"kind":"audit","data":{"k":1,"k":2}}]}',
            b'{"command":"events","task_id":"x","ok":false,"error":{}}',
            b'{"events":[{"seq":true,"kind":"audit","data":{}}]}',
            json.dumps({"events": [event(2), event(2)]}).encode(),
            json.dumps({"events": [event(9), event(2)]}).encode(),
            json.dumps({"events": [event(0)]}).encode(),
        ]:
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                summarize(raw)

    def test_module_cli_does_not_echo_payload_or_failure_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private-input.json"
            path.write_text(json.dumps({"events": [event(4)]}))
            good = run_cli("--events", str(path))
            self.assertEqual(good.returncode, 0)
            self.assertFalse(json.loads(good.stdout)["authorization"])
            self.assertNotIn("private", good.stdout + good.stderr)
            for raw in (b'{"private":true}', BAD_UTF8):
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    bad = run_cli("--events", str(path))
                    self.assertEqual(bad.returncode, 1)
                    self.assertEqual(json.loads(bad.stdout), {
                        "status": "INVALID_INPUT", "advisory_only": True, "authorization": False})
                    self.assertEqual(bad.stderr, "")

    def test_argument_errors_are_private(self):
        with tempfile.TemporaryDirectory() as directory:
            valid = Path(directory) / "private-page.json"
            invalid = Path(directory) / "private-invalid.json"
            valid.write_bytes(b'{"events":[]}')
            invalid.write_bytes(b'{}')
            for args in [
                ["--events", str(valid), str(invalid)],
                ["--events", str(valid), "--private-option"],
                ["--events", str(invalid), "--events", str(valid)],
                ["--events", str(invalid), f"--events={valid}"],
                ["--eve", str(valid)],
                ["--events"],
                [],
            ]:
                with self.subTest(args=args):
                    result = run_cli(*args)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertNotIn("private", result.stderr)
                    self.assertIn("--help", result.stderr)

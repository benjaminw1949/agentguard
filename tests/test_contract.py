import hashlib
import inspect
import io
import json
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from agentguard.accept import accept
from agentguard.accept import main as accept_main
from agentguard.cli import main as cli_main
from agentguard.cli import parse_json, validate
from agentguard.contract import binding_errors, read_bounded
from agentguard.decision import decide

SAMPLE = "def test_keep():\n    assert 2 + 2 == 4\n"
COMMIT = "0123456789abcdef0123" * 2
MUTATE = """
import hashlib, json, os, pathlib, signal, sys, time
kind, root, contract_path, policy_path, relative = sys.argv[1:]
root = pathlib.Path(root)
target = root / relative
if kind == "ignored":
    target.write_text("changed-during-run\\n")
elif kind == "delete":
    target.unlink()
elif kind == "swap-contract":
    target.write_text("changed-during-run\\n")
    contract = json.loads(pathlib.Path(contract_path).read_text())
    contract["source_bindings"][relative] = hashlib.sha256(target.read_bytes()).hexdigest()
    pathlib.Path(contract_path).write_text(json.dumps(contract) + "\\n")
elif kind == "policy":
    path = pathlib.Path(policy_path)
    path.write_bytes(path.read_bytes() + b"\\n")
elif kind == "tracked":
    target.write_text("changed-during-run\\n")
elif kind == "timeout":
    time.sleep(3)
elif kind == "signal":
    os.kill(os.getpid(), signal.SIGTERM)
elif kind == "fail":
    print("PASS")
    raise SystemExit(4)
elif kind == "ok":
    print("accepted")
elif kind == "mark":
    pathlib.Path(relative).write_text("ran\\n")
else:
    raise SystemExit("unknown kind")
"""


def write_json(path, value):
    raw = (json.dumps(value, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return raw


def invoke(entry, argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = entry(argv)
        except SystemExit as exc:
            code = exc.code if exc.code is not None else 0
    return code, stdout.getvalue(), stderr.getvalue()


class StaticContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.source = self.base / "source"
        (self.source / "tests").mkdir(parents=True)
        self.relative = "tests/test_sample.py"
        self.source_file = self.source / self.relative
        self.source_file.write_text(SAMPLE)
        self.ci_relative = "ci/workflow.yml"
        self.ci_file = self.source / self.ci_relative
        self.ci_file.parent.mkdir()
        self.ci_file.write_text("name: Evidence validation\n")
        self.commit = COMMIT
        self.policy_path = self.base / "policy.json"
        self.policy_raw = write_json(self.policy_path, {
            "required_checks": ["tests"], "require_commit": True, "require_exit_code": True})
        self.policy = parse_json(self.policy_raw)
        self.contract_path = self.base / "contract.json"
        self.evidence = self.base / "evidence"
        self.manifest = self.write_evidence()
        self.contract = self.contract_value()
        write_json(self.contract_path, self.contract)

    def source_digest(self, relative=None):
        relative = self.relative if relative is None else relative
        return hashlib.sha256((self.source / relative).read_bytes()).hexdigest()

    def contract_value(self, checks=None, commands=None, bindings=None, commit=None, policy_raw=None):
        checks = list(self.policy["required_checks"] if checks is None else checks)
        policy_raw = self.policy_raw if policy_raw is None else policy_raw
        if bindings is None:
            bindings = {self.relative: self.source_digest(), self.ci_relative: self.source_digest(self.ci_relative)}
        if commands is None:
            commands = {name: [sys.executable, "-c", "print('not-run')"] for name in checks}
        return {
            "contract_version": 1,
            "commit": self.commit if commit is None else commit,
            "policy_sha256": hashlib.sha256(policy_raw).hexdigest(),
            "required_checks": checks,
            "source_bindings": bindings,
            "commands": commands,
        }

    def write_evidence(self, *, status="pass", exit_code=0, problems=None, include_problems=True,
                       log_text="synthetic pass\n", commit=None, checks=None):
        self.evidence.mkdir(exist_ok=True)
        log = self.evidence / "check.log"
        log.write_text(log_text)
        digest = hashlib.sha256(log.read_bytes()).hexdigest()
        names = list(self.policy["required_checks"] if checks is None else checks)
        records = {}
        for name in names:
            item = {"status": status, "exit_code": exit_code,
                    "artifacts": [{"path": "check.log", "sha256": digest}]}
            if include_problems:
                item["problems"] = [] if problems is None else problems
            records[name] = item
        manifest = {"commit": self.commit if commit is None else commit, "checks": records}
        write_json(self.evidence / "manifest.json", manifest)
        return manifest

    def bound(self, contract=None, *, expected=None, policy=None, policy_bytes=None, source=None, path=None):
        return binding_errors(
            self.contract if contract is None else contract,
            self.policy if policy is None else policy,
            self.policy_raw if policy_bytes is None else policy_bytes,
            self.source if source is None else source,
            self.commit if expected is None else expected,
            self.contract_path if path is None else path)

    def validated(self, contract=None, evidence=None, **kwargs):
        return validate(
            self.policy if kwargs.get("policy") is None else kwargs["policy"],
            self.manifest if evidence is None else evidence,
            self.evidence,
            self.commit if kwargs.get("expected") is None else kwargs["expected"],
            contract=self.contract if contract is None else contract,
            source=self.source if kwargs.get("source") is None else kwargs["source"],
            policy_bytes=self.policy_raw if kwargs.get("policy_bytes") is None else kwargs["policy_bytes"],
            contract_path=self.contract_path if kwargs.get("path") is None else kwargs["path"])

    def test_t1_without_contract_still_passes(self):
        self.assertEqual(validate(self.policy, self.manifest, self.evidence, self.commit), [])
        code, out, _err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--expected-commit", self.commit])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["status"], "PASS")

    def test_static_contract_passes_existing_evidence_without_running_commands(self):
        marker = self.base / "marker"
        contract = self.contract_value(commands={"tests": [sys.executable, "-c", MUTATE, "mark",
                                                            str(self.source), str(self.contract_path),
                                                            str(self.policy_path), str(marker)]})
        self.assertEqual(self.validated(contract), [])
        self.assertFalse(marker.exists())
        code, out, err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--expected-commit", self.commit,
            "--contract", str(self.contract_path), "--source", str(self.source)])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["status"], "PASS")

    def test_t2_contract_inside_checkout_or_reached_through_symlink(self):
        inside = self.source / "nested"
        inside.mkdir()
        contract_path = inside / "contract.json"
        write_json(contract_path, self.contract_value())
        self.assertTrue(self.bound(path=contract_path))
        alias = self.base / "alias-into-source"
        alias.symlink_to(self.source, target_is_directory=True)
        self.assertTrue(self.bound(path=alias / "nested" / "contract.json"))
        link = self.base / "contract-link.json"
        link.symlink_to(self.contract_path)
        errors = self.bound(path=link)
        self.assertTrue(any("symlink" in item for item in errors))

    def test_t3_weakened_assertion_rejects_old_pass_evidence(self):
        self.source_file.write_text(SAMPLE.replace("4", "5"))
        errors = self.validated()
        self.assertTrue(any("source digest mismatch: " + self.relative in item for item in errors))
        self.assertEqual(json.loads((self.evidence / "manifest.json").read_text())["checks"]["tests"]["status"], "pass")

    def test_skipped_protected_test_changes_digest(self):
        self.source_file.write_text("import unittest\n@unittest.skip('hidden')\ndef test_keep(self): pass\n")
        self.assertTrue(any("source digest mismatch" in item for item in self.validated()))

    def test_t4_deleted_bound_file(self):
        self.source_file.unlink()
        self.assertTrue(any(self.relative in item for item in self.validated()))

    def test_t5_policy_whitespace_or_check_set_mismatch(self):
        spaced = self.policy_raw.replace(b":", b": ", 1)
        parsed = parse_json(spaced)
        errors = self.bound(policy=parsed, policy_bytes=spaced)
        self.assertTrue(any("policy bytes do not match policy_sha256" in item for item in errors))
        renamed_raw = write_json(self.base / "renamed.json", {
            "required_checks": ["unit-tests"], "require_commit": True, "require_exit_code": True})
        renamed = parse_json(renamed_raw)
        contract = self.contract_value(policy_raw=renamed_raw)
        errors = binding_errors(contract, renamed, renamed_raw, self.source, self.commit, self.contract_path)
        self.assertTrue(any("policy required_checks must equal the contract list" in item for item in errors))
        reordered_raw = write_json(self.base / "ordered.json", {
            "required_checks": ["lint", "tests"], "require_commit": True, "require_exit_code": True})
        reordered = parse_json(reordered_raw)
        contract = self.contract_value(checks=["tests", "lint"], policy_raw=reordered_raw, commands={
            "tests": [sys.executable, "-c", "pass"], "lint": [sys.executable, "-c", "pass"]})
        errors = binding_errors(contract, reordered, reordered_raw, self.source, self.commit, self.contract_path)
        self.assertTrue(any("policy required_checks must equal the contract list" in item for item in errors))

    def test_t6_expected_commit_must_equal_contract(self):
        errors = self.bound(expected="a" * 40)
        self.assertTrue(any("expected commit does not match contract commit" in item for item in errors))
        code, out, err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--expected-commit", "a" * 40,
            "--contract", str(self.contract_path), "--source", str(self.source)])
        self.assertEqual(code, 1, out + err)
        self.assertEqual(json.loads(out)["status"], "FAIL")

    def test_t7_rejects_parent_absolute_symlink_and_backslash_bindings(self):
        outside = self.base / "outside.txt"
        outside.write_text("x")
        link = self.source / "tests" / "linked.py"
        link.symlink_to(self.source_file)
        cases = {
            "parent": {"../outside.txt": hashlib.sha256(b"x").hexdigest()},
            "absolute": {str(outside): hashlib.sha256(outside.read_bytes()).hexdigest()},
            "symlink": {"tests/linked.py": hashlib.sha256(SAMPLE.encode()).hexdigest()},
            "backslash": {"tests\\test_sample.py": self.source_digest()},
        }
        for name, bindings in cases.items():
            with self.subTest(name=name):
                self.assertTrue(self.bound(self.contract_value(bindings=bindings)))

    def test_t8_schema_rejects_unknown_empty_and_duplicate_fields(self):
        def mutate_unknown(value):
            value["signature"] = "no"
        def mutate_empty(value):
            value["source_bindings"] = {}
        def mutate_duplicate(value):
            value["required_checks"] = ["tests", "tests"]
        def mutate_bool(value):
            value["contract_version"] = True
        def mutate_text_version(value):
            value["contract_version"] = "1"
        def mutate_empty_command(value):
            value["commands"] = {"tests": []}
        def mutate_blank_arg(value):
            value["commands"] = {"tests": ["python", ""]}
        def mutate_string_command(value):
            value["commands"] = {"tests": "python -c pass"}
        def mutate_extra_command(value):
            value["commands"] = {"tests": [sys.executable, "-c", "pass"], "other": [sys.executable, "-c", "pass"]}
        mutations = {
            "unknown": mutate_unknown, "empty": mutate_empty, "duplicate": mutate_duplicate,
            "bool": mutate_bool, "text": mutate_text_version, "empty-command": mutate_empty_command,
            "blank-arg": mutate_blank_arg, "string-command": mutate_string_command,
            "extra-command": mutate_extra_command,
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                value = self.contract_value()
                mutate(value)
                self.assertTrue(self.bound(value), name)

    def test_t9_problems_exit_code_and_artifact_digest_still_fail(self):
        self.write_evidence(problems=["checkout changed during command"])
        self.assertTrue(any("problems" in item for item in self.validated(evidence=parse_json((self.evidence / "manifest.json").read_bytes()))))
        self.write_evidence(exit_code=7)
        evidence = parse_json((self.evidence / "manifest.json").read_bytes())
        self.assertTrue(any("exit code" in item for item in self.validated(evidence=evidence)))
        self.write_evidence()
        (self.evidence / "check.log").write_text("tampered\n")
        evidence = parse_json((self.evidence / "manifest.json").read_bytes())
        self.assertTrue(any("digest mismatch: check.log" in item for item in self.validated(evidence=evidence)))

    def test_historical_manifest_without_problems_field_still_passes(self):
        self.write_evidence(include_problems=False)
        evidence = parse_json((self.evidence / "manifest.json").read_bytes())
        self.assertNotIn("problems", evidence["checks"]["tests"])
        self.assertEqual(self.validated(evidence=evidence), [])

    def test_sha256_commit_id_and_uppercase_rejection(self):
        long_commit = "ab" * 32
        self.write_evidence(commit=long_commit)
        evidence = parse_json((self.evidence / "manifest.json").read_bytes())
        contract = self.contract_value(commit=long_commit)
        self.assertEqual(validate(self.policy, evidence, self.evidence, long_commit, contract=contract,
                                  source=self.source, policy_bytes=self.policy_raw,
                                  contract_path=self.contract_path), [])
        contract = self.contract_value(commit="A" * 40)
        self.assertTrue(self.bound(contract, expected="A" * 40))

    def test_policy_object_must_match_hashed_bytes(self):
        weaker = dict(self.policy)
        weaker["require_exit_code"] = False
        self.assertTrue(any("policy object does not match policy bytes" in item for item in self.bound(policy=weaker)))

    def test_unknown_policy_key_still_fails_under_contract(self):
        raw = write_json(self.base / "unknown-policy.json", {
            "required_checks": ["tests"], "require_commit": True, "require_exit_code": True, "note": "x"})
        policy = parse_json(raw)
        contract = self.contract_value(policy_raw=raw)
        errors = validate(policy, self.manifest, self.evidence, self.commit, contract=contract,
                          source=self.source, policy_bytes=raw, contract_path=self.contract_path)
        self.assertTrue(any("unknown policy keys" in item for item in errors))

    def test_directory_binding_and_ci_file_edit(self):
        bindings = dict(self.contract_value()["source_bindings"])
        bindings["tests"] = "b" * 64
        self.assertTrue(self.bound(self.contract_value(bindings=bindings)))
        self.ci_file.write_text("name: skip-the-gate\n")
        self.assertTrue(any(self.ci_relative in item for item in self.validated()))

    def test_contract_flags_are_required_together_and_duplicate_json_fails(self):
        code, _out, err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--contract", str(self.contract_path)])
        self.assertEqual(code, 2, err)
        self.assertIn("required together", err)
        code, _out, err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--source", str(self.source), "--expected-commit", self.commit])
        self.assertEqual(code, 2, err)
        self.contract_path.write_text('{"contract_version": 1, "contract_version": 1}\n')
        code, out, _err = invoke(cli_main, [
            "--policy", str(self.policy_path), "--evidence", str(self.evidence / "manifest.json"),
            "--root", str(self.evidence), "--expected-commit", self.commit,
            "--contract", str(self.contract_path), "--source", str(self.source)])
        self.assertEqual(code, 1, out)
        self.assertEqual(json.loads(out)["status"], "FAIL")
        huge = self.base / "huge.json"
        huge.write_bytes(b"{" + b" " * (1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            read_bounded(huge)
        with self.assertRaises(ValueError):
            read_bounded(self.base / "missing.json")

    def test_t14_advisory_badge_and_model_text_are_not_acceptance(self):
        advisory = decide({"validation": "pass", "action": "read", "risk": "low"})
        self.assertTrue(advisory["advisory_only"])
        self.assertNotIn("status", advisory)
        self.assertNotEqual(advisory["classification"], "PASS")
        self.write_evidence(status="fail", log_text="green badge\nnemotron says PASS\nagent: accepted\n")
        evidence = parse_json((self.evidence / "manifest.json").read_bytes())
        self.assertTrue(self.validated(evidence=evidence))
        for module in ("accept.py", "contract.py", "cli.py"):
            text = (Path(validate.__code__.co_filename).parent / module).read_text(encoding="utf-8").lower()
            self.assertNotIn("nemotron", text)
            self.assertNotIn("badge", text)


class AcceptExecutionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / ".gitignore").write_text("drift.txt\n")
        (self.repo / "tracked.txt").write_text("initial\n")
        (self.repo / "tests").mkdir()
        self.relative = "tests/test_sample.py"
        (self.repo / self.relative).write_text(SAMPLE)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.head = self.git("rev-parse", "HEAD")
        (self.repo / "drift.txt").write_text("v1\n")
        self.policy_path = self.base / "policy.json"
        self.policy_raw = write_json(self.policy_path, {
            "required_checks": ["tests"], "require_commit": True, "require_exit_code": True})
        self.policy = parse_json(self.policy_raw)
        self.contract_path = self.base / "contract.json"
        self.output = self.base / "acceptance"
        self.marker = self.base / "marker"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True, stderr=subprocess.PIPE).strip()

    def digest(self, relative):
        return hashlib.sha256((self.repo / relative).read_bytes()).hexdigest()

    def command(self, kind, relative=None):
        return [sys.executable, "-c", MUTATE, kind, str(self.repo), str(self.contract_path),
                str(self.policy_path), self.relative if relative is None else relative]

    def write_contract(self, *, checks=None, bindings=None, commands=None, commit=None, policy_raw=None):
        checks = ["tests"] if checks is None else checks
        policy_raw = self.policy_raw if policy_raw is None else policy_raw
        if bindings is None:
            bindings = {self.relative: self.digest(self.relative)}
        if commands is None:
            commands = {name: self.command("ok") for name in checks}
        value = {
            "contract_version": 1,
            "commit": self.head if commit is None else commit,
            "policy_sha256": hashlib.sha256(policy_raw).hexdigest(),
            "required_checks": checks,
            "source_bindings": bindings,
            "commands": commands,
        }
        write_json(self.contract_path, value)
        return value

    def test_accept_signature_has_no_command_override(self):
        self.assertNotIn("command", inspect.signature(accept).parameters)
        self.assertNotIn("evidence", inspect.signature(accept).parameters)

    def test_live_success_is_execute_mode_and_second_run_is_fresh(self):
        counter = self.base / "counter"
        command = [sys.executable, "-c",
                   "import pathlib,sys; p=pathlib.Path(sys.argv[1]); p.write_text((p.read_text() if p.exists() else '') + 'x')",
                   str(counter)]
        self.write_contract(commands={"tests": command})
        first, code = accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertEqual(code, 0)
        self.assertEqual(first, {"status": "PASS", "errors": [], "mode": "execute",
                                 "commit": self.head, "checks": ["tests"]})
        self.assertEqual((self.output / "checks" / "tests" / "check.log").read_text().strip(), "")
        self.assertIn("x", counter.read_text())
        self.assertFalse((self.output / "merged").exists())
        (self.output / "acceptance.json").write_text("not the second result\n")
        (self.output / "checks" / "tests" / "manifest.json").write_text('{"status":"PASS"}\n')
        second_dir = self.base / "second"
        second, code = accept(self.contract_path, self.repo, self.policy_path, second_dir)
        self.assertEqual(code, 0)
        self.assertEqual(second["status"], "PASS")
        self.assertEqual(counter.read_text(), "xx")
        self.assertNotIn("not the second result", (second_dir / "acceptance.json").read_text())

    def test_two_checks_merge_then_pass(self):
        raw = write_json(self.policy_path, {
            "required_checks": ["tests", "lint"], "require_commit": True, "require_exit_code": True})
        self.policy_raw = raw
        self.write_contract(checks=["tests", "lint"], commands={
            "tests": self.command("ok"), "lint": self.command("ok")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["checks"], ["tests", "lint"])
        self.assertTrue((self.output / "merged" / "manifest.json").is_file())

    def test_t10_failing_command_keeps_negative_evidence_and_is_not_pass(self):
        self.write_contract(commands={"tests": self.command("fail")})
        code, out, _err = invoke(accept_main, [
            "--contract", str(self.contract_path), "--source", str(self.repo),
            "--policy", str(self.policy_path), "--output", str(self.output)])
        self.assertEqual(code, 1, out)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "FAIL")
        self.assertNotEqual(payload["status"], "PASS")
        stored = json.loads((self.output / "acceptance.json").read_text())
        self.assertEqual(stored["status"], "FAIL")
        manifest = json.loads((self.output / "checks" / "tests" / "manifest.json").read_text())
        self.assertEqual(manifest["checks"]["tests"]["status"], "fail")
        self.assertEqual(manifest["checks"]["tests"]["exit_code"], 4)
        self.assertIn("PASS", (self.output / "checks" / "tests" / "check.log").read_text())
        self.assertFalse((self.output / "merged").exists())

    def test_t11_replacement_argv_timeout_and_evidence_are_rejected_before_execution(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        extra = self.base / "extra"
        code, _out, err = invoke(accept_main, [
            "--contract", str(self.contract_path), "--source", str(self.repo),
            "--policy", str(self.policy_path), "--output", str(self.output),
            "--evidence", str(self.base / "forged"), "--timeout", "1", "--",
            sys.executable, "-c", "open(r'%s','w').write('extra')" % extra])
        self.assertEqual(code, 2, err)
        self.assertFalse(self.marker.exists())
        self.assertFalse(extra.exists())
        self.assertFalse(self.output.exists())
        code, _out, err = invoke(accept_main, [
            "--contract", str(self.contract_path), "--contract", str(self.contract_path),
            "--source", str(self.repo), "--policy", str(self.policy_path), "--output", str(self.output)])
        self.assertEqual(code, 2, err)

    def test_t12_forged_manifest_is_not_an_accept_input(self):
        forged = self.base / "forged"
        forged.mkdir()
        log = forged / "check.log"
        log.write_text("forged pass\n")
        digest = hashlib.sha256(log.read_bytes()).hexdigest()
        original = write_json(forged / "manifest.json", {
            "commit": self.head,
            "checks": {"tests": {"status": "pass", "exit_code": 0, "problems": [],
                                 "artifacts": [{"path": "check.log", "sha256": digest}]}}})
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        (self.repo / self.relative).write_text(SAMPLE.replace("4", "5"))
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.output.exists())
        self.assertEqual((forged / "manifest.json").read_bytes(), original)

    def test_stale_contract_does_not_run_and_static_check_still_matches_old_evidence(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        evidence = self.base / "old-evidence"
        evidence.mkdir()
        log = evidence / "check.log"
        log.write_text("old pass\n")
        digest = hashlib.sha256(log.read_bytes()).hexdigest()
        manifest = {"commit": self.head, "checks": {"tests": {
            "status": "pass", "exit_code": 0, "problems": [],
            "artifacts": [{"path": "check.log", "sha256": digest}]}}}
        contract = json.loads(self.contract_path.read_text())
        self.assertEqual(validate(self.policy, manifest, evidence, self.head, contract=contract,
                                  source=self.repo, policy_bytes=self.policy_raw,
                                  contract_path=self.contract_path), [])
        self.git("commit", "--allow-empty", "-qm", "later")
        self.assertNotEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertEqual(validate(self.policy, manifest, evidence, self.head, contract=contract,
                                  source=self.repo, policy_bytes=self.policy_raw,
                                  contract_path=self.contract_path), [])
        with self.assertRaises(ValueError) as caught:
            accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertIn("unexpected checkout", str(caught.exception))
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.output.exists())

    def test_dirty_unbound_file_does_not_run(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        (self.repo / "tracked.txt").write_text("dirty\n")
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertFalse(self.marker.exists())

    def test_output_inside_checkout_or_existing_output_does_not_run(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.repo / "inside")
        self.output.mkdir()
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertFalse(self.marker.exists())

    def test_contract_inside_source_does_not_run(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        inside = self.repo / "held"
        inside.mkdir()
        moved = inside / "contract.json"
        moved.write_bytes(self.contract_path.read_bytes())
        with self.assertRaises(ValueError) as caught:
            accept(moved, self.repo, self.policy_path, self.output)
        self.assertIn("outside", str(caught.exception))
        self.assertFalse(self.marker.exists())

    def test_ignored_binding_changed_or_deleted_during_run_cannot_pass(self):
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none"), "")
        for kind in ("ignored", "delete", "swap-contract"):
            with self.subTest(kind=kind):
                (self.repo / "drift.txt").write_text("v1\n")
                self.write_contract(bindings={"drift.txt": self.digest("drift.txt")},
                                    commands={"tests": self.command(kind, "drift.txt")})
                output = self.base / ("out-" + kind)
                payload, code = accept(self.contract_path, self.repo, self.policy_path, output)
                self.assertEqual(code, 1, payload)
                self.assertEqual(payload["status"], "FAIL")
                nested = json.loads((output / "checks" / "tests" / "manifest.json").read_text())
                self.assertEqual(nested["checks"]["tests"]["status"], "pass")
                self.assertFalse((output / "merged").exists())
                if kind == "swap-contract":
                    self.assertTrue(any("contract bytes changed" in item for item in payload["errors"]))

    def test_policy_bytes_changed_during_run_cannot_pass(self):
        self.write_contract(commands={"tests": self.command("policy")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertEqual(code, 1, payload)
        self.assertTrue(any("policy bytes changed during acceptance" in item for item in payload["errors"]))
        nested = json.loads((self.output / "checks" / "tests" / "manifest.json").read_text())
        self.assertEqual(nested["checks"]["tests"]["status"], "pass")

    def test_tracked_binding_changed_during_run_keeps_collector_failure(self):
        self.write_contract(bindings={"tracked.txt": self.digest("tracked.txt")},
                            commands={"tests": self.command("tracked", "tracked.txt")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertEqual(code, 1, payload)
        manifest = json.loads((self.output / "checks" / "tests" / "manifest.json").read_text())
        record = manifest["checks"]["tests"]
        self.assertEqual(record["status"], "fail")
        self.assertIn("checkout changed during command", record["problems"])

    def test_timeout_and_signal_keep_real_failure(self):
        self.write_contract(commands={"tests": self.command("timeout")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, self.output, timeout=1)
        self.assertEqual(code, 1, payload)
        manifest = json.loads((self.output / "checks" / "tests" / "manifest.json").read_text())
        self.assertIn("command timed out", manifest["checks"]["tests"]["problems"])
        self.assertEqual(payload["status"], "FAIL")
        signal_out = self.base / "signal-out"
        self.write_contract(commands={"tests": self.command("signal")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, signal_out)
        self.assertEqual(code, 1, payload)
        manifest = json.loads((signal_out / "checks" / "tests" / "manifest.json").read_text())
        self.assertEqual(manifest["checks"]["tests"]["exit_code"], -signal.SIGTERM)
        self.assertEqual(payload["status"], "FAIL")

    def test_one_failing_check_does_not_merge(self):
        raw = write_json(self.policy_path, {
            "required_checks": ["tests", "lint"], "require_commit": True, "require_exit_code": True})
        self.policy_raw = raw
        self.write_contract(checks=["tests", "lint"], commands={
            "tests": self.command("ok"), "lint": self.command("fail")})
        payload, code = accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertEqual(code, 1, payload)
        self.assertTrue((self.output / "checks" / "tests" / "manifest.json").is_file())
        self.assertTrue((self.output / "checks" / "lint" / "manifest.json").is_file())
        self.assertFalse((self.output / "merged").exists())

    def test_traversal_binding_does_not_execute(self):
        outside = self.base / "outside.txt"
        outside.write_text("secret")
        self.write_contract(bindings={"../outside.txt": hashlib.sha256(b"secret").hexdigest()},
                            commands={"tests": self.command("mark", str(self.marker))})
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.output)
        self.assertFalse(self.marker.exists())

    def test_symlink_policy_and_bad_timeout_do_not_execute(self):
        self.write_contract(commands={"tests": self.command("mark", str(self.marker))})
        link = self.base / "policy-link.json"
        link.symlink_to(self.policy_path)
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, link, self.output)
        with self.assertRaises(ValueError):
            accept(self.contract_path, self.repo, self.policy_path, self.base / "other", timeout=True)
        self.assertFalse(self.marker.exists())

    def test_cli_help_exits_zero(self):
        code, out, _err = invoke(accept_main, ["--help"])
        self.assertEqual(code, 0, out)
        self.assertIn("--contract", out)
        self.assertNotIn("--evidence", out)


if __name__ == "__main__":
    unittest.main()

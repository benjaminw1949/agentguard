import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentguard.collect import collect
from agentguard.compare import verify

PROBE = b"from product import value\ndef observe(): return value\n"


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name)
        repo = base / "repo"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(repo), "-c", "user.name=Fixture",
                 "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args],
                text=True, stderr=subprocess.PIPE).strip()

        git("init", "-q")
        (repo / "repro.py").write_bytes(PROBE)
        cls.policy = dict(check="sum", run="trial-01", probe_sha256=hashlib.sha256(PROBE).hexdigest(),
                          defect="3", expected="4")
        cls.runs = {}
        for name, source in [("before", "value='3'"), ("after", "value='4'"),
                             ("noisy", "print(123)\nvalue='4'"), ("other", "value='5'"), ("infra", "raise RuntimeError()")]:
            (repo / "product.py").write_text(source)
            git("add", ".")
            git("commit", "-qm", name)
            head = git("rev-parse", "HEAD")
            out = base / name
            _, code = collect(repo, out, "sum", head, [], repro_policy=cls.policy)
            if code != int(name != "after"):
                raise AssertionError(f"unexpected collection status for {name}")
            cls.runs[name] = (out, head)

    def test_pair(self):
        verify(self.policy, *self.runs["before"], *self.runs["after"])

    def test_nested_phase_aliases(self):
        for outer, inner in [("before", "after"), ("after", "before")]:
            with self.subTest(outer=outer):
                root = shutil.copytree(self.runs[outer][0], self.root / outer)
                child = shutil.copytree(self.runs[inner][0], root / "child")
                alias = self.root / outer.upper()
                if not alias.exists():
                    alias = root
                self.assertTrue(alias.samefile(root))
                paths = {outer: alias, inner: child}
                with self.assertRaisesRegex(ValueError, "non-overlapping"):
                    verify(self.policy, paths["before"], self.runs["before"][1],
                           paths["after"], self.runs["after"][1])

    def test_bindings(self):
        before, old = self.runs["before"]
        after, new = self.runs["after"]
        for first, second in [
            ((before, old), (after, old)), ((before, old[:8]), (after, new)),
            ((before, "a"*40), (after, new)), ((before, old), (after, "b"*40)),
            ((after, old), (before, new)), ((after, new), (before, old)),
            ((before, old), (before, new)), ((before, old), (before.parent, new)),
            (self.runs["other"], (after, new)), (self.runs["infra"], (after, new)),
            ((before, old), self.runs["other"]), ((before, old), self.runs["noisy"]),
        ]:
            with self.subTest(first=first, second=second), self.assertRaises(ValueError):
                verify(self.policy, *first, *second)
        for change in [dict(check="other"), dict(run="stale"), dict(probe_sha256="0"*64),
                       dict(defect="5"), dict(expected="3"), dict(expected="6"),
                       dict(extra=True), dict(defect=False), dict(run="")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(self.policy | change, before, old, after, new)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.policy_path = self.root / "policy.json"
        self.policy_path.write_text(json.dumps(self.policy))

    def compare_copy(self, phase):
        before, old = self.runs["before"]
        after, new = self.runs["after"]
        verify(self.policy, self.root if phase == "before" else before, old,
               self.root if phase == "after" else after, new)

    def test_strict_manifest(self):
        path = self.root / "manifest.json"
        log = self.root / "check.log"
        for phase in ["before", "after"]:
            original = self.runs[phase][0]
            log.write_bytes((original / log.name).read_bytes())
            raw = (original / path.name).read_text()
            for mutation in [
                lambda m, c, a: m.pop("runner"),
                lambda m, c, a: m.update(commit="0"*40),
                lambda m, c, a: m["checks"].update(extra=c),
                lambda m, c, a: c.update(exit_code=phase == "before"),
                lambda m, c, a: c.update(exit_code=2),
                lambda m, c, a: c.update(status="pass" if phase == "before" else "fail"),
                lambda m, c, a: c.update(problems=["command timed out"]),
                lambda m, c, a: c.pop("problems"),
                lambda m, c, a: c.update(artifacts=[]),
                lambda m, c, a: c["artifacts"].append(a),
                lambda m, c, a: a.update(path="../check.log"),
                lambda m, c, a: a.update(sha256="0"*64),
                lambda m, c, a: a.update(size=-1),
            ]:
                data = json.loads(raw)
                item = data["checks"]["sum"]
                mutation(data, item, item["artifacts"][0])
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    self.compare_copy(phase)
            for invalid in [raw.replace('{', '{"commit":null,', 1), " " * 1048577, "[]"]:
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    self.compare_copy(phase)

    def test_logs(self):
        path = self.root / "manifest.json"
        log = self.root / "check.log"
        for phase in ["before", "after"]:
            original = self.runs[phase][0]
            raw = (original / path.name).read_bytes()
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "baseline" if phase == "before" else "candidate"):
                self.compare_copy(phase)
            log.symlink_to(original / log.name)
            with self.assertRaises(ValueError):
                self.compare_copy(phase)
            log.unlink()
            for content in [b"", b"fail", (original / log.name).read_bytes() + b"x"*65536,
                            (self.runs["after" if phase == "before" else "before"][0] / log.name).read_bytes()]:
                log.write_bytes(content)
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    self.compare_copy(phase)
                data = json.loads(raw)
                data["checks"]["sum"]["artifacts"][0]["sha256"] = hashlib.sha256(content).hexdigest()
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    self.compare_copy(phase)
            log.unlink()

    def test_cli(self):
        before, old = self.runs["before"]
        after, new = self.runs["after"]
        for source, code in [(before, 0), (after, 1), (self.runs["infra"][0], 1)]:
            result = subprocess.run([sys.executable, "-m", "agentguard.compare",
                                     "--policy", str(self.policy_path), "--baseline", str(source),
                                     "--baseline-commit", old, "--candidate", str(after),
                                     "--candidate-commit", new], capture_output=True, text=True)
            self.assertEqual(result.returncode, code)
            self.assertEqual(json.loads(result.stdout)["status"], "FAIL" if code else "PASS")

    def test_collection_constraints(self):
        repo = self.runs["infra"][0].parent / "repo"
        head = self.runs["infra"][1]
        out = self.root / "out"
        for name, command, timeout in [("wrong", [], 300), ("sum", ["ignored"], 300), ("sum", [], 1)]:
            with self.assertRaises(ValueError):
                collect(repo, out, name, head, command, timeout, repro_policy=self.policy)
        self.assertFalse(out.exists())
        manifest, code = collect(repo, out, "sum", head, [],
                                 repro_policy=self.policy | dict(probe_sha256="a"*64))
        self.assertEqual(code, 1)
        self.assertEqual(manifest["checks"]["sum"]["exit_code"], 2)
        with self.assertRaises(ValueError):
            verify(self.policy, out, head, *self.runs["after"])

    def test_exact_unicode_observations(self):
        repo = self.root / "repo"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(repo), "-c", "user.name=Fixture",
                 "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args],
                text=True).strip()

        git("init", "-q")
        (repo / "repro.py").write_bytes(PROBE)
        scalar, pair = "\U0001f600", "\ud83d\ude00"
        self.assertNotEqual(scalar, pair)
        self.assertEqual(json.dumps(scalar), json.dumps(pair))
        policy = self.policy | dict(defect=scalar, expected="修正\U0001f4a1")
        phases = []
        for i, value in enumerate([policy["expected"], scalar, pair, "\ud83d", "\ude00",
                                   "", "a\n", "a"*257, None, "e\u0301"]):
            (repo / "product.py").write_text("value=" + ascii(value))
            git("add", ".")
            git("commit", "-qm", str(i))
            head = git("rev-parse", "HEAD")
            out = self.root / str(i)
            manifest, rc = collect(repo, out, "sum", head, [], repro_policy=policy)
            self.assertEqual(rc, int(i != 0))
            exit_code = manifest["checks"]["sum"]["exit_code"]
            phases.append((out, head))
            if i < 2:
                self.assertEqual(exit_code, i)
                self.assertEqual(json.loads((out / "check.log").read_bytes())["observed"], value)
            else:
                self.assertEqual(exit_code, 1 if i == 9 else 2)
                with self.assertRaises(ValueError):
                    verify(policy, out, head, *phases[0])
        verify(policy, *phases[1], *phases[0])
        for field in ["defect", "expected"]:
            for bad in [pair, "\ud83d", "\ude00"]:
                with self.assertRaises(ValueError):
                    verify(policy | {field: bad}, *phases[1], *phases[0])

    def test_unicode_digest_and_no_normalization(self):
        from agentguard import _probe
        composed, decomposed = "\u00e9", "e\u0301"
        p = self.policy | dict(expected=composed)
        other = p | dict(expected=decomposed)
        self.assertNotEqual(_probe.policy_digest(p), _probe.policy_digest(other))
        log = _probe.record("sum", p["run"], "a"*40, "b"*64, "c"*64, composed, decomposed)
        self.assertEqual(json.loads(log)["outcome"], "mismatch")
        for literal in (True, False):
            self.policy_path.write_text(json.dumps(p, ensure_ascii=literal), encoding="utf-8")
            from agentguard.collect import read_repro_policy
            self.assertEqual(_probe.policy_digest(read_repro_policy(self.policy_path)),
                             _probe.policy_digest(p))

    def test_old_runner_cannot_qualify(self):
        from agentguard import _probe
        self.assertEqual(_probe.RUNNER, "repro.py:observe/v2")
        source = self.runs["before"][0]
        shutil.copytree(source, self.root, dirs_exist_ok=True)
        path = self.root / "manifest.json"
        log = self.root / "check.log"
        data = json.loads(path.read_bytes())
        data["runner"] = "repro.py:observe/v1"
        log.write_bytes(log.read_bytes().replace(b"observe/v2", b"observe/v1"))
        data["checks"]["sum"]["artifacts"][0]["sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.compare_copy("before")

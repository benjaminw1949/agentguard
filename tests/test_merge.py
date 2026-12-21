import hashlib
import itertools
import json
import tempfile
import unittest
from pathlib import Path

from agentguard.cli import load, validate
from agentguard.merge import merge

HEAD = "a" * 40
POLICY = {"required_checks": ["tests", "docs"], "require_commit": True, "require_exit_code": True}


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.a = self.make("a", "tests")
        self.b = self.make("b", "docs")
        self.output = self.base / "merged"

    def make(self, folder, name, commit=HEAD, code=0, status="pass"):
        root = self.base / folder
        root.mkdir()
        data = b"actual log"
        (root / "check.log").write_bytes(data)
        record = {"status": status, "exit_code": code, "artifacts": [{"path": "check.log", "sha256": hashlib.sha256(data).hexdigest()}], "problems": []}
        (root / "manifest.json").write_text(json.dumps({"commit": commit, "checks": {name: record}}))
        return root

    def modify(self, root, fn):
        p = root / "manifest.json"
        data = json.loads(p.read_text())
        fn(data)
        p.write_text(json.dumps(data))

    def reject(self, sources=None, policy=POLICY, output=None):
        with self.assertRaises(ValueError):
            merge(sources or [self.a, self.b], output or self.output, policy, HEAD)
        self.assertFalse(self.output.exists())

    def test_success_preserves_originals(self):
        before = (self.a / "manifest.json").read_bytes()
        result = merge([self.a, self.b], self.output, POLICY, HEAD)
        self.assertEqual(load(self.output / "manifest.json"), result)
        self.assertEqual(validate(POLICY, result, self.output, HEAD), [])
        self.assertEqual((self.a / "manifest.json").read_bytes(), before)
        self.assertEqual(len({r["artifacts"][0]["path"] for r in result["checks"].values()}), 2)

    def test_duplicate_check(self):
        self.modify(self.b, lambda x: x["checks"].update(tests=x["checks"].pop("docs")))
        self.reject()

    def test_deterministic_across_permutations(self):
        extra = self.make("extra", "lint")
        record = load(extra / "manifest.json")["checks"]["lint"]
        self.modify(self.a, lambda x: x["checks"].update(lint=record))
        data = b"distinct artifact"
        (self.a / "other.log").write_bytes(data)
        self.modify(self.a, lambda x: x["checks"]["tests"]["artifacts"].append(
            {"path": "other.log", "sha256": hashlib.sha256(data).hexdigest()}))
        baseline = None
        for index, (reverse_inputs, reverse_checks, reverse_artifacts) in enumerate(
                itertools.product((False, True), repeat=3)):
            with self.subTest(inputs=reverse_inputs, checks=reverse_checks, artifacts=reverse_artifacts):
                manifest = load(self.a / "manifest.json")
                manifest["checks"] = dict(sorted(manifest["checks"].items(), reverse=reverse_checks))
                manifest["checks"]["tests"]["artifacts"].sort(
                    key=lambda entry: entry["path"], reverse=reverse_artifacts)
                (self.a / "manifest.json").write_text(json.dumps(manifest))
                policy = {**POLICY, "required_checks": ["tests", "docs", "lint"]}
                if reverse_checks:
                    policy["required_checks"].reverse()
                output = self.base / f"merged-{index}"
                result = merge([self.b, self.a] if reverse_inputs else [self.a, self.b],
                               output, policy, HEAD)
                self.assertEqual(validate(policy, result, output, HEAD), [])
                snapshot = {p.relative_to(output).as_posix(): p.read_bytes()
                            for p in output.rglob("*") if p.is_file()}
                if baseline is None:
                    baseline = snapshot
                self.assertEqual(snapshot, baseline)
        self.assertEqual(list(result["checks"]), ["docs", "lint", "tests"])
        self.assertEqual(len(baseline), 5)

    def test_mismatched_commit(self):
        self.modify(self.b, lambda x: x.update(commit="b" * 40))
        self.reject()

    def test_tampered_log(self):
        (self.b / "check.log").write_text("changed")
        self.reject()

    def test_failed_check(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(status="fail", exit_code=1))
        self.reject()

    def test_false_exit_code(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(exit_code=False))
        self.reject()

    def test_declared_problems(self):
        self.modify(self.b, lambda x: x["checks"]["docs"].update(problems=["unexpected"]))
        self.reject()

    def test_missing_required_check(self):
        self.reject(policy={"required_checks": ["tests", "docs", "lint"]})

    def test_unexpected_check(self):
        self.reject(policy={"required_checks": ["tests"]})

    def test_unknown_policy(self):
        self.reject(policy={**POLICY, "typo": True})

    def test_duplicate_directory(self):
        self.reject(sources=[self.a, self.a])

    def test_overlapping_directories(self):
        nested = self.make("a/nested", "docs")
        alias = self.base / "alias"
        alias.symlink_to(nested, target_is_directory=True)
        before = {p.relative_to(self.a): p.read_bytes()
                  for p in self.a.rglob("*") if p.is_file()}
        for child in (nested, alias):
            for sources in ([self.a, child], [child, self.a]):
                with self.subTest(sources=sources):
                    with self.assertRaisesRegex(ValueError, "overlapping input directories"):
                        merge(sources, self.output, POLICY, HEAD)
                    self.assertFalse(self.output.exists())
        self.assertEqual(before, {p.relative_to(self.a): p.read_bytes()
                                  for p in self.a.rglob("*") if p.is_file()})

    def test_output_inside_input(self):
        self.reject(output=self.a / "out")

    def test_existing_output(self):
        self.output.mkdir()
        (self.output / "sentinel").write_text("preserve")
        with self.assertRaises(ValueError):
            merge([self.a, self.b], self.output, POLICY, HEAD)
        self.assertEqual((self.output / "sentinel").read_text(), "preserve")

    def test_symlink_artifact(self):
        (self.b / "check.log").unlink()
        (self.b / "check.log").symlink_to(self.a / "check.log")
        self.reject()


    def test_filesystem_aliases_and_input_immutability(self):
        nested = self.make("a/nested", "docs")
        alias = self.base / "A"
        if not alias.exists():
            alias.symlink_to(self.a, target_is_directory=True)
        self.assertTrue(alias.samefile(self.a))

        def snapshot():
            return {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for root in (self.a, self.b) for p in (root, *root.rglob("*"))}

        before = snapshot()
        for inputs in ([alias, nested], [nested, alias]):
            with self.assertRaisesRegex(ValueError, "overlapping input directories"):
                merge(inputs, self.output, POLICY, HEAD)
        # A symlink resolves to a duplicate spelling. Case aliases may
        # retain distinct spellings even with identical directory identities.
        reason = ("duplicate input directory" if self.a.resolve() == alias.resolve()
                  else "overlapping input directories")
        with self.assertRaisesRegex(ValueError, reason):
            merge([self.a, alias], self.output, POLICY, HEAD)
        for dest in (alias / "new", alias / "new" / "sub"):
            self.reject(output=dest)
        self.assertEqual(snapshot(), before)
        self.assertFalse(self.output.exists())

    def test_dangling_output_and_parent(self):
        target = self.base / "outside"
        link = self.base / "link"
        link.symlink_to(target, target_is_directory=True)
        for dest in (link, link / "child"):
            with self.assertRaises((OSError, ValueError)):
                merge([self.a, self.b], dest, POLICY, HEAD)
            self.assertFalse(target.exists())

    def test_symlink_input_root(self):
        link = self.base / "link"
        link.symlink_to(self.a, target_is_directory=True)
        self.reject(sources=[link, self.b])


if __name__ == "__main__":
    unittest.main()

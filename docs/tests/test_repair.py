"""Offline mini coordinator tests. Only the private commit test invokes local Git."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[2] / "dot_local/bin/executable_dot-repair"
HEAD, FIX = "a" * 40, "b" * 40
ORIGIN = "https://github.com/Sanjeev-S/dotfiles.git"
NOW = 1_900_000_000
KEY = HEAD + "-claude-timeout"
TOOL = "dot_local/bin/executable_dotup"
BEFORE = '#!/bin/bash\nrun_step claude --timeout=1200 fixture-install\n'
AFTER = BEFORE.replace("1200", "1500")
EDIT = dict(tool="dotup", diagnosis="fixture", old="1200", new="1500")


class RepairTests(unittest.TestCase):
    def stub(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mini-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.stub(patch.dict(os.environ, {"HOME": str(self.home), "TMPDIR": str(self.home),
                                         "PATH": "/usr/bin:/bin"}, clear=True))
        self.lib = runpy.run_path(str(SOURCE))["tick"].__globals__
        self.inbox = self.lib["STATE"] / "inbox"
        self.inbox.mkdir(parents=True)
        self.case = self.lib["QUEUE"] / KEY
        self.stub(patch("time.time", return_value=NOW))
        self.local_run = subprocess.run
        self.run = self.stub(patch("subprocess.run", side_effect=AssertionError("unexpected process")))

    def report(self, host, **fields):
        row = dict(machine_type=host, failed=["claude"], revision=HEAD, checked=NOW,
                   attempts=2, codes={"claude": 124, "other": 1}, versions={"raw": "private"})
        (self.inbox / (host + ".json")).write_text(json.dumps({**row, **fields}))

    def test_same_revision_groups_late_arrivals_without_reopening(self):
        self.report("mac-dev")
        self.report("mac-personal")
        self.report("dgx-spark", revision=FIX)
        self.lib.update(current=Mock(return_value=HEAD), process=Mock(return_value="diagnosed"))
        self.run.side_effect = None
        self.lib["tick"]({})
        reports = self.case / "reports.json"
        rows = json.loads(reports.read_text())
        self.assertEqual({r["machine"] for r in rows}, {"mac-dev", "mac-personal"})
        self.assertEqual(rows[0]["codes"], {"claude": 124})
        self.assertEqual(rows[0]["versions"], {})
        self.report("dgx-spark")
        self.lib["tick"]({})
        self.lib["tick"]({})
        self.assertEqual(len(json.loads(reports.read_text())), 3)
        self.lib["process"].assert_called_once()
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][0], self.home / ".local/bin/dot-notify")

    def test_stale_future_and_unconfirmed_evidence_ignored(self):
        self.report("mac-dev", checked=NOW - 172801)
        self.report("dgx-spark", checked=NOW + 301)
        self.report("mac-personal", attempts=1)
        self.assertEqual(self.lib["collect"](HEAD), {})

    def test_failure_after_automatic_commit_stops_for_review(self):
        self.report("mac-dev", revision=FIX)
        self.case.mkdir(parents=True)
        (self.case / "commit.json").write_text(json.dumps({"revision": FIX}))
        (self.case / "reports.json").write_text(json.dumps([{"steps": ["claude"]}]))
        self.lib.update(current=Mock(return_value=FIX), process=Mock(side_effect=AssertionError))
        self.run.side_effect = None
        self.lib["tick"]({})
        result = self.lib["QUEUE"] / (FIX + "-claude-timeout") / "result.json"
        self.assertEqual(json.loads(result.read_text())["outcome"], "needs-review")
        self.lib["process"].assert_not_called()

    def test_mixed_evidence_and_edits_outside_scope_do_not_run(self):
        valid = {"steps": ["claude"], "codes": {"claude": 124}}
        terminated = {"steps": ["claude"], "codes": {"claude": 143}}
        other = {"steps": ["codex"], "codes": {"codex": 124}}
        for edit, evidence in [(AFTER, []), (AFTER, [valid, terminated]), (AFTER, [other]),
                               (AFTER + "echo extra\n", [valid])]:
            verdict = self.lib["proof"]({TOOL: BEFORE}, TOOL, edit, "", evidence, self.home)
            self.assertEqual(verdict, "outside automatic scope")
        self.run.assert_not_called()

    def test_busy_lock_skips_and_interrupted_case_stays_reserved(self):
        self.report("mac-dev")
        self.lib.update(current=Mock(return_value=HEAD), process=Mock(side_effect=KeyboardInterrupt))
        with patch("fcntl.flock", side_effect=BlockingIOError):
            self.lib["tick"]({})
        self.assertFalse(self.case.exists())
        with self.assertRaises(KeyboardInterrupt):
            self.lib["tick"]({})
        self.run.side_effect = None
        self.lib["tick"]({})
        self.lib["tick"]({})
        self.lib["process"].assert_called_once()
        self.run.assert_called_once()
        self.assertTrue((self.case / "reports.json").exists())
        self.assertEqual(json.loads((self.case / "result.json").read_text())["outcome"], "interrupted")

    def test_source_and_credential_failures_stop_before_inference(self):
        self.lib.update(git=Mock(side_effect=AssertionError), ask=Mock(side_effect=AssertionError))
        for step in ["secrets", "chezmoi"]:
            rows = [{"steps": ["claude", step]}]
            self.assertEqual(self.lib["process"](HEAD, KEY, rows, {}, self.case), "needs-review")

    def test_invalid_patch_rejected(self):
        files = {TOOL: BEFORE, "docs/tests/test_dotup.py": "class Case:\n    pass\n"}
        for change in [dict(tool="../other"), dict(old="missing"), dict(old="0"),
                       dict(new="1200"), dict(new="\0")]:
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError)):
                self.lib["candidate"]({**EDIT, **change}, files)

    def process(self, publish="narrow", code=124, verdict="APPROVE", proof="passed",
                authorized=True, fresh=124, **edit):
        self.case.mkdir(parents=True, exist_ok=True)
        files = {TOOL: BEFORE, "docs/tests/test_dotup.py": "class Case:\n    pass\n"}
        evidence = [dict(machine="mac-dev", steps=["claude"], codes={"claude": code}, versions={})]
        latest = [dict(evidence[0], codes={"claude": fresh})] if fresh else []
        self.lib.update(sys=Mock(platform="darwin"), current=Mock(return_value=HEAD),
                        git=lambda op, ref: files.get(ref.split(":", 1)[1], ""),
                        propose=Mock(return_value={**EDIT, **edit}), ask=Mock(return_value=verdict),
                        proof=Mock(return_value=proof), commit=Mock(return_value=FIX),
                        authorized=Mock(return_value=authorized),
                        collect=Mock(return_value={KEY: latest} if latest else {}),
                        publish=Mock(return_value=True))
        temporary = tempfile.TemporaryDirectory
        with patch("tempfile.TemporaryDirectory", side_effect=lambda **kw: temporary(dir=self.home)):
            return self.lib["process"](HEAD, KEY, evidence, {"publish": publish}, self.case)

    def test_review_and_regression_fail_closed(self):
        for options in [dict(verdict="APPROVE?"), dict(proof="regression did not reproduce"),
                        dict(proof="regression still fails"), dict(proof="existing tests failed")]:
            with self.subTest(options=options):
                self.assertEqual(self.process(**options), "needs-review")
                self.lib["commit"].assert_not_called()
                self.lib["publish"].assert_not_called()
                if "verdict" in options:
                    self.lib["proof"].assert_not_called()

    def test_narrow_publication_requires_evidence_bounds_and_opt_in(self):
        for options in [dict(code=1), dict(code=143), dict(new="1801"), dict(new="900"), dict(new="1500\nother")]:
            with self.subTest(options=options):
                self.assertEqual(self.process(**options), "local-proposal")
                self.lib["proof"].assert_not_called()
                self.lib["publish"].assert_not_called()
        self.assertEqual(self.process(publish="local"), "local-commit")
        self.lib["publish"].assert_not_called()
        self.assertEqual(self.process(), "published")
        self.lib["publish"].assert_called_once_with(HEAD, FIX)

    def test_recovery_or_revoked_authorization_blocks_publication(self):
        for options in [dict(fresh=None), dict(fresh=1), dict(authorized=False)]:
            with self.subTest(options=options):
                self.assertNotEqual(self.process(**options), "published")
                self.lib["publish"].assert_not_called()

    def test_publish_checks_both_heads_and_never_forces_or_retries(self):
        def remote(*args):
            if args == ("remote", "get-url", "origin"):
                return origin
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return destination
            if args[0] == "ls-remote":
                self.assertEqual(args, ("ls-remote", "--exit-code", ORIGIN, "refs/heads/main"))
                return f"{tip}\trefs/heads/main\n"
            if args[0] == "push":
                self.assertEqual(args, ("push", "--no-follow-tags", ORIGIN, FIX + ":refs/heads/main"))
                raise subprocess.CalledProcessError(1, "push")
            self.fail(args)

        git = Mock(side_effect=remote)
        self.lib.update(current=Mock(return_value=FIX), git=git, authorized=Mock(return_value=True))
        origin, destination, tip = ORIGIN, ORIGIN, HEAD
        self.assertFalse(self.lib["publish"](HEAD, FIX))
        self.lib["current"].return_value = HEAD
        origin = destination = "https://example.invalid/other.git"
        self.assertFalse(self.lib["publish"](HEAD, FIX))
        origin = ORIGIN
        destination = ORIGIN + "\nhttps://example.invalid/other.git"
        self.assertFalse(self.lib["publish"](HEAD, FIX))
        destination, tip = ORIGIN, FIX
        self.assertFalse(self.lib["publish"](HEAD, FIX))
        tip = HEAD
        self.lib["authorized"].return_value = False
        self.assertFalse(self.lib["publish"](HEAD, FIX))
        self.lib["authorized"].return_value = True
        with self.assertRaises(subprocess.CalledProcessError):
            self.lib["publish"](HEAD, FIX)
        self.assertEqual(sum(c.args[0] == "push" for c in git.call_args_list), 1)

    def test_private_commit_preserves_main_worktree_and_staged_edits(self):
        root = self.lib["ROOT"]
        self.assertEqual(root, self.home / "dotfiles")
        (root / TOOL).parent.mkdir(parents=True)
        (root / TOOL).write_text(BEFORE)
        self.lib["ENV"].update(
            TMPDIR=str(self.home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
            GIT_ALLOW_PROTOCOL="", GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
            GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        git = self.lib["git"]
        self.run.side_effect = self.local_run
        git("init", "-q", "--template=", "-b", "main")
        git("add", TOOL)
        git("commit", "-qm", "fixture")
        head = git("rev-parse", "HEAD").strip()
        (root / "pending").write_text("keep")
        git("add", "pending")
        index = git("write-tree")
        rev = self.lib["commit"](head, TOOL, AFTER, self.home)
        self.assertEqual(git("rev-parse", "HEAD").strip(), head)
        self.assertEqual(git("write-tree"), index)
        self.assertEqual((root / TOOL).read_text(), BEFORE)
        self.assertEqual(git("show", rev + ":" + TOOL), AFTER)
        self.assertEqual(git("diff", "--name-only", head, rev).strip(), TOOL)
        self.assertEqual(set(git("for-each-ref", "--format=%(refname)").splitlines()),
                         {"refs/heads/main", "refs/heads/repair/" + rev[:16]})

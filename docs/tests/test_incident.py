"""Exercise the incident protocol with a disposable home and no Git or SSH."""
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "dot_local/bin/executable_dot-incident"
HEAD = "a" * 40


class IncidentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="incident-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / ".config/dotfiles"
        self.state = self.home / ".local/state/dotup"
        self.config.mkdir(parents=True)
        self.state.mkdir(parents=True)
        self.policy = self.config / "maintenance.json"
        self.policy.write_text('{"shared_repairs": true}')
        self.machine("mac-personal")
        self.start(patch.dict(os.environ, {"HOME": str(self.home), "PATH": "/fixture"}, clear=True))
        self.clock = self.start(patch("time.time", return_value=1_900_000_000))
        self.git = self.start(patch("subprocess.check_output", return_value=HEAD + "\n"))
        self.ssh = self.start(patch("subprocess.run"))
        lib = runpy.run_path(str(SOURCE))
        self.assertEqual(lib["HOME"], self.home)
        self.main = lib["main"]

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def machine(self, target):
        (self.config / "machine.json").write_text(json.dumps({
            "machine_type": target, "maintenance_host": target == "mac-dev"}))

    def record(self, attempts=2, failed=("skills",), codes=None, age=0, intervention=None):
        self.clock.return_value += 3600
        path = self.state / "step-codes.json"
        path.write_text(json.dumps({step: 17 for step in failed} if codes is None else codes))
        os.utime(path, (self.clock.return_value - age,) * 2)
        (self.state / "history.json").write_text(json.dumps({
            "failed": failed, "attempts": attempts, "checked": self.clock.return_value,
            "intervention": {"result": intervention} if intervention else None,
            "versions": {"node": "24.24.1", "private": "1.2.3", "python": "/private/path"},
            "observed": {"commands": ["private-tool"]}, "host": "private-host"}))
        self.main(["report", "failed"] if failed else ["report"])

    def signal(self):
        return {"machine_type": "mac-personal", "checked": self.clock.return_value,
                "failed": ["skills"], "attempts": 2, "revision": HEAD,
                "versions": {"node": "24.24.1"}, "codes": {"skills": 17}}

    def receive(self, payload):
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode()))):
            self.main(["receive"])

    def check_ssh(self, host, command):
        args = self.ssh.call_args.args[0]
        self.assertEqual(args[:2], ["/usr/bin/ssh", "-T"])
        self.assertEqual(args[-3:], [host, "~/.local/bin/dot-incident", command])
        for option in ("BatchMode=yes", "ForwardAgent=no", "IdentityAgent=none",
                       "ClearAllForwardings=yes", "StrictHostKeyChecking=yes",
                       "UpdateHostKeys=no", "ControlPath=none", "ForwardX11=no", "ConnectTimeout=5"):
            self.assertIn("-o" + option, args)
        self.assertTrue(self.ssh.call_args.kwargs["check"])
        self.assertEqual(self.ssh.call_args.kwargs["timeout"], 15)

    def test_air_reports_changes_only_and_filters_local_data(self):
        self.record(0, [])
        self.record(1)
        self.ssh.assert_not_called()
        self.git.assert_not_called()
        self.record()
        self.check_ssh("macmini", "receive")
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"]), self.signal())
        self.assertNotIn("private-", (self.state / "incident.json").read_text())
        self.record(3)
        self.main(["report", "skipped"])
        self.assertEqual(self.ssh.call_count, 1)
        self.git.return_value = "b" * 40
        self.record(4)
        self.assertEqual(self.ssh.call_count, 2)
        self.record(1, ["health"])
        self.assertEqual(self.ssh.call_count, 3)
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["failed"], [])
        self.record(2, ["health"])
        self.record(0, [])
        self.record(0, [])
        self.assertEqual(self.ssh.call_count, 5)
        recovery = json.loads(self.ssh.call_args.kwargs["input"])
        self.assertEqual((recovery["failed"], recovery["attempts"]), ([], 0))
        self.assertEqual(recovery["codes"], {})

    def test_local_intervention_waits_for_verification(self):
        self.record(1)
        self.record(intervention="attempted")
        self.main(["report", "skipped"])
        self.record(0, [])
        self.record(1)
        self.record(intervention="started")
        self.ssh.assert_not_called()
        self.git.assert_not_called()
        self.record(3, intervention="unresolved")
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"]),
                         dict(self.signal(), attempts=3))
        self.record(4, intervention="unresolved")
        self.ssh.assert_called_once()

    def test_superseded_pending_report_withdrawn_before_retry(self):
        self.ssh.side_effect = subprocess.TimeoutExpired("ssh", 15)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.record(failed=["health"])
        self.ssh.side_effect = None
        self.record(1)
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["failed"], [])
        self.record(intervention="attempted")
        self.main(["report", "skipped"])
        self.assertEqual(self.ssh.call_count, 2)

    def test_exit_code_changes_refresh_evidence_until_recovered(self):
        self.record(codes={"skills": 143}, intervention="failed")
        self.record(3, codes={"skills": 1})
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["codes"], {"skills": 1})
        self.record(4, codes={"skills": 1})
        self.assertEqual(self.ssh.call_count, 2)
        self.clock.return_value += 48 * 3600
        self.record(5, codes={"skills": 1})
        self.assertEqual(self.ssh.call_count, 3)

    def test_expired_delivery_dropped_on_skipped_hour(self):
        self.ssh.side_effect = subprocess.TimeoutExpired("ssh", 15)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.record()
        self.clock.return_value += 49 * 3600
        self.main(["report", "skipped"])
        self.ssh.assert_called_once()
        self.assertFalse(json.loads((self.state / "incident.json").read_text())["pending"])

    def test_exit_codes_require_fresh_matches_and_valid_integers(self):
        self.record(age=3600)
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["codes"], {})
        self.record(failed=["node"], codes={"node": 17, "unrelated": 3})
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["codes"], {})
        self.record(failed=["codex", "node", "python", "skills"],
                    codes={"codex": True, "node": -1, "python": 256, "skills": 255})
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["codes"], {"skills": 255})

    def test_air_retries_failed_delivery_even_on_skipped_hour(self):
        self.git.side_effect = FileNotFoundError
        self.ssh.side_effect = subprocess.TimeoutExpired("ssh", 15)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.record()
        expected = dict(self.signal(), revision=None)
        self.ssh.side_effect = None
        self.clock.return_value += 3600
        self.main(["report", "skipped"])
        self.main(["report", "skipped"])
        self.assertEqual(self.ssh.call_count, 2)
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"]), expected)

    def export(self):
        with patch("sys.stdout", io.StringIO()) as output:
            self.main(["export"])
            return json.loads(output.getvalue())

    def test_spark_exports_only_current_signal_and_never_connects(self):
        self.machine("dgx-spark")
        self.assertIsNone(self.export())
        self.record(1)
        self.assertIsNone(self.export())
        self.record()
        expected = dict(self.signal(), machine_type="dgx-spark")
        self.assertEqual(self.export(), expected)
        self.main(["report", "skipped"])
        self.assertEqual(self.export(), expected)
        self.record(0, [])
        self.assertEqual(self.export()["failed"], [])
        self.clock.return_value += 49 * 3600
        self.assertIsNone(self.export())
        self.ssh.assert_not_called()

    def test_spark_refuses_to_export_non_spark_or_unfiltered_data(self):
        self.machine("dgx-spark")
        for event in (self.signal(), dict(self.signal(), machine_type="dgx-spark", log="private")):
            (self.state / "incident.json").write_text(json.dumps({"event": event}))
            with patch("sys.stdout", io.StringIO()) as output, self.assertRaises(ValueError):
                self.main(["export"])
            self.assertEqual(output.getvalue(), "")

    def test_mini_polls_spark_and_accepts_only_its_signal(self):
        self.machine("mac-dev")
        self.ssh.return_value.stdout = b"null\n"
        self.main(["poll"])
        self.check_ssh("dgx-spark", "export")
        self.assertEqual(self.ssh.call_args.kwargs["stdin"], subprocess.DEVNULL)
        inbox = self.state / "inbox"
        self.assertFalse(inbox.exists())
        event = dict(self.signal(), machine_type="dgx-spark")
        with self.assertRaises(ValueError):
            self.receive(event)
        for data in (b"x" * 1025, b"shell banner\nnull", json.dumps(self.signal()).encode(),
                     json.dumps(dict(event, log="private")).encode()):
            self.ssh.return_value.stdout = data
            with self.assertRaises(ValueError):
                self.main(["poll"])
        self.assertFalse(inbox.exists())
        self.ssh.return_value.stdout = json.dumps(event).encode()
        self.main(["poll"])
        self.main(["poll"])
        self.ssh.side_effect = subprocess.TimeoutExpired("ssh", 15)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.main(["poll"])
        self.assertEqual(json.loads((inbox / "dgx-spark.json").read_text()), event)

    def test_only_authorized_roles_can_poll_or_export(self):
        for target, action in (("mac-personal", "poll"), ("mac-personal", "export"),
                               ("dgx-spark", "poll"), ("mac-dev", "export")):
            self.machine(target)
            with self.assertRaises(ValueError):
                self.main([action])
        self.policy.write_text('{"shared_repairs": false}')
        for target, action in (("dgx-spark", "export"), ("mac-dev", "poll")):
            self.machine(target)
            with self.assertRaises(ValueError):
                self.main([action])
        self.ssh.assert_not_called()

    def test_crashed_updater_does_not_replay_unchanged_history(self):
        self.record(0, [])
        self.main(["report", "failed"])
        self.main(["report", "skipped"])
        self.ssh.assert_not_called()
        self.clock.return_value += 3600
        self.main(["report", "failed"])
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["failed"], ["maintenance"])
        self.main(["report", "failed"])
        self.assertEqual(self.ssh.call_count, 1)
        self.main(["report"])
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"])["failed"], [])

    def test_missing_corrupt_and_stale_records_count_only_recent_failures(self):
        self.main(["report", "failed"])
        self.clock.return_value += 49 * 3600
        history = self.state / "history.json"
        history.write_text('{"checked":0,"attempts":99,"failed":["skills"]}')
        self.main(["report", "failed"])
        self.ssh.assert_not_called()
        history.write_text("unreadable")
        self.main(["report", "failed"])
        self.assertEqual(json.loads(self.ssh.call_args.kwargs["input"]),
                         dict(self.signal(), failed=["maintenance"], versions={}, codes={}))

    def test_mini_records_privately_and_rejects_conflicts(self):
        self.machine("mac-dev")
        self.record()
        self.ssh.assert_not_called()
        inbox = self.state / "inbox"
        self.assertEqual(inbox.stat().st_mode & 0o777, 0o700)
        self.assertEqual(json.loads((inbox / "mac-dev.json").read_text()),
                         dict(self.signal(), machine_type="mac-dev"))
        signal = self.signal()
        self.receive(signal)
        self.receive(signal)
        path = inbox / "mac-personal.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for changes in ({"checked": signal["checked"] - 1}, {"revision": None}):
            with self.assertRaises(ValueError):
                self.receive(dict(signal, **changes))
        self.assertEqual(json.loads(path.read_text()), signal)
        success = dict(signal, failed=[], attempts=0, codes={}, checked=signal["checked"] + 1)
        self.receive(success)
        self.assertEqual(json.loads(path.read_text()), success)

    def test_invalid_payload_never_reaches_inbox(self):
        self.machine("mac-dev")
        signal = self.signal()
        for changes in ({"machine_type": "../other"}, {"machine_type": "mac-dev"},
                        {"log": "redact"}, {"checked": 0}, {"codes": {"node": 17}},
                        {"codes": {"skills": True}}, {"codes": {"skills": 256}},
                        {"checked": signal["checked"] + 301}, {"failed": ["skills", "skills"]},
                        {"failed": ["/private/path"]}, {"attempts": True}, {"attempts": 1},
                        {"attempts": 1000}, {"failed": []}, {"revision": "a" * 39},
                        {"versions": {"other": "1.2.3"}}, {"versions": {"node": "1.2.3.4"}},
                        {"revision": "a" * 1025}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.receive(dict(signal, **changes))
        self.assertFalse((self.state / "inbox").exists())

    def test_only_mini_receives_and_shared_repairs_is_opt_in(self):
        with self.assertRaises(ValueError):
            self.receive(self.signal())
        self.machine("linux-dev")
        self.record()
        self.policy.write_text('{"shared_repairs": false}')
        self.machine("mac-personal")
        self.record()
        self.machine("mac-dev")
        self.record()
        with self.assertRaises(ValueError):
            self.receive(self.signal())
        self.ssh.assert_not_called()
        self.git.assert_not_called()
        self.assertFalse((self.state / "inbox").exists())

"""Exercise maintenance logic without launching a tool, model or SSH connection."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "dot_local/bin/executable_dot-maintain"


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="maintenance-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.state = self.home / ".local/state/dotup"
        self.state.mkdir(parents=True)
        self.env = patch.dict(os.environ, {"HOME": str(self.home), "PATH": "/fixture"}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        guard = patch("subprocess.run", side_effect=AssertionError("unexpected subprocess"))
        guard.start()
        self.addCleanup(guard.stop)
        self.lib = runpy.run_path(str(SOURCE))
        self.assertEqual(self.lib["HOME"], self.home)
        self.machine = {"machine_type": "mac-dev", "maintenance_host": True,
                        "mise_tools": {"node": "24.24", "python": "3.12"},
                        "managed_commands": ["known"], "managed_apps": ["Known"]}
        self.policy = {"watch": [], "agent": "disabled", "adapter": "dot-triage",
                       "repair_on": ["mac-personal", "mac-dev", "dgx-spark"]}
        self.calls = []
        self.observed = {"apps": ["Trial"], "commands": ["extra"]}
        self.releases = {"node": "24.24.0", "python": "3.12.13", "codex": "1.2.3", "claude": "3.2.1"}
        self.choice = "reshim"
        self.remote_status = {"stale": False, "attempts": 2, "failed": ["skills"]}
        self.globals = self.lib["record"].__globals__
        self.globals.update(command=self.stub, discover=lambda machine: self.observed)
        config = self.home / ".config/mise/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text('[tools]\n"node" = "24.24"\n"python" = "3.12"\n')

    def stub(self, *args, seconds=0, data=""):
        name = Path(args[0]).name
        self.calls.append((name, args[1:], data))
        if name == "ssh":
            return json.dumps(self.remote_status)
        if name == "dot-triage":
            if self.choice is None:
                raise FileNotFoundError
            return self.choice
        if name == "mise" and args[1] == "latest":
            return {"node": "26.1.0", "python": "3.12.15"}[args[2]]
        if name in self.releases:
            return self.releases[name]
        if name not in ("dot-notify", "mise", "sync-skills"):
            raise AssertionError(name)
        return ""

    def record(self, result):
        self.lib["record"](self.machine, self.policy, result)

    def calls_to(self, name):
        return [call for call in self.calls if call[0] == name]

    def test_broad_and_mismatched_pins_refused(self):
        self.assertEqual(self.lib["pinned"]("node", self.machine), "24.24")
        for value in ["24", "latest", "24.25", "24.2x", "24.24.1"]:
            self.machine["mise_tools"]["node"] = value
            with self.assertRaises(ValueError):
                self.lib["pinned"]("node", self.machine)

    def test_warning_versions_cannot_override_the_runtime(self):
        for name, actual, expected in [("node", "v24.24.1", "24.24.1"),
                                       ("python", "Python 3.12.13", "3.12.13")]:
            for lines in [[actual, "notice 1.0.0"], ["notice 1.0.0", actual]]:
                self.releases[name] = "\n".join(lines)
                self.assertEqual(self.lib["version"](name, "--version"), expected)
            self.releases[name] = actual + "\n" + actual
            self.assertIsNone(self.lib["version"](name, "--version"))

    def test_new_updater_needs_fresh_evidence(self):
        self.record("claude")
        self.lib["record"](self.machine, self.policy, "claude", changed=True)
        self.record("claude")
        self.assertEqual(self.lib["status"]()["attempts"], 1)
        self.record("claude")
        self.assertEqual(self.lib["status"]()["attempts"], 2)

    def test_an_unrelated_exit_does_not_count_as_a_second_timeout(self):
        codes = self.state / "step-codes.json"
        codes.write_text('{"claude":143}')
        self.record("claude")
        codes.write_text('{"claude":124}')
        self.record("claude")
        self.assertEqual(self.lib["status"]()["attempts"], 1)
        self.record("claude")
        self.assertEqual(self.lib["status"]()["attempts"], 2)

    def test_failed_health_check_preserves_previous_versions(self):
        versions = self.state / "versions.json"
        self.lib["snapshot"](self.machine, initial=True)
        self.releases["codex"] = "codex-cli 1.2.4"
        self.lib["snapshot"](self.machine)
        self.assertEqual(json.loads(versions.read_text())["codex"],
                         {"previous": "1.2.3", "current": "1.2.4"})
        before = versions.read_bytes()
        for release in ["3.13.0", "unavailable"]:
            self.releases["python"] = release
            with self.assertRaises(ValueError):
                self.lib["snapshot"](self.machine)
            self.assertEqual(versions.read_bytes(), before)

    def test_misleading_pin_in_another_table_is_rejected(self):
        (self.home / ".config/mise/config.toml").write_text(
            '[tools]\nnode = "latest"\n[env]\n"node" = "24.24"\n')
        with self.assertRaises(ValueError):
            self.lib["pinned"]("node", self.machine)

    def test_no_agent_or_remote_when_disabled_or_for_future_cloud(self):
        for _ in range(3):
            self.record("skills")
        self.assertEqual(self.lib["status"](), {"failed": ["skills"], "attempts": 3, "stale": False})
        self.assertFalse(self.calls)
        self.record("ok")
        self.assertEqual(self.lib["status"]()["attempts"], 0)
        self.machine.update(machine_type="linux-dev", maintenance_host=False)
        self.policy["agent"] = "codex"
        self.record("skills")
        self.record("skills")
        self.assertFalse(self.calls)

    def test_mini_decides_once_until_recovery_even_if_failure_changes(self):
        self.policy["agent"] = "codex"
        self.record("health,codex")
        self.assertFalse(self.calls)
        self.record("codex,health")
        self.record("health,codex")
        self.record("node")
        self.record("node")
        self.assertEqual(self.calls_to("dot-triage"), [("dot-triage", (), "codex,health\n")])
        self.assertEqual(self.calls_to("mise"), [("mise", ("reshim",), "")])
        self.assertEqual(len(self.calls_to("dot-notify")), 1)
        self.record("ok")
        self.assertNotIn("intervention", json.loads((self.state / "history.json").read_text()))
        self.record("health")
        self.record("health")
        self.assertEqual(len(self.calls_to("dot-triage")), 2)

    def test_unsafe_output_and_sensitive_steps_never_run(self):
        self.policy["agent"] = "codex"
        self.choice = "reshim; arbitrary"
        for failure in ("secrets", "chezmoi", "skills", "skills,secrets"):
            self.record(failure)
            self.record(failure)
        self.assertEqual(self.calls_to("dot-triage"), [("dot-triage", (), "skills\n")])
        self.assertFalse(self.calls_to("sync-skills"))
        self.assertFalse(self.calls_to("mise"))

    def test_air_and_spark_repair_locally_and_recheck_without_ssh(self):
        self.policy.update(watch=["other"], agent="codex")
        for machine in ("mac-personal", "dgx-spark"):
            self.calls.clear()
            self.machine.update(machine_type=machine, maintenance_host=False)
            self.choice = "skills"
            self.record("skills")
            self.assertFalse(self.calls)
            self.record("skills")
            self.assertEqual(self.calls_to("sync-skills"), [("sync-skills", ("--relink-only",), "")])
            self.assertEqual(len(self.calls_to("dot-triage")), 1)
            self.record("ok")
            self.assertFalse(self.calls_to("ssh"))
            self.assertFalse(self.calls_to("dot-notify"))
            events = json.loads((self.state / "history.json").read_text())["events"]
            self.assertEqual(events[-1]["kind"], "verified")
            # No model available: only the constrained local fallback is allowed.
            self.choice = None
            self.record("codex,health")
            self.record("codex,health")
            self.assertEqual(self.calls_to("mise"), [("mise", ("reshim",), "")])
            self.record("ok")

    def test_remote_is_status_only_and_redacts_unknown_input(self):
        self.policy.update(watch=["dgx-spark"], agent="codex")
        self.record("ok")
        ssh = self.calls_to("ssh")
        self.assertEqual(len(ssh), 1)
        self.assertEqual(ssh[0][1][-3:], ("dgx-spark", "~/.local/bin/dot-maintain", "status"))
        self.assertIn("-oStrictHostKeyChecking=yes", ssh[0][1])
        self.remote_status["failed"] = ["unexpected input"]
        self.record("ok")
        self.record("ok")
        self.assertFalse(self.calls_to("dot-triage"))
        self.assertEqual(len(self.calls_to("dot-notify")), 1)
        self.assertNotIn("unexpected input", str(self.calls))
        self.assertNotIn("unexpected input", (self.state / "history.json").read_text())

    def test_mixed_or_stale_failures_never_trigger_repairs(self):
        self.machine.update(machine_type="dgx-spark", maintenance_host=False)
        self.policy["agent"] = "codex"
        for failure in ("skills,secrets", "skills,chezmoi"):
            self.record(failure)
            self.record(failure)
        self.record("skills")
        data = self.state / "history.json"
        data.write_text(json.dumps({**json.loads(data.read_text()), "checked": 0}))
        self.record("skills")
        self.assertEqual(self.lib["status"]()["attempts"], 1)
        self.assertFalse(self.calls)

    def test_notification_failure_does_not_block_recovery_on_rollover(self):
        self.record("health")
        history = self.state / "history.json"
        history.write_text(json.dumps({**json.loads(history.read_text()), "month": "2000-01"}))
        def fail_notify(*args, **kwargs):
            if Path(args[0]).name == "dot-notify":
                raise subprocess.CalledProcessError(1, "dot-notify")
            return self.stub(*args, **kwargs)
        self.globals["command"] = fail_notify
        self.record("ok")
        self.assertEqual(self.lib["status"]()["failed"], [])
        self.assertEqual(json.loads(history.read_text())["events"][0]["kind"], "recovered")

    def test_monthly_report_keeps_discovery_local_and_advises_only(self):
        self.record("health")
        history = self.state / "history.json"
        previous = json.loads(history.read_text())
        previous.update(month="2000-01", checked=int(time.time()) - 49 * 3600)
        history.write_text(json.dumps(previous))
        self.assertTrue(self.lib["status"]()["stale"])
        self.observed = {"apps": ["Trial", "New"], "commands": []}
        self.record("ok")
        self.record("ok")
        report = json.loads((self.state / "report-2000-01.json").read_text())
        self.assertEqual(report["consider_managing"]["apps"], ["Trial"])
        self.assertEqual(report["runtime_review"], {"node": "26.1.0"})
        self.assertEqual(report["events"][0]["kind"], "failed")
        self.assertEqual(json.loads(history.read_text())["events"][0]["kind"], "recovered")
        self.assertEqual(len(self.calls_to("dot-notify")), 1)
        self.assertNotIn("Trial", str(self.calls))
        self.assertEqual(len(self.calls_to("mise")), 2)

    def test_discovery_lists_only_unmanaged_entries_and_never_executes_them(self):
        binary = self.home / ".local/bin"
        binary.mkdir()
        apps = self.home / "Applications"
        apps.mkdir()
        for name in ("known", "trial", "dotup"):
            (binary / name).touch(mode=0o700)
        for name in ("Known", "Downloaded"):
            (apps / (name + ".app")).mkdir()
        paths = Path.glob
        def isolated_glob(path, pattern):
            if path == Path("/Applications"):
                return iter(())
            return paths(path, pattern)
        with patch.object(Path, "glob", isolated_glob):
            result = self.lib["discover"](self.machine)
        self.assertEqual(result, {"apps": ["Downloaded"], "commands": ["trial"]})
        self.assertTrue((binary / "trial").exists())

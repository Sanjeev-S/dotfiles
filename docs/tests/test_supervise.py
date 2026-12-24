"""Exercise scheduled updates in a temporary home with every child mocked."""
import configparser
import io
import json
import os
from pathlib import Path
import plistlib
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "dot_local/bin/executable_dot-supervise"


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="supervise-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.config = self.home / ".config/dotfiles"
        self.config.mkdir(parents=True)

    def configure(self, machine="mac-dev", host=True, **overrides):
        inventory = {"machine_type": machine, "maintenance_host": host}
        policy = {"shared_repairs": True, "agent": "codex",
                  "repair_on": ["mac-personal", "mac-dev", "dgx-spark"], **overrides}
        (self.config / "machine.json").write_text(json.dumps(inventory))
        (self.config / "maintenance.json").write_text(json.dumps(policy))

    def supervise(self, *outcomes):
        env = {"HOME": str(self.home), "PATH": "/fixture", "USER": "fixture"}
        inherited = dict(env, GH_TOKEN="fixture", OP_SERVICE_ACCOUNT_TOKEN="fixture",
                         OPENAI_API_KEY="fixture", SSH_AUTH_SOCK="/fixture/socket")
        responses = [subprocess.CompletedProcess([], rc) if isinstance(rc, int) else rc
                     for rc in outcomes]
        with patch.dict(os.environ, inherited, clear=True), patch("os.umask"), \
                patch("sys.stderr", new_callable=io.StringIO) as errors, \
                patch("subprocess.run", side_effect=responses) as run:
            result = runpy.run_path(str(SOURCE))["main"]()
        self.assertEqual(run.call_count, len(outcomes))
        commands = []
        for child in run.call_args_list:
            executable, *args = child.args[0]
            self.assertEqual(executable.parent, self.home / ".local/bin")
            self.assertEqual(child.kwargs["env"], dict(env, DOTUP_SUPERVISED="1"))
            self.assertEqual(child.kwargs["cwd"], self.home)
            self.assertEqual(child.kwargs["stdin"], subprocess.DEVNULL)
            commands.append((executable.name, *args))
        self.assertEqual(commands[0], ("dotup",))
        self.errors = errors.getvalue()
        return result, commands[1:]

    def test_mini_reports_and_ticks_even_after_failure_or_skip(self):
        self.configure()
        for code, status, result in [(0, (), 0), (9, ("failed",), 9), (75, ("skipped",), 0)]:
            with self.subTest(code=code):
                self.assertEqual(self.supervise(code, 0, 0, 0), (result, [
                    ("dot-incident", "report", *status), ("dot-incident", "poll"),
                    ("dot-repair", "tick")]))

    def test_only_designated_mini_ticks(self):
        for machine, host in [("mac-personal", False), ("dgx-spark", False),
                              ("mac-dev", False), ("mac-personal", True)]:
            with self.subTest(machine=machine, host=host):
                self.configure(machine, host)
                self.assertEqual(self.supervise(1, 0), (1, [("dot-incident", "report", "failed")]))

    def test_transport_failure_preserves_updater_result_and_mini_tick(self):
        self.configure()
        for code, error, expected in [(0, 255, 0), (75, 255, 0),
                                      (9, subprocess.TimeoutExpired("report", 40), 9)]:
            with self.subTest(code=code):
                result, commands = self.supervise(code, error, 0, 0)
                self.assertEqual(result, expected)
                self.assertEqual(commands[-1], ("dot-repair", "tick"))
                self.assertIn("report pending", self.errors)

    def test_failed_tick_surfaces_without_masking_update_failure(self):
        self.configure()
        self.assertEqual(self.supervise(0, 0, 0, FileNotFoundError())[0], 1)
        self.assertEqual(self.supervise(9, 0, 0, 1)[0], 9)

    def test_spark_unavailable_does_not_block_other_reports(self):
        self.configure()
        result, commands = self.supervise(0, 0, 255, 0)
        self.assertEqual(result, 0)
        self.assertIn("Spark report unavailable", self.errors)
        self.assertEqual(commands[-1], ("dot-repair", "tick"))
        self.configure(repair_on=["mac-dev"])
        self.assertEqual(self.supervise(75, 0, 0)[1], [
            ("dot-incident", "report", "skipped"), ("dot-repair", "tick")])

    def test_disabled_or_excluded_machines_only_run_updater(self):
        for policy in [{"shared_repairs": False}, {"agent": "disabled"},
                       {"machine": "linux-dev", "host": False}]:
            with self.subTest(policy=policy):
                self.configure(**policy)
                self.assertEqual(self.supervise(75), (0, []))
                self.assertEqual(self.supervise(9), (9, []))

    def test_missing_or_invalid_inventory_does_not_prevent_update(self):
        self.assertEqual(self.supervise(0), (1, []))
        self.assertIn("inventory", self.errors)
        for name, content in [("maintenance", "{"), ("maintenance", "[]"),
                              ("machine", '{"machine_type":"mac-dev"}'),
                              ("machine", '{"machine_type":"mac-dev","maintenance_host":1}')]:
            with self.subTest(name=name, content=content):
                self.configure()
                (self.config / f"{name}.json").write_text(content)
                self.assertEqual(self.supervise(0), (1, []))
                self.assertEqual(self.supervise(9), (9, []))
                self.assertIn("inventory", self.errors)


class SchedulerTests(unittest.TestCase):
    def test_launchd_runs_supervisor_hourly(self):
        template = ROOT / "private_Library/LaunchAgents/com.sanjeev.dotup.plist.tmpl"
        job = plistlib.loads(template.read_bytes().replace(b"{{ .chezmoi.homeDir }}", b"/fixture"))
        self.assertEqual(job["ProgramArguments"], ["/fixture/.local/bin/dot-supervise"])
        self.assertEqual(job["StartCalendarInterval"], {"Minute": 0})

    def test_systemd_runs_supervisor_hourly(self):
        units = ROOT / "dot_config/systemd/user"
        config = configparser.ConfigParser(interpolation=None)
        config.read([units / "dotup.timer", units / "dotup.service"])
        self.assertEqual(config["Timer"]["OnUnitActiveSec"], "1h")
        self.assertEqual(config["Timer"]["Unit"], "dotup.service")
        self.assertEqual(config["Service"]["ExecStart"], "%h/.local/bin/dot-supervise")

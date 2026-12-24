"""Exercise dot-health with fake tools in a disposable home."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


HELPER = Path(__file__).resolve().parents[2] / "dot_local/bin/executable_dot-health"


class HealthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="health-test-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / ".local/bin"
        self.state = self.home / ".local/state/dotup"
        config = self.home / ".config/dotfiles"
        for path in (self.bin, self.state, config):
            path.mkdir(parents=True)
        (config / "machine.json").write_text(json.dumps({
            "machine_type": "mac-dev", "alert_after_hours": 30,
            "mise_tools": {"node": "24.24", "python": "3.12"}}))
        self.fake("node", "echo v24.24.1")
        self.fake("python", "echo Python 3.12.9")
        self.fake("codex", "echo codex-cli 0.180.0")
        self.fake("claude", "echo '2.1.358 (Claude Code)'")
        self.fake("mise", 'case "$2" in node@24) echo 24.25.0;; python@3) echo 3.12.9;; esac')
        self.fake("dot-notify", '[ "$1" = "dotup failed" ] || echo "$2" >> "$HOME/news"; [ "$1" != "dotup failed" ] || echo "$2" >> "$HOME/sent"; [ ! -e "$HOME/offline" ]')

    def fake(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def run_health(self, *args):
        return subprocess.run(["/usr/bin/python3", "-I", str(HELPER), *args], text=True, timeout=20,
                              capture_output=True, env={"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin"})

    def age(self, name, hours):
        path = self.state / name
        path.touch()
        then = time.time() - hours * 3600
        os.utime(path, (then, then))

    def sent(self):
        path = self.home / "sent"
        return path.read_text().splitlines() if path.exists() else []

    def test_healthy_tools_and_newer_line(self):
        result = self.run_health("check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads((self.state / "versions.json").read_text())["newer"], {"node": "24.25.0"})

    def test_newer_line_is_announced_once(self):
        news = self.home / "news"
        (self.home / "offline").touch()
        self.run_health("check")
        (self.home / "offline").unlink()
        for _ in range(3):
            self.assertEqual(self.run_health("check").returncode, 0)
        # One undelivered attempt, then one delivered. Patches stay quiet.
        self.fake("mise", 'case "$2" in node@24) echo 24.25.3;; esac')
        self.run_health("check")
        self.assertEqual(news.read_text().splitlines(), ["mac-dev: node 24.25.0"] * 2)
        self.fake("mise", 'case "$2" in node@24) echo 24.26.0;; esac')
        self.run_health("check")
        self.assertEqual(news.read_text().splitlines()[-1], "mac-dev: node 24.26.0")

    def test_missing_tool_or_wrong_line_fails(self):
        self.fake("node", "echo v24.2.0")  # Must not match the 24.24 line.
        (self.bin / "codex").unlink()
        result = self.run_health("check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("node", result.stdout)
        self.assertIn("codex", result.stdout)

    def test_alert_waits_until_overdue_then_repeats_daily(self):
        self.age("last-success", 29)
        self.run_health("alert", "secrets")
        self.assertEqual(self.sent(), [])
        self.age("last-success", 31)
        self.run_health("alert", "secrets")
        self.assertEqual(self.sent(), ["mac-dev: no clean update for 31h. Failing: secrets"])
        self.run_health("alert", "secrets")
        self.assertEqual(len(self.sent()), 1)
        self.age("last-alert", 24)
        self.run_health("alert", "secrets")
        self.assertEqual(len(self.sent()), 2)

    def test_undelivered_alert_is_retried(self):
        (self.home / "offline").touch()
        self.assertIn("not delivered", self.run_health("alert", "chezmoi").stdout)
        self.assertFalse((self.state / "last-alert").exists())
        (self.home / "offline").unlink()
        self.run_health("alert", "chezmoi")
        self.assertTrue((self.state / "last-alert").exists())

    def test_status_reports_silence_as_overdue(self):
        self.age("last-success", 1)
        fresh = self.run_health("status")
        self.assertEqual((fresh.returncode, json.loads(fresh.stdout)["overdue"]), (0, False))
        self.age("last-success", 200)
        (self.state / "last-failure").write_text('{"failed":"chezmoi,codex"}')
        stale = self.run_health("status")
        self.assertEqual(stale.returncode, 1)
        self.assertEqual(json.loads(stale.stdout)["failed"], ["chezmoi", "codex"])


if __name__ == "__main__":
    unittest.main()

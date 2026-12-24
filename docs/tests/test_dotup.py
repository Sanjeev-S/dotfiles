"""Run with python3 -B -m unittest discover -s docs/tests -v."""

import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


REPO = Path(__file__).resolve().parents[2]


class DotupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dotup-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / ".local/state/dotup"
        self.state.mkdir(parents=True)
        self.bin = self.root / ".local/bin"
        self.bin.mkdir(parents=True)
        # Every external updater and credential helper is a local fake.
        source = (REPO / "dot_local/bin/executable_dotup").read_text()
        self.script = self.root / "dotup"
        self.script.write_text(source)
        self.write_command("git", '''
case "$3" in
  symbolic-ref) echo main ;;
  status) if [ -e "$FIXTURE/dirty" ]; then echo " M local"; fi ;;
  fetch)
    echo fetch >> "$FIXTURE/git-calls"
    if [ -e "$FIXTURE/race" ]; then touch "$FIXTURE/dirty"; fi ;;
  merge) echo merge >> "$FIXTURE/git-calls" ;;
  rev-parse) echo same ;;
  *) exit 1 ;;
esac
''')
        self.write_command("dot-maintain", '''
echo "$*" >> "$FIXTURE/maintenance-calls"
if [ "$1 $2" = "pinned node" ] && [ -e "$FIXTURE/broad" ]; then exit 1; fi
''')
        self.write_command("dot-notify", 'echo "$*" >> "$FIXTURE/ntfy-calls"\n')
        self.write_command("chezmoi", '''
[ -z "$OP_SERVICE_ACCOUNT_TOKEN$HF_TOKEN$NTFY_TOPIC" ] || exit 21
echo entered >> "$FIXTURE/entries"
touch "$FIXTURE/entered"
while [ -e "$FIXTURE/hold" ]; do sleep 0.05; done
''')
        for name in ("secrets-refresh", "sync-skills", "brew", "node"):
            self.write_command(name, "exit 0\n")
        self.write_command("mise", 'echo "$*" >> "$FIXTURE/mise-calls"\n')
        self.write_command("npm", 'echo called >> "$FIXTURE/npm-calls"; exit 1\n')
        self.write_command("curl", '''
if [ -e "$FIXTURE/fail" ] && [[ "$*" == *claude.ai* ]]; then
  echo 'exit 9'
else
  echo 'exit 0'
fi
''')
        secrets = self.root / ".config/dotfiles/secrets.sh"
        secrets.parent.mkdir(parents=True)
        for path in [secrets, secrets.with_name(".env")]:
            path.write_text('touch "$FIXTURE/sourced"\n')
        # Short, so a watchdog orphaned by a killed run does not linger.
        self.env = dict(HOME=str(self.root), FIXTURE=str(self.root), DOTUP_STEP_TIMEOUT="20",
                        OP_SERVICE_ACCOUNT_TOKEN="fixture", HF_TOKEN="fixture", NTFY_TOPIC="fixture",
                        SHELL="/bin/zsh",
                        PATH=f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin")

    def write_command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(0o755)

    def run_dotup(self, *args):
        process = subprocess.Popen(["/bin/bash", str(self.script), *args],
                                   env=self.env, text=True, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=True)
        try:
            out, err = process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            out, err = process.communicate(timeout=3)
            self.fail(f"dotup did not finish: {out}{err}")
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    def start_blocked(self):
        (self.root / "hold").touch()
        process = subprocess.Popen(["/bin/bash", str(self.script), "--force"],
                                   env=self.env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   start_new_session=True)

        def stop():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)

        self.addCleanup(stop)
        deadline = time.monotonic() + 5
        while not (self.root / "entered").exists():
            if process.poll() is not None or time.monotonic() > deadline:
                self.fail("first run did not enter chezmoi")
            time.sleep(0.02)
        return process

    def test_concurrent_force_skips_without_changing_log_or_markers(self):
        (self.state / "last-failure").write_text("previous failure\n")
        first = self.start_blocked()
        before = (self.state / "last-run.log").read_text()
        second = self.run_dotup("--force")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("another run is active", second.stdout)
        self.assertEqual((self.root / "entries").read_text(), "entered\n")
        self.assertEqual((self.state / "last-run.log").read_text(), before)
        self.assertEqual((self.state / "last-failure").read_text(), "previous failure\n")
        self.assertFalse((self.state / "last-success").exists())
        (self.root / "hold").unlink()
        self.assertEqual(first.wait(timeout=5), 0)

    def test_failure_recovery_and_daily_gate(self):
        (self.root / "fail").touch()
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 1)
        self.assertIn('"failed":"claude"', (self.state / "last-failure").read_text())
        self.assertEqual((self.state / "step-codes.json").read_text().strip(), '{"claude":9}')
        self.assertFalse((self.state / "last-success").exists())
        (self.root / "fail").unlink()
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        self.assertFalse((self.state / "last-failure").exists())
        self.assertTrue((self.state / "last-success").exists())
        self.assertEqual(self.run_dotup().returncode, 0)
        self.assertEqual((self.root / "entries").read_text(), "entered\nentered\n")

    def test_lock_recovers_after_process_group_is_killed(self):
        first = self.start_blocked()
        os.killpg(first.pid, signal.SIGKILL)
        first.wait(timeout=5)
        (self.root / "hold").unlink()
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("==> dotup ok", result.stdout)

    def calls(self, name):
        path = self.root / f"{name}-calls"
        return path.read_text().splitlines() if path.exists() else []

    def test_process_left_behind_by_a_step_does_not_hold_the_lock(self):
        # The orphan keeps dotup's stdout open, which keeps tee alive.
        self.write_command("sync-skills", '''
[ -e "$FIXTURE/orphan" ] && { sleep 8 & }
exit 0
''')
        (self.root / "orphan").touch()
        first = subprocess.run(["/bin/bash", str(self.script), "--force"], env=self.env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5)
        self.assertEqual(first.returncode, 0)
        (self.root / "orphan").unlink()
        second = self.run_dotup("--force")
        self.assertNotIn("another run is active", second.stdout)
        self.assertIn("==> dotup ok", second.stdout)

    def test_stalled_step_is_killed_and_reported(self):
        self.write_command("secrets-refresh", "sleep 30\n")
        self.env["DOTUP_STEP_TIMEOUT"] = "1"
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("[secrets] timed out after 1s", result.stdout)
        self.assertEqual((self.state / "step-codes.json").read_text().strip(), '{"secrets":124}')
        self.assertFalse(list(self.state.glob("watchdog-*")))
        self.assertIn('"failed":"secrets"', (self.state / "last-failure").read_text())
        # Later steps still ran.
        self.assertIn("upgrade --global -y --no-prune python", self.calls("mise"))

    def test_vendor_exit_does_not_claim_a_watchdog_timeout(self):
        self.write_command("sync-skills", "exit 124\n")
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual((self.state / "step-codes.json").read_text().strip(), '{"skills":1}')

    def test_new_failure_pushes_once(self):
        (self.root / "fail").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual(len(self.calls("ntfy")), 1)
        self.assertIn("dotup failed on", self.calls("ntfy")[0])
        self.assertNotIn("fixture", self.calls("ntfy")[0])
        # The hourly retry of the same failure stays quiet.
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual(len(self.calls("ntfy")), 1)

    def test_pinned_upgrades_keep_versions_and_unmanaged_installs(self):
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        mise = self.calls("mise")
        self.assertIn("install -y npm:@openai/codex", mise)
        upgrades = [line for line in mise if line.startswith("upgrade")]
        self.assertEqual(upgrades, ["upgrade --global -y --no-prune " + tools for tools in [
            "npm:@openai/codex", "node", "python",
            "npm:gh-axi npm:tasks-axi npm:quota-axi npm:chrome-devtools-axi npm:lavish-axi",
        ]])
        self.assertFalse(any(line.startswith("prune") for line in mise))
        self.assertEqual(self.calls("npm"), [])
        self.assertFalse((self.root / "sourced").exists())
        self.assertEqual(self.calls("maintenance"),
                         ["baseline", "pinned node", "pinned python", "health", "record ok"])

    def test_uncertain_pin_blocks_only_that_runtime(self):
        (self.root / "broad").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertNotIn("upgrade --global -y --no-prune node", self.calls("mise"))
        self.assertIn("upgrade --global -y --no-prune python", self.calls("mise"))
        self.assertIn("record node", self.calls("maintenance"))

    def test_local_changes_stop_source_apply(self):
        (self.root / "dirty").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertFalse((self.root / "entered").exists())
        self.assertEqual(self.calls("git"), [])
        self.assertIn("record chezmoi", self.calls("maintenance"))

    def test_edit_during_fetch_stops_merge_and_apply(self):
        (self.root / "race").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertFalse((self.root / "entered").exists())
        self.assertEqual(self.calls("git"), ["fetch"])

    def test_failed_forced_update_retries_even_with_recent_success(self):
        self.assertEqual(self.run_dotup().returncode, 0)
        (self.root / "fail").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        (self.root / "fail").unlink()
        self.assertEqual(self.run_dotup().returncode, 0)
        self.assertFalse((self.state / "last-failure").exists())
        self.assertEqual(self.calls("git"), ["fetch", "merge"] * 3)

    def test_failed_codex_install_keeps_the_npm_copy(self):
        (self.root / "npm-root/@openai/codex").mkdir(parents=True)
        self.write_command("mise", '''
echo "$*" >> "$FIXTURE/mise-calls"
[ "$1 $3" != "install npm:@openai/codex" ]
''')
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 1)
        self.assertIn('"failed":"codex"', (self.state / "last-failure").read_text())
        self.assertEqual(self.calls("npm"), [])
        self.assertNotIn("upgrade --global -y --no-prune npm:@openai/codex", self.calls("mise"))

    def test_existing_tailscale_app_does_not_invoke_brew_install(self):
        from test_machine_inventory import render
        source = (REPO / ".chezmoiscripts/run_onchange_before_02-install-packages.sh.tmpl").read_text()
        rendered = render("mac-personal", "darwin", source)
        apps = self.root / "Applications"
        (apps / "Tailscale.app").mkdir(parents=True)
        self.write_command("brew", 'echo "$*" >> "$FIXTURE/brew-calls"\n')
        # Execute just this one known guard with a fake brew. Never run the installer.
        guard = '[ -d "/Applications/Tailscale.app" ] || brew install --cask --adopt tailscale-app'
        self.assertIn(guard, rendered.splitlines())
        script = guard.replace("/Applications/", f"{apps}/")
        env = {"PATH": str(self.bin), "FIXTURE": str(self.root), "HOME": str(self.root)}
        subprocess.run(["/bin/bash"], input=script, text=True, env=env, cwd=self.root,
                       capture_output=True, check=True, timeout=5)
        # A skipped installation never creates the fake brew's call log.
        self.assertEqual(self.calls("brew"), [])
        # Bootstrap must still install the app when it is absent.
        (apps / "Tailscale.app").rmdir()
        subprocess.run(["/bin/bash"], input=script, text=True, env=env, cwd=self.root,
                       capture_output=True, check=True, timeout=5)
        self.assertEqual(self.calls("brew"), ["install --cask --adopt tailscale-app"])


if __name__ == "__main__":
    unittest.main()

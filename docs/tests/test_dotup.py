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
        # Redirect path references in the fixture, without changing HOME or
        # allowing any real updater or credential helper to execute.
        source = (REPO / "dot_local/bin/executable_dotup").read_text()
        self.script = self.root / "dotup"
        self.script.write_text(source.replace("$HOME", str(self.root)))
        self.write_command("git", '''
case "$3" in
  symbolic-ref) echo main ;;
  status) [ ! -e "$FIXTURE/dirty" ] || echo " M local" ;;
  pull) echo pull >> "$FIXTURE/order"; echo "$*" >> "$FIXTURE/git-calls"; [ ! -e "$FIXTURE/no-network" ] ;;
esac
''')
        self.write_command("dot-health", '''
echo "$*" >> "$FIXTURE/health-calls"
[ "$1" != check ] || [ ! -e "$FIXTURE/unhealthy" ]
''')
        self.write_command("chezmoi", '''
[ -z "$OP_SERVICE_ACCOUNT_TOKEN$HF_TOKEN$NTFY_TOPIC" ] || exit 21
echo "$*" >> "$FIXTURE/chezmoi-calls"
case "$*" in *" diff "*) echo diff >> "$FIXTURE/order"; cat "$FIXTURE/drift" 2>/dev/null; exit 0 ;; esac
echo apply >> "$FIXTURE/order"
echo entered >> "$FIXTURE/entries"
touch "$FIXTURE/entered"
while [ -e "$FIXTURE/hold" ]; do sleep 0.05; done
''')
        for name in ("secrets-refresh", "sync-skills", "brew", "node"):
            self.write_command(name, "exit 0\n")
        self.write_command("mise", 'echo "$*" >> "$FIXTURE/mise-calls"\n')
        self.write_command("npm", '''
case "$1" in
  root) echo "$FIXTURE/npm-root" ;;
  *) echo "$*" >> "$FIXTURE/npm-calls" ;;
esac
''')
        self.write_command("curl", '''
if [ -e "$FIXTURE/fail" ] && [[ "$*" == *claude.ai* ]]; then
  echo 'exit 9'
else
  echo 'exit 0'
fi
''')
        secrets = self.root / ".config/dotfiles/secrets.sh"
        secrets.parent.mkdir(parents=True)
        for path in (secrets, secrets.with_name(".env")):
            path.write_text('touch "$FIXTURE/sourced"\n')
        # Short, so a watchdog orphaned by a killed run does not linger.
        self.env = dict(os.environ, FIXTURE=str(self.root), DOTUP_STEP_TIMEOUT="20",
                        OP_SERVICE_ACCOUNT_TOKEN="fixture", HF_TOKEN="fixture", NTFY_TOPIC="fixture",
                        SHELL="/bin/zsh", ZSH_CUSTOM=str(self.root / ".oh-my-zsh/custom"),
                        COMPOSIO_INSTALL_DIR=str(self.root / ".composio"),
                        PATH=f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin")
        for plugin in ("zsh-autosuggestions", "zsh-syntax-highlighting"):
            (self.root / ".oh-my-zsh/custom/plugins" / plugin).mkdir(parents=True)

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
        self.assertIn('"failed":"secrets"', (self.state / "last-failure").read_text())
        # Later steps still ran.
        self.assertIn("prune -y node npm:@openai/codex", self.calls("mise"))

    def test_failure_is_handed_to_the_alert_check(self):
        (self.root / "fail").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual(self.calls("health"), ["check", "alert claude"])  # And no ping.
        (self.root / "fail").unlink()
        (self.state / "last-alert").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        self.assertFalse((self.state / "last-alert").exists())
        self.assertEqual(self.calls("health")[-1], "ping")

    def test_failed_health_check_fails_the_run(self):
        (self.root / "unhealthy").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual(self.calls("health")[-1], "alert health")

    def test_installers_never_see_or_load_credentials(self):
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        self.assertFalse((self.root / "sourced").exists())

    def test_source_update_keeps_a_copy_of_overwritten_drift(self):
        (self.root / "drift").write_text("-local setting\n")
        for day in range(12):
            (self.state / f"overwritten-202001{day + 10}-000000.diff").write_text("old\n")
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        kept = sorted(self.state.glob("overwritten-*.diff"))
        self.assertEqual(len(kept), 10)
        self.assertEqual(kept[-1].read_text(), "-local setting\n")
        self.assertEqual(kept[-1].stat().st_mode & 0o777, 0o600)
        # Recorded before the pull, so it never holds upstream changes.
        self.assertIn(" diff ", self.calls("chezmoi")[0])
        self.assertEqual((self.root / "order").read_text().split(), ["diff", "pull", "apply"])
        self.assertTrue(self.calls("chezmoi")[-1].endswith("--no-tty apply --force"))
        # A run without drift adds and removes nothing.
        (self.root / "drift").unlink()
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        self.assertEqual(sorted(self.state.glob("overwritten-*.diff")), kept)

    def test_failed_pull_does_not_apply(self):
        (self.root / "no-network").touch()
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertFalse(any("apply" in call for call in self.calls("chezmoi")))
        self.assertEqual(list(self.state.glob("overwritten-*")), [])
        self.assertIn("alert chezmoi", self.calls("health"))

    def test_unfinished_edits_hold_the_source_then_fail(self):
        (self.root / "dirty").touch()
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("source update on hold", result.stdout)
        self.assertEqual(self.calls("git") + self.calls("chezmoi"), [])
        held = self.state / "source-held"
        old = time.time() - 4 * 86400
        os.utime(held, (old, old))
        self.assertEqual(self.run_dotup("--force").returncode, 1)
        self.assertEqual(self.calls("chezmoi"), [])
        (self.root / "dirty").unlink()
        self.assertEqual(self.run_dotup("--force").returncode, 0)
        self.assertFalse(held.exists())

    def test_node_and_codex_upgrade_without_pruning_running_versions(self):
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        mise = self.calls("mise")
        self.assertIn("upgrade -y --no-prune node", mise)
        self.assertIn("install -y npm:@openai/codex", mise)
        self.assertIn("upgrade -y --no-prune npm:@openai/codex", mise)
        # A bare `upgrade`, `upgrade --prune` and a bare `prune` all delete
        # versions that are in use or installed for `mise exec`.
        self.assertEqual([c for c in mise if c.startswith("upgrade")], [
            "upgrade -y --no-prune npm:@openai/codex",
            "upgrade -y --no-prune node",
            "upgrade -y --no-prune python",
            "upgrade -y npm:gh-axi npm:tasks-axi npm:quota-axi "
            "npm:chrome-devtools-axi npm:lavish-axi",
        ])
        self.assertEqual([c for c in mise if c.startswith("prune")],
                         ["prune -y node npm:@openai/codex"])
        self.assertEqual(mise[-1], "prune -y node npm:@openai/codex")
        self.assertEqual(self.calls("npm"), [])

    def test_idle_npm_codex_is_retired(self):
        (self.root / "npm-root/@openai/codex").mkdir(parents=True)
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.calls("npm"), ["uninstall -g @openai/codex"])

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
        self.assertNotIn("upgrade -y --no-prune npm:@openai/codex", self.calls("mise"))

    def test_running_npm_codex_is_left_alone_without_failing(self):
        legacy = self.root / "npm-root/@openai/codex"
        legacy.mkdir(parents=True)
        runner = legacy / "codex"
        runner.write_text("#!/bin/bash\nsleep 30\n")
        runner.chmod(0o755)
        process = subprocess.Popen([str(runner)], start_new_session=True)
        self.addCleanup(lambda: (os.killpg(process.pid, signal.SIGKILL), process.wait()))
        result = self.run_dotup("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("leaving it for a later run", result.stdout)
        self.assertEqual(self.calls("npm"), [])
        self.assertIn("upgrade -y --no-prune npm:@openai/codex", self.calls("mise"))
        self.assertTrue((self.state / "last-success").exists())

    def test_existing_tailscale_app_does_not_invoke_brew_install(self):
        source = (REPO / ".chezmoiscripts/run_onchange_before_02-install-packages.sh.tmpl").read_text()
        # Exercise the laptop branch on either test host, with no config secrets.
        from test_machine_inventory import render
        rendered = render("mac-personal", "darwin", source)
        apps = self.root / "Applications"
        (apps / "Tailscale.app").mkdir(parents=True)
        for name in ("Karabiner-Elements", "Infinitary", "Herdr", "iTerm", "Ghostty"):
            (apps / f"{name}.app").mkdir()
        self.write_command("herdr-core", "exit 0\n")
        self.write_command("brew", 'echo "$*" >> "$FIXTURE/brew-calls"\n')
        self.write_command("bun", "exit 0\n")
        composio = self.root / ".composio/composio"
        composio.parent.mkdir()
        composio.touch()
        composio.chmod(0o755)
        script = rendered.replace("$HOME", str(self.root)).replace("/Applications/", f"{apps}/")
        subprocess.run(["/bin/bash"], input=script, text=True, env=self.env,
                       capture_output=True, check=True, timeout=5)
        calls = (self.root / "brew-calls").read_text()
        self.assertNotIn("tailscale-app", calls)
        # Bootstrap must still install the app when it is absent.
        (apps / "Tailscale.app").rmdir()
        subprocess.run(["/bin/bash"], input=script, text=True, env=self.env,
                       capture_output=True, check=True, timeout=5)
        self.assertIn("install --cask --adopt tailscale-app",
                      (self.root / "brew-calls").read_text())


if __name__ == "__main__":
    unittest.main()

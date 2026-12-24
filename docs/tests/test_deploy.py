"""Deploy the real source tree into a disposable home with real Git and chezmoi.

Install scripts are left out of the copied source, so nothing gets installed.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


REPO = Path(__file__).resolve().parents[2]
UPDATER = (REPO / "dot_local/bin/executable_dotup").read_text()
MACHINE = "mac-dev" if sys.platform == "darwin" else "dgx-spark"


def function(name):
    start = UPDATER.index(f"\n{name}() {{")
    return UPDATER[start:UPDATER.index("\n}\n", start) + 3]


class DeployTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="deploy-test-")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home, self.origin = root / "home", root / "origin"
        self.state = self.home / ".local/state/dotup"
        self.state.mkdir(parents=True)
        # Match a real machine before this directory became managed.
        self.config = self.home / ".config/dotfiles"
        self.config.mkdir(parents=True)
        self.config.chmod(0o700)
        account = self.config / ".env"
        account.write_text("export OP_SERVICE_ACCOUNT_TOKEN=ops_fixture\n")
        account.chmod(0o600)
        chezmoi = self.home / ".config/chezmoi/chezmoi.toml"
        chezmoi.parent.mkdir()
        chezmoi.write_text(f'[data]\nmachine_type = "{MACHINE}"\nemail = "test@example.invalid"\n')
        tools = {str(Path(shutil.which(name)).parent) for name in ("chezmoi", "git")}
        self.env = {"HOME": str(self.home), "PATH": ":".join([*sorted(tools), "/usr/bin", "/bin"]),
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
        shutil.copytree(REPO, self.origin, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".chezmoiscripts", "docs"))
        self.git(self.origin, "init", "-q", "-b", "main")
        self.commit("first")
        self.git(root, "clone", "-q", str(self.origin), str(self.home / "dotfiles"))

    def git(self, where, *args):
        subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args], env=self.env, check=True, capture_output=True)

    def commit(self, message):
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-q", "-m", message)

    def update(self):
        script = (f'umask 022\nset -uo pipefail\nSTATE_DIR="{self.state}"\n'
                  + function("age_of") + function("update_source") + "update_source\n")
        result = subprocess.run(["/bin/bash", "-c", script], env=self.env, text=True,
                                capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def records(self):
        return sorted(self.state.glob("overwritten-*.diff"))

    def test_deployed_layout_keeps_the_account_readable(self):
        self.update()
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o700)
        self.assertTrue((self.config / "machine.json").is_file())
        check = subprocess.run(
            ["/usr/bin/python3", "-I", "-c", "import runpy, sys; "
             "print(runpy.run_path(sys.argv[1])['load_token']())", str(self.home / ".local/bin/dot-secrets")],
            env=self.env, text=True, capture_output=True, timeout=20)
        self.assertEqual(check.stdout.strip(), "ops_fixture", check.stderr)

    def test_replaced_local_changes_survive_later_updates(self):
        self.update()
        for record in self.records():
            record.unlink()
        self.update()
        self.assertEqual(self.records(), [], "a clean machine must record nothing")
        aliases = self.home / ".aliases"
        original = aliases.read_text()
        aliases.write_text(original + "alias mine=true\n")
        self.update()
        self.assertEqual(aliases.read_text(), original)
        time.sleep(1.1)  # Records are named by the second.
        source = self.origin / "dot_aliases.tmpl"
        source.write_text(source.read_text() + "alias upstream=true\n")
        self.commit("second")
        self.update()
        self.assertIn("alias upstream=true", aliases.read_text())
        self.assertEqual(len(self.records()), 1)
        self.assertIn("alias mine=true", self.records()[0].read_text())

    def test_retries_of_a_failing_apply_keep_older_records(self):
        self.update()
        for record in self.records():
            record.unlink()
        mine = self.state / "overwritten-20200101-000000.diff"
        mine.write_text("alias mine=true\n")
        aliases = self.home / ".aliases"
        for _ in range(3):  # The same difference, seen again after each failure.
            aliases.write_text("same local change\n")
            self.update()
            time.sleep(1.1)
        self.assertEqual(len(self.records()), 2)
        self.assertEqual(self.records()[0], mine)


if __name__ == "__main__":
    unittest.main()

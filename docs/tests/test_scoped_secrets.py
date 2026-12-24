"""Run with python3 -B -m unittest discover -s docs/tests -p test_scoped_secrets.py."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch


REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "dot_local/bin/executable_dot-secrets"


class Launched(Exception):
    """Stand in for a successful execve, which never returns."""


class ScopedSecretsTests(unittest.TestCase):
    def stub(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.token = self.home / ".config/dotfiles/private/op-token"
        self.token.parent.mkdir(mode=0o700, parents=True)
        self.stub(patch.dict(os.environ, {
            "HOME": str(self.home), "PATH": "/project/bin",
            "OP_SERVICE_ACCOUNT_TOKEN": "inherited", "OP_CONNECT_HOST": "untrusted",
            "NTFY_TOPIC": "stale", "HF_TOKEN": "stale", "WANDB_API_KEY": "stale",
            "RUNPOD_S3_SECRET_KEY": "stale", "EXTRA": "op://Other/item/field",
        }, clear=True))
        self.run = self.stub(patch("subprocess.run"))
        self.run.return_value.stdout = b"fixture-topic"
        self.execute = self.stub(patch("os.execve", side_effect=Launched))
        self.https = self.stub(patch("http.client.HTTPSConnection"))
        self.which = self.stub(patch("shutil.which", side_effect=lambda name, **kw:
                                     "/usr/bin/op" if name == "op" else f"{self.home}/.local/bin/{name}"))
        self.stub(patch("getpass.getpass", return_value="ops_new_fixture"))
        self.stub(patch("sys.stdin", isatty=lambda: True))
        helper = runpy.run_path(str(HELPER))
        self.assertEqual(helper["TOKEN"], self.token)
        self.main = helper["main"]

    def install_fixture(self):
        self.token.write_text("ops_fake_fixture\n")
        self.token.chmod(0o600)

    def test_no_account_never_reports_an_alert_as_sent(self):
        (self.token.parent.parent / "secrets.sh").write_text("exit 19\n")
        self.main(["--check"])
        for args in (["--notify", "title", "message"], ["--subscribe"], ["hf", "--", "python"]):
            with self.assertRaises(SystemExit) as stopped:
                self.main(args)
            self.assertTrue(stopped.exception.code)
        self.run.assert_not_called()
        self.execute.assert_not_called()
        self.https.assert_not_called()

    def test_existing_account_works_until_replaced(self):
        legacy = self.token.parent.parent / ".env"
        legacy.parent.chmod(0o700)
        legacy.write_text("touch /nope\nexport OP_SERVICE_ACCOUNT_TOKEN='ops_legacy'\n")
        legacy.chmod(0o644)
        with self.assertRaises(SystemExit):
            self.main(["--check"])
        self.run.assert_not_called()
        legacy.chmod(0o600)
        self.main(["--check"])
        self.assertEqual(self.run.call_args.kwargs["env"]["OP_SERVICE_ACCOUNT_TOKEN"], "ops_legacy")
        self.install_fixture()
        self.main(["--check"])
        self.assertEqual(self.run.call_args.kwargs["env"]["OP_SERVICE_ACCOUNT_TOKEN"], "ops_fake_fixture")

    def test_private_single_line_required(self):
        self.install_fixture()
        self.token.chmod(0o644)
        with self.assertRaises(SystemExit):
            self.main(["--check"])
        self.install_fixture()
        self.token.write_text("ops_first\nops_second\n")
        with self.assertRaises(SystemExit):
            self.main(["--check"])
        self.token.unlink()
        self.token.symlink_to(self.home / "missing")
        with self.assertRaises(SystemExit):
            self.main(["--check"])
        self.run.assert_not_called()

    def test_rotation_is_atomic_and_health_check_reads_only_the_topic(self):
        self.install_fixture()
        self.run.side_effect = subprocess.CalledProcessError(1, "op")
        with self.assertRaises(subprocess.CalledProcessError):
            self.main(["--provision"])
        self.assertEqual(self.token.read_text(), "ops_fake_fixture\n")
        self.run.side_effect = None
        self.main(["--provision"])
        self.assertEqual(self.token.read_text(), "ops_new_fixture\n")
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.token.parent.iterdir()), [self.token])
        self.main(["--check"])
        self.assertEqual([call.args[0][1:3] for call in self.run.call_args_list], [
            ["vault", "get"], ["vault", "get"], ["read", "op://Dotfiles/ntfy-topic/credential"]])
        for call in self.run.call_args_list:
            self.assertEqual(call.kwargs["env"]["OP_SERVICE_ACCOUNT_TOKEN"], "ops_new_fixture")
            self.assertNotIn("OP_CONNECT_HOST", call.kwargs["env"])
            self.assertNotIn("HF_TOKEN", call.kwargs["env"])
            self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
        # An emptied topic means alerts cannot be sent, so the check must fail.
        self.run.return_value.stdout = b""
        with self.assertRaises(SystemExit):
            self.main(["--check"])

    def test_only_selected_refs_and_child_drops_token(self):
        self.install_fixture()
        for args, expected in [
            (["--tool", "hf", "a b"], {"HF_TOKEN"}),
            (["--tool", "wandb", "a b"], {"WANDB_API_KEY"}),
            (["training", "--", "python", "a b"], {"HF_TOKEN", "WANDB_API_KEY"}),
            (["runpod-s3", "--", "python", "a b"],
             {"RUNPOD_S3_ACCESS_KEY", "RUNPOD_S3_SECRET_KEY"}),
        ]:
            with self.subTest(args=args), self.assertRaises(Launched):
                self.main(args)
            op, argv, env = self.execute.call_args.args
            self.assertEqual(op, "/usr/bin/op")
            self.assertEqual(argv[:5], [op, "run", "--no-masking", "--", "/usr/bin/env"])
            self.assertEqual(argv[-1], "a b")
            self.assertNotIn("ops_fake_fixture", repr(argv))
            self.assertEqual(env["OP_SERVICE_ACCOUNT_TOKEN"], "ops_fake_fixture")
            self.assertEqual(self.which.call_args.kwargs["path"].find("/project/bin"), -1)
            # Model /usr/bin/env -u NAME ... before the requested executable.
            child = env.copy()
            for i in range(5, len(argv) - 2, 2):
                self.assertEqual(argv[i], "-u")
                del child[argv[i + 1]]
            self.assertEqual(set(child), expected | {"HOME", "PATH"})
            for key in expected:
                self.assertRegex(child[key], r"^op://Dotfiles/[^/]+/credential$")

    def test_rejects_unknown_scopes_and_shadowed_tools(self):
        self.install_fixture()
        self.which.side_effect = None
        self.which.return_value = "/project/bin/hf"
        for args in (["all", "--", "env"], ["--tool", "python"], ["--tool", "hf"]):
            with self.assertRaises(SystemExit):
                self.main(args)
        self.execute.assert_not_called()
        self.run.assert_not_called()

    def test_topic_stays_inside_https_request(self):
        self.install_fixture()
        self.run.return_value.stdout = b"fixture-topic"
        conn = self.https.return_value
        response = MagicMock(status=200)
        response.__iter__.return_value = [b'{"event":"message","message":"done","topic":"fixture-topic"}']
        conn.getresponse.return_value = response
        self.main(["--notify", "dotup failed", "message"])
        self.assertEqual(conn.request.call_args.args[:3], ("POST", "/fixture-topic", b"message"))
        self.assertEqual(conn.request.call_args.args[3]["Priority"], "high")
        self.main(["--subscribe"])
        conn.request.assert_called_with("GET", "/fixture-topic/json")
        for call in self.run.call_args_list[:2]:
            self.assertEqual(call.args[0], ["/usr/bin/op", "read",
                                           "op://Dotfiles/ntfy-topic/credential", "--no-newline"])
        delivery = self.run.call_args
        self.assertEqual(delivery.args[0][0], "terminal-notifier")
        self.assertNotIn("fixture-topic", repr(delivery))
        self.assertNotIn("OP_SERVICE_ACCOUNT_TOKEN", delivery.kwargs["env"])

    def test_shell_and_bootstrap_do_not_load_or_cache_credentials(self):
        self.assertNotIn("op_token", (REPO / ".chezmoi.toml.tmpl").read_text())
        self.assertFalse((REPO / ".chezmoiscripts/run_once_after_02-cache-secrets.sh.tmpl").exists())
        for path in [REPO / "dot_zshrc.tmpl", REPO / "rotate-op-token.sh",
                     REPO / "dot_local/bin/executable_secrets-refresh",
                     *(REPO / "private_dot_claude/hooks").glob("executable_*.sh")]:
            self.assertNotRegex(path.read_text(), r"(source|\.) \S*dotfiles/\.env")
            self.assertNotIn("secrets.sh", path.read_text())


if __name__ == "__main__":
    unittest.main()

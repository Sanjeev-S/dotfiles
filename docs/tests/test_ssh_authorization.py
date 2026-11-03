"""Render SSH trust policy with chezmoi; no live authorized_keys are changed."""

import json
from pathlib import Path
import subprocess
import unittest


REPO = Path(__file__).resolve().parents[2]
BRIDGE_KEY = "AAAAC3NzaC1lZDI1NTE5AAAAICXIuQIK5WhiXmjnp/YgySVjPI1YYk6KnTxg60qYKwQS"
LAPTOP_KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIM7UFblY3Ruks3HMyZnLjNfXHXW3jP7x7OpfwBmh3RrG"


class SSHAuthorizationTests(unittest.TestCase):
    def render(self, machine_type, hostname, username):
        source = REPO / "private_dot_ssh/private_authorized_keys.tmpl"
        if not source.exists():
            source = source.with_suffix("")
        result = subprocess.run(
            ["chezmoi", "execute-template", "--override-data", json.dumps({
                "machine_type": machine_type,
                "chezmoi": {"hostname": hostname, "username": username},
            })], input=source.read_text(), text=True, capture_output=True,
            timeout=10, check=True,
        )
        self.assertIn(LAPTOP_KEY, result.stdout)
        return result.stdout

    def test_hetzner_root_keeps_bridge_key_after_dotfiles_apply(self):
        self.assertIn(BRIDGE_KEY, self.render("linux-dev", "ubuntu-16gb-hel1-1", "root"))

    def test_bridge_does_not_gain_access_to_other_accounts_or_hosts(self):
        for identity in [
            ("linux-dev", "another-host", "root"),
            ("linux-dev", "ubuntu-16gb-hel1-1", "another-user"),
            ("mac-dev", "ubuntu-16gb-hel1-1", "root"),
            ("mac-personal", "laptop", "sanjeevsuresh"),
            ("dgx-spark", "dgx-spark", "sanjeevsuresh"),
        ]:
            with self.subTest(identity=identity):
                self.assertNotIn(BRIDGE_KEY, self.render(*identity))

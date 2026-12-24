"""Render SSH trust policy with chezmoi; no live authorized_keys are changed."""

import json
from pathlib import Path
import subprocess
import unittest


REPO = Path(__file__).resolve().parents[2]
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

    def test_only_the_laptop_key_is_authorized(self):
        for identity in [
            ("linux-dev", "cloud-box", "root"),
            ("mac-dev", "macmini", "sanjeevsuresh"),
            ("mac-personal", "laptop", "sanjeevsuresh"),
            ("dgx-spark", "dgx-spark", "sanjeevsuresh"),
        ]:
            with self.subTest(identity=identity):
                self.assertEqual(self.render(*identity).count("ssh-ed25519 "), 1)

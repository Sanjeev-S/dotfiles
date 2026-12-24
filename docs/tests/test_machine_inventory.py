"""Render the inventory in a temporary chezmoi source. Never apply it."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
DATA = ".chezmoidata/machines.yaml"
INFINITARY = ".chezmoitemplates/install-infinitary.sh"
MISE = "dot_config/mise/config.toml.tmpl"
HOOK = ".chezmoiscripts/run_onchange_after_01-install-mise-tools.sh.tmpl"
PACKAGES = ".chezmoiscripts/run_onchange_before_02-install-packages.sh.tmpl"
MANIFEST = "dot_config/dotfiles/machine.json.tmpl"


def render(machine_type, os_name, source, *, arch="arm64", inventory=None):
    """Render template text without access to the user's chezmoi config or data."""
    with tempfile.TemporaryDirectory(prefix="inventory-test-") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        config = root / "chezmoi.toml"
        config.touch()
        fixture = root / "source"
        for name in (DATA, ".chezmoidata/skills.yaml", ".chezmoidata/maintenance.yaml",
                     INFINITARY, MISE):
            path = fixture / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(inventory if name == DATA and inventory is not None
                            else (REPO / name).read_text())
        data = {"machine_type": machine_type, "chezmoi": {"os": os_name, "arch": arch}}
        result = subprocess.run(
            [shutil.which("chezmoi") or "chezmoi", "--source", str(fixture), "--destination", str(home),
             "--config", str(config), "execute-template", "--override-data", json.dumps(data)],
            env={"HOME": str(home), "PATH": str(home)}, cwd=fixture,
            input=source, text=True, capture_output=True, check=True, timeout=10,
        )
        return result.stdout


class MachineInventoryTests(unittest.TestCase):
    def test_machine_defaults(self):
        for machine, system, arch, mode in [
            ("mac-personal", "darwin", "arm64", "worker"),
            ("mac-dev", "darwin", "arm64", "host"),
            ("dgx-spark", "linux", "arm64", "worker"),
            ("linux-dev", "linux", "amd64", "none"),
        ]:
            with self.subTest(machine=machine):
                maintenance = (REPO / "dot_config/dotfiles/maintenance.json.tmpl").read_text()
                policy = json.loads(render(machine, system, maintenance, arch=arch))
                self.assertEqual(policy["watch"], [])
                self.assertEqual(policy["agent"], "codex")
                self.assertEqual(policy["adapter"], "dot-triage")
                self.assertTrue(policy["shared_repairs"])
                self.assertEqual(policy["publish"], "narrow")
                self.assertEqual(set(policy["repair_on"]), {"mac-personal", "mac-dev", "dgx-spark"})
                self.assertEqual(machine in policy["repair_on"], machine != "linux-dev")
                skills = (REPO / "dot_config/dotfiles/skills.json.tmpl").read_text()
                catalog = json.loads(render(machine, system, skills, arch=arch))
                self.assertEqual(set(catalog["exclude"]), {"claude", "codex", "cursor"})
                self.assertNotIn("academic-paper-reviewer", catalog["academic"])
                manifest = json.loads(render(machine, system, (REPO / MANIFEST).read_text(), arch=arch))
                install = render(machine, system, (REPO / PACKAGES).read_text(), arch=arch)
                mise = render(machine, system, (REPO / MISE).read_text(), arch=arch)
                self.assertEqual(manifest["machine_type"], machine)
                self.assertIs(manifest["maintenance_host"], machine == "mac-dev")
                self.assertEqual(manifest["infinitary"], mode)
                self.assertEqual("Infinitary start-at-boot" in install, mode == "host")
                self.assertEqual("infinitary.deb" in install, machine == "dgx-spark")
                self.assertEqual("Infinitary.app" in install, system == "darwin")
                self.assertEqual("herdr-core" in install, machine == "mac-personal")
                self.assertNotIn("uninstall", install)
                self.assertNotIn("apt-get remove", install)
                commands = manifest["managed_commands"]
                for name in ["gh", "codex", "python3", "bun", "rg", "delta", "op", "gh-axi"]:
                    self.assertIn(name, commands)
                self.assertEqual(commands, sorted(set(commands)))
                self.assertEqual("infinitary" in commands, machine == "dgx-spark")
                self.assertEqual("tailscale" in commands, machine != "linux-dev")
                if system == "darwin":
                    self.assertIn("Karabiner-Elements", manifest["managed_apps"])
                    self.assertIn("Infinitary", manifest["managed_apps"])
                    self.assertEqual("Tailscale" in manifest["managed_apps"], machine == "mac-personal")
                    self.assertEqual("tailscale-app" in install, machine == "mac-personal")
                    self.assertEqual("tailscale" in manifest["managed_formulae"], machine == "mac-dev")
                    self.assertEqual(manifest["managed_apt"], [])
                    for cask in manifest["managed_casks"]:
                        self.assertIn(cask, install)
                else:
                    self.assertEqual(manifest["managed_apps"], [])
                    self.assertEqual(manifest["managed_casks"], [])
                    self.assertEqual(manifest["managed_formulae"], [])
                    self.assertIn("python3", manifest["managed_apt"])
                    self.assertIn("python3", install)
                    self.assertEqual("build-essential" in install, arch == "arm64")
                    self.assertEqual("tailscale.com/install" in install, machine == "dgx-spark")
                tools = manifest["mise_tools"]
                self.assertEqual(tools["node"], "24.24")
                self.assertEqual(tools["python"], "3.12")
                self.assertEqual(tools["npm:@openai/codex"], "latest")
                for name, version in tools.items():
                    self.assertIn(f'"{name}" = "{version}"', mise.splitlines())
                self.assertLess(mise.index('"npm:@openai/codex"'), mise.index('"node"'))

    def test_additions_and_version_overrides_are_local_to_one_machine_type(self):
        inventory = (REPO / DATA).read_text().replace(
            "  mac-personal:\n",
            '  mac-personal:\n    formulae: [sample]\n    mise_tools: {python: "3.13"}\n',
        )
        for machine in ("mac-personal", "mac-dev"):
            with self.subTest(machine=machine):
                laptop = machine == "mac-personal"
                wanted = "3.13" if laptop else "3.12"
                install = render(machine, "darwin", (REPO / PACKAGES).read_text(), inventory=inventory)
                self.assertEqual("sample" in install.split(), laptop)
                data = render(machine, "darwin", (REPO / MANIFEST).read_text(), inventory=inventory)
                self.assertEqual("sample" in json.loads(data)["managed_commands"], laptop)
                mise = render(machine, "darwin", (REPO / MISE).read_text(), inventory=inventory)
                self.assertIn(f'"python" = "{wanted}"', mise)
                hook = (REPO / HOOK).read_text()
                before = render(machine, "darwin", hook)
                after = render(machine, "darwin", hook, inventory=inventory)
                self.assertEqual(before != after, laptop)

    def test_bad_machine_or_os_is_rejected(self):
        for machine, system in [("unknown", "linux"), ("mac-dev", "linux"),
                                ("linux-dev", "darwin")]:
            for name in (MANIFEST, PACKAGES, MISE):
                with self.subTest(machine=machine, source=name):
                    with self.assertRaises(subprocess.CalledProcessError) as error:
                        render(machine, system, (REPO / name).read_text())
                    self.assertIn("wrong OS", error.exception.stderr)

    def test_arm64_worker_package_is_never_used_on_amd64(self):
        with self.assertRaises(subprocess.CalledProcessError) as error:
            render("dgx-spark", "linux", (REPO / PACKAGES).read_text(), arch="amd64")
        self.assertIn("ARM64 worker", error.exception.stderr)

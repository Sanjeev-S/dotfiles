"""Calm integration checks: python3 -B -m unittest discover -s docs/tests -p test_calm.py -v.

Requires existing claude, chezmoi and jq binaries. Stages the chezmoi-encoded
plugin in a temporary directory; never applies dotfiles or installs anything.
"""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "private_dot_claude"


class CalmTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="calm-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_command(self, *args, input=None):
        result = subprocess.run(args, input=input, text=True, capture_output=True,
                                cwd=self.root, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_installed_plugin_harness_and_validator(self):
        plugin = self.root / "calm"
        shutil.copytree(SOURCE / "mods/calm", plugin)
        (plugin / "dot_claude-plugin").rename(plugin / ".claude-plugin")
        self.run_command("claude", "plugin", "validate", str(plugin))
        output = self.run_command("claude", "plugin", "test", str(plugin))
        self.assertIn("0 fail", output)

    def test_statusline_bytes_and_preserved_content(self):
        # Redirect only the fixture path; leave the process HOME unchanged.
        script = self.root / "statusline.sh"
        script.write_text((SOURCE / "executable_statusline.sh").read_text()
                          .replace('$HOME/.claude/calm-statusline',
                                   str(self.root / "calm-statusline")))
        self.run_command("bash", "-n", str(script))
        indicator = self.root / "calm-statusline"
        payload = json.dumps({"model": {"display_name": "Test model"},
                              "context_window": {"used_percentage": 42,
                                                 "total_input_tokens": 1200,
                                                 "total_output_tokens": 200},
                              "cwd": str(REPO)})
        baseline = self.run_command("bash", str(script), input=payload)
        self.assertIn("Test model | ctx: 42% | 1.2k in / 200 out\n", baseline)
        indicator.write_text("on")
        enabled = self.run_command("bash", str(script), input=payload)
        suffix = " \x1b[90m·\x1b[0m \x1b[38;5;79mcalm\x1b[0m"
        self.assertEqual(enabled, baseline.replace("Test model", "Test model" + suffix))
        for content in ["off", "", "on-extra"]:
            indicator.write_text(content)
            self.assertEqual(self.run_command("bash", str(script), input=payload), baseline)
        indicator.unlink()
        target = self.root / "target"
        target.write_text("on")
        indicator.symlink_to(target)
        self.assertEqual(self.run_command("bash", str(script), input=payload), baseline)

    def test_exact_statusline_expression(self):
        expression = r'''calm=""
calm_file="$HOME/.claude/calm-statusline"
if [ -f "$calm_file" ] && [ ! -L "$calm_file" ] && [ "$(head -c 8 "$calm_file")" = "on" ]; then
    calm=$(printf ' \033[90m·\033[0m \033[38;5;79mcalm\033[0m')
fi'''
        self.assertIn(expression, (SOURCE / "executable_statusline.sh").read_text())

    def test_settings_preserve_existing_environment_and_plugins_idempotently(self):
        home = self.root / "fixture-home"
        (home / ".claude").mkdir(parents=True)
        settings = home / ".claude/settings.json"
        original_env = {"OTHER": "preserve me", "CLAUDE_CODE_PLUGIN_DIRS": "/other/plugin:/another/plugin"}
        settings.write_text(json.dumps({"env": original_env}))
        template = (SOURCE / "settings.json.tmpl").read_text()
        # Fixture overrides only template data, never the runtime environment.
        preamble = '{{- $_ := set .chezmoi "homeDir" ' + json.dumps(str(home)) + ' -}}'
        for machine in ["mac-personal", "mac-dev", "linux-dev", "dgx-spark"]:
            with self.subTest(machine=machine):
                data = '{{- $_ := set . "machine_type" "' + machine + '" -}}'
                rendered = json.loads(self.run_command("chezmoi", "execute-template", input=preamble + data + template))
                expected_env = {**original_env, "CLAUDE_CODE_PLUGIN_DIRS":
                                original_env["CLAUDE_CODE_PLUGIN_DIRS"] + f":{home}/.claude/mods/calm"}
                self.assertEqual(rendered["env"], expected_env)
                self.assertEqual(rendered["statusLine"], {"type": "command", "command": "~/.claude/statusline.sh"})
                # Applying this rendered content twice cannot duplicate Calm.
                settings.write_text(json.dumps(rendered))
                again = json.loads(self.run_command("chezmoi", "execute-template", input=preamble + data + template))
                self.assertEqual(again, rendered)
        settings.unlink()
        clean = json.loads(self.run_command("chezmoi", "execute-template", input=preamble + template))
        self.assertEqual(clean["env"], {"CLAUDE_CODE_PLUGIN_DIRS": f"{home}/.claude/mods/calm"})
        settings.write_text('{"model": "existing"}')
        without_env = json.loads(self.run_command("chezmoi", "execute-template", input=preamble + template))
        self.assertEqual(without_env, clean)


if __name__ == "__main__":
    unittest.main()

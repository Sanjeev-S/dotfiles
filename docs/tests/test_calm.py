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
        # Redirect only the fixture path; leave the process HOME unchanged.
        self.status_script = self.root / "statusline.sh"
        self.status_script.write_text((SOURCE / "executable_statusline.sh").read_text()
                                      .replace('$HOME/.claude/calm-statusline',
                                               str(self.root / "calm-statusline")))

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
        script = self.status_script
        self.run_command("bash", "-n", str(script))
        indicator = self.root / "calm-statusline"
        payload = json.dumps({"model": {"display_name": "Test model"},
                              "context_window": {"used_percentage": 42,
                                                 "total_input_tokens": 8200,
                                                 "total_output_tokens": 200,
                                                 "current_usage": {"input_tokens": 1200,
                                                                   "output_tokens": 200,
                                                                   "cache_creation_input_tokens": 5000,
                                                                   "cache_read_input_tokens": 2000}},
                              "cwd": str(REPO)})
        baseline = self.run_command("bash", str(script), input=payload)
        user = self.run_command("id", "-un").strip()
        host = self.run_command("hostname", "-s").strip()
        branch = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()
        if branch == "HEAD":
            branch = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], text=True).strip()
        directory = str(REPO).replace(str(Path.home()) + "/", "~/", 1)
        separator = " \x1b[90m│\x1b[0m "
        first = (f"\x1b[32m{user}@{host}\x1b[0m:\x1b[34m{directory}\x1b[0m"
                 f" [{REPO.name}@{branch}]" + separator + "\x1b[36mTest model\x1b[0m\n")
        second = ("In: 1.2k" + separator + "Out: 200" + separator + "Cache: 7.0k"
                  + separator + "ctx: \x1b[33m42%\x1b[0m\n")
        self.assertEqual(baseline, first + second)
        indicator.write_text("on")
        enabled = self.run_command("bash", str(script), input=payload)
        suffix = " \x1b[90m·\x1b[0m \x1b[38;5;79mcalm\x1b[0m"
        self.assertEqual(enabled, baseline.replace("Test model\x1b[0m", "Test model\x1b[0m" + suffix))
        for content in ["off", "", "on-extra"]:
            indicator.write_text(content)
            self.assertEqual(self.run_command("bash", str(script), input=payload), baseline)
        indicator.unlink()
        target = self.root / "target"
        target.write_text("on")
        indicator.symlink_to(target)
        self.assertEqual(self.run_command("bash", str(script), input=payload), baseline)

    def test_usage_color_thresholds_use_unrounded_percentage(self):
        for percentage, color in [(0, "32"), (39.9, "32"), (40, "33"), (49.9, "33"),
                                  (50, "38;5;208"), (69.9, "38;5;208"), (70, "31"), (100, "31")]:
            with self.subTest(percentage=percentage):
                payload = {"context_window": {"used_percentage": percentage,
                                               "current_usage": {"input_tokens": 0, "output_tokens": 0}}}
                output = self.run_command("bash", str(self.status_script), input=json.dumps(payload))
                self.assertEqual(len(output.splitlines()), 2)
                self.assertIn(f"ctx: \x1b[{color}m{percentage:.0f}%\x1b[0m", output)
                self.assertIn("In: 0", output)
                self.assertIn("Out: 0", output)
                self.assertIn("Cache: 0", output)

    def test_unavailable_usage_is_omitted_and_non_repo_directory_still_shown(self):
        for context in [None, {}, {"current_usage": None}, {"current_usage": {}},
                        {"current_usage": None, "used_percentage": 0,
                         "total_input_tokens": 0, "total_output_tokens": 0}]:
            with self.subTest(context=context):
                payload = {"context_window": context, "cwd": str(self.root)}
                output = self.run_command("bash", str(self.status_script), input=json.dumps(payload))
                self.assertEqual(len(output.splitlines()), 1)
                self.assertIn(f":\x1b[34m{self.root}\x1b[0m \x1b[90m│", output)
                self.assertNotIn("ctx:", output)
                self.assertNotIn("In:", output)

    def test_usage_with_unknown_percentage_does_not_invent_a_percentage(self):
        payload = {"context_window": {"current_usage": {"input_tokens": 1000000, "output_tokens": 1000,
                                                       "cache_read_input_tokens": 1000000,
                                                       "cache_creation_input_tokens": None}}}
        output = self.run_command("bash", str(self.status_script), input=json.dumps(payload))
        self.assertIn("In: 1.0M", output)
        self.assertIn("Out: 1.0k", output)
        self.assertIn("Cache: 1.0M", output)
        self.assertNotIn("ctx:", output)

    def test_theme_has_only_requested_background_overrides(self):
        self.assertEqual(json.loads((SOURCE / "themes/sanjeev.json").read_text()), {
            "name": "Sanjeev", "base": "dark", "overrides": {
                "userMessageBackground": "#3b1d3b",
                "userMessageBackgroundHover": "#4f2a4f",
            },
        })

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
                self.assertEqual(rendered["statusLine"], {"type": "command", "command": "~/.claude/statusline.sh",
                                                         "refreshInterval": 10})
                self.assertEqual(rendered["theme"], "custom:sanjeev")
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

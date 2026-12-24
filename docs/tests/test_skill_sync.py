"""Exercise sync-skills in a disposable home with only fake commands on PATH."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SYNC = Path(__file__).resolve().parents[2] / "dot_local/bin/executable_sync-skills"


class SkillSyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="skills-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.calls = self.home / "calls"
        self.share = self.home / ".local/share"
        self.matt = self.share / "mattpocock-skills"
        self.herdr = self.share / "herdr-skill"
        self.academic = self.share / "academic-research-skills"
        self.claude = self.home / ".claude/skills"
        self.codex = self.home / ".codex/skills"
        self.cursor = self.home / ".cursor/skills"
        self.policy = {
            "exclude": {"claude": [], "codex": [], "cursor": []},
            "academic": ["academic-paper", "academic-pipeline", "deep-research"],
        }
        self.config = self.home / ".config/dotfiles/skills.json"
        self.config.parent.mkdir(parents=True)
        for repo, slug in [(self.matt, "mattpocock/skills"),
                           (self.academic, "Imbad0202/academic-research-skills")]:
            (repo / ".git").mkdir(parents=True)
            (repo / ".git/config").write_text(f'[remote "origin"]\nurl = https://github.com/{slug}.git\n')
        self.retro = self.matt / "skills/engineering/retro"
        self.add_skill(self.retro)
        self.add_skill(self.matt / "skills/productivity/handoff")
        self.add_skill(self.matt / "skills/other/unmanaged")
        self.add_skill(self.herdr)
        for name in [*self.policy["academic"], "academic-paper-reviewer"]:
            self.add_skill(self.academic / "skills" / name)

        self.fake("herdr", """
[ "$1" = --skill ] || exit 1
[ -e "$HOME/empty" ] || echo generated
""")
        self.fake("git", """
case "$1" in
  clone) /bin/mv "$HOME/${6##*/}" "$6" ;;
  -C)
    case "$3" in
      remote)
        case "$2" in
          */mattpocock-skills) echo https://github.com/mattpocock/skills.git ;;
          */academic-research-skills) echo https://github.com/Imbad0202/academic-research-skills.git ;;
          *) exit 2 ;;
        esac ;;
      status) [ ! -e "$2/dirty" ] || echo dirty ;;
      pull) [ "$4" = --ff-only ] && [ ! -e "$2/fail" ] ;;
      *) exit 3 ;;
    esac ;;
  *) exit 4 ;;
esac
""")

    def fake(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\necho "$0 $*" >> "$HOME/calls"\n' + body)
        path.chmod(0o755)

    def add_skill(self, path):
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text("fixture\n")

    def sync(self, *args, expected=0):
        self.config.write_text(json.dumps(self.policy))
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SYNC), *args], cwd=self.home,
            env={"HOME": str(self.home), "PATH": str(self.bin)}, timeout=5,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)

    def test_bootstrap_shares_one_copy_and_refresh_preserves_unchanged_links(self):
        for repo in (self.matt, self.academic):
            repo.rename(self.home / repo.name)
        self.sync()
        for root in (self.claude, self.codex, self.cursor):
            self.assertEqual({p.name for p in root.iterdir()},
                             {"retro", "handoff", "herdr", *self.policy["academic"]})
            self.assertTrue((root / "retro").samefile(self.retro))
            self.assertTrue((root / "herdr").samefile(self.herdr))
            for name in self.policy["academic"]:
                self.assertTrue((root / name).samefile(self.academic / "skills" / name))
        skill = self.herdr / "SKILL.md"
        self.assertEqual("generated\n", skill.read_text())
        before = (skill.stat().st_ino, (self.codex / "retro").lstat().st_ino)
        self.sync()
        self.assertEqual(before, (skill.stat().st_ino, (self.codex / "retro").lstat().st_ino))
        self.assertEqual(2, self.calls.read_text().count("pull --ff-only"))

    def test_offline_exceptions_only_unlink_matching_managed_targets(self):
        self.sync("--relink-only")
        self.policy["exclude"]["cursor"] = ["retro", "herdr"]
        dest = self.cursor / "herdr"
        dest.unlink()
        dest.symlink_to("../personal")
        self.sync("--relink-only")
        self.assertFalse((self.cursor / "retro").is_symlink())
        self.assertTrue((self.claude / "retro").is_symlink())
        self.assertEqual("../personal", os.readlink(dest))
        self.assertFalse(self.calls.exists())

    def test_gstack_wrapper_shadowing_matt_and_mixed_directory(self):
        for name in ("retro", "review"):
            wrapper = self.claude / name
            wrapper.mkdir(parents=True)
            for entry in ("SKILL.md", "sections"):
                (wrapper / entry).symlink_to(f"../gstack/{name}/{entry}")
        review = self.claude / "review"
        (self.claude / "qa").symlink_to("gstack/qa")
        (self.claude / "personal").symlink_to("gstack/qa")
        (review / ".personal").write_text("keep")
        (review / "other").symlink_to("../gstack/different/other")
        self.add_skill(self.claude / "guard")
        (self.claude / "guard/SKILL.md").write_text("mentions gstack")
        self.sync("--relink-only")
        self.assertTrue((self.claude / "retro").samefile(self.retro))
        self.assertFalse((self.claude / "qa").is_symlink())
        self.assertTrue((self.claude / "personal").is_symlink())
        self.assertEqual("keep", (review / ".personal").read_text())
        self.assertTrue((review / "other").is_symlink())
        self.assertFalse((review / "sections").is_symlink())
        self.assertEqual("mentions gstack", (self.claude / "guard/SKILL.md").read_text())

    def test_only_dangling_same_name_matt_links_are_pruned(self):
        self.codex.mkdir(parents=True)
        (self.codex / "gone").symlink_to(str(self.retro.parent / "gone") + "/")
        (self.codex / "renamed").symlink_to(self.retro.parent / "gone")
        (self.codex / "retro").symlink_to("../personal")
        self.add_skill(self.codex / "handoff")
        self.sync("--relink-only")
        self.assertFalse((self.codex / "gone").is_symlink())
        self.assertTrue((self.codex / "renamed").is_symlink())
        self.assertEqual("../personal", os.readlink(self.codex / "retro"))
        self.assertFalse((self.codex / "handoff").is_symlink())
        self.assertTrue((self.codex / "handoff/SKILL.md").is_file())

    def test_universal_and_retired_independent_installs_survive(self):
        shared = self.home / ".agents/skills"
        self.add_skill(shared / "academic-paper")
        self.add_skill(shared / "academic-paper-review")
        self.sync()
        self.assertTrue((self.claude / "academic-paper").samefile(shared / "academic-paper"))
        for root in (self.codex, self.cursor):
            self.assertFalse((root / "academic-paper").is_symlink())
        self.assertTrue((shared / "academic-paper-review/SKILL.md").is_file())
        self.assertFalse((self.claude / "academic-paper-review").is_symlink())

    def test_failed_refresh_preserves_last_good_sources_and_links(self):
        (self.matt / "dirty").touch()
        (self.academic / "fail").touch()
        (self.home / "empty").touch()
        self.claude.mkdir(parents=True)
        (self.claude / "gone").symlink_to(self.retro.parent / "gone")
        self.sync(expected=1)
        self.assertNotIn("mattpocock-skills pull", self.calls.read_text())
        self.assertTrue((self.claude / "gone").is_symlink())
        self.assertEqual("fixture\n", (self.herdr / "SKILL.md").read_text())

    def test_missing_cache_and_symlinked_root_preserve_foreign_entries(self):
        (self.matt / ".git").rename(self.matt / "missing")
        foreign = self.home / "elsewhere"
        foreign.mkdir()
        self.cursor.parent.mkdir()
        self.cursor.symlink_to(foreign)
        self.sync("--relink-only", expected=1)
        self.assertFalse(list(foreign.iterdir()))
        self.assertTrue((self.codex / "herdr").is_symlink())
        self.assertFalse(self.calls.exists())

    def test_offline_repair_rejects_a_foreign_cache(self):
        (self.matt / ".git/config").write_text('[remote "origin"]\nurl = local-fork\n')
        self.sync("--relink-only", expected=1)
        self.assertFalse((self.codex / "retro").is_symlink())
        self.assertFalse(self.calls.exists())

    def test_invalid_policy_precedes_all_updates(self):
        self.policy["academic"].append("../../outside")
        self.sync(expected=1)
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.claude.exists())

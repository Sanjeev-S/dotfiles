# Portable skills share a source across agents

Claude Code, Codex and Cursor get the same managed skills by default.
Chezmoi renders [skills.yaml](../../.chezmoidata/skills.yaml) to
`~/.config/dotfiles/skills.json`. To skip a skill for one agent, put its
directory name in that agent's `exclude` list. For example, `cursor: [retro]`
also unlinks an existing Cursor link pointing directly at the managed copy.
Plugins, system skills and independently installed content stay agent-owned.

Bootstrap and `dotup` call [sync-skills](../../dot_local/bin/executable_sync-skills).
The Python 3 command links individual skill directories from three sources
under `~/.local/share` so agents never scan an entire checkout.

| Source | Selection |
| --- | --- |
| `mattpocock-skills` | Skills with a `SKILL.md` in `skills/engineering` or `skills/productivity` |
| `herdr-skill` | Last successful nonempty output of `herdr --skill` |
| `academic-research-skills` | Only names in `academic`, each with one matching directory |

Git refreshes clean checkouts with the expected origin using fast-forward
pulls. A failed source sets a nonzero exit status while other sources continue.
`sync-skills --relink-only` repairs links from local caches without running
Git, Herdr or a package manager. It reports missing caches for a later refresh.

An existing academic skill under `~/.agents/skills` takes precedence and
needs independent updates. Claude gets a link. Codex and Cursor use their
shared discovery directory, so the sync command skips duplicate links.
Exclusions cannot hide skills discovered independently. The two retired
review skills are outside the allowlist. Existing copies and lockfiles stay
untouched. No global package update or removal runs.

The old cleanup script used names and text matches to delete entire trees.
That could remove a user's replacement. Its replacement prunes only dangling
same-name Matt links after finding a usable checkout, and broken Claude
links matching the retired `gstack/<skill>` or `gstack/<skill>/<entry>`
layout when the clone is absent. Empty wrappers can yield to a managed skill like
`retro`. Other files and links remain in place and name collisions are logged.

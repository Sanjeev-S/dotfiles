# Calm

Default-on, display-only filtering for Claude Code. `/calm` immediately toggles
the plugin's stored `enabled` preference and shows `Calm on` or `Calm off`.
Only the literal boolean `false` disables it; a missing or unreadable preference
defaults to on. A failed save leaves the current state unchanged.

Routine tool calls/results, successful tool groups, and tool progress are hidden.
Errors, interrupted calls/groups, and AskUserQuestion calls/results stay visible.
Brief assistant working notes hide after a main-conversation step stops for tools
(including `max_tokens` with tool uses). Trimmed text with an internal newline or
at least 240 JavaScript string characters stays visible. Final replies win over
identical working-note text. User messages are never intercepted. Restored
assistant rows use tool calls in their consecutive assistant run to infer notes.

Tool execution, model input, stream chunks, and saved history are unchanged.
Notes can briefly appear while streaming. Turning Calm off restores normal
rendering. No prompts, conversation text, or context are added by `/calm`.

## Installation

This chezmoi source lives at `private_dot_claude/mods/calm/`.
`dot_claude-plugin/` deploys as `.claude-plugin/`; the complete destination is
`~/.claude/mods/calm/`. The settings template appends that machine's absolute path
to `env.CLAUDE_CODE_PLUGIN_DIRS`, retaining existing paths and environment entries.
Other Claude settings retain their existing source definitions.

Review `chezmoi diff`, then apply when ready and restart Claude Code. Do not point
Claude directly at the encoded source directory: its manifest is not deployed yet.
No dependency installation is needed. The parent source directory was renamed
from `dot_claude` to `private_dot_claude`, making the deployed `.claude` directory
private while preserving its existing files.

## Compatibility and checks

Verified with the installed Claude Code **2.1.317** validator and
`claude-code/testing` harness. Requires TypeScript hook modules; `session.start`,
`command.run` with immediate commands, `turn.step` streams and their results,
`ui.render` with invisible Box elements, plugin store, session messages,
environment reads, filesystem writes, UI invalidation and toasts.
These APIs can change: see the [mods reference](https://code.claude.com/docs/en/plugins/mods/reference).
There is no fallback to prompt changes or transcript deletion.
Local validation passes; the exact requested manifest has no author, license or
icon metadata, so the validator also reports catalog-publication findings.

From the dotfiles repo, run:

```sh
python3 -B -m unittest discover -s docs/tests -p test_calm.py -v
```

This stages the plugin under a temporary directory and runs `claude plugin
validate` and `claude plugin test`, plus settings and status-line checks. It
neither applies dotfiles nor installs dependencies. The harness tests terminal
and desktop render descriptions, not the actual clients' painting. ToolProgress
is currently a terminal render site. After deployment, tests also run with
`claude plugin test ~/.claude/mods/calm`.

## Status line

The existing status line adds a gray separator and green `· calm` immediately
after the model name when `~/.claude/calm-statusline` contains `on` and is not a
symlink. Initial load and successful toggles write literal `on`/`off` using the
plugin's HOME environment API. Write failures are harmless. This shared file is
only a last-written UI signal: another session can overwrite it, and it can stay
stale after exit or a write failure. The plugin store is authoritative. No refresh
override is configured.

The working-note heuristic follows [Firstmate Calm](https://github.com/kunchenguid/firstmate)
(MIT); this implementation is independent and copies no upstream source code.

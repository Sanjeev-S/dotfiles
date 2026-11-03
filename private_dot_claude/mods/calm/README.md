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

## Separate theme and status line

The independent `~/.claude/themes/sanjeev.json` theme is selected with
`"theme": "custom:sanjeev"` in settings. It inherits the dark base and overrides
only `userMessageBackground` (`#3b1d3b`) and `userMessageBackgroundHover`
(`#4f2a4f`). Calm never renders user messages, so these backgrounds apply whether
Calm is on or off. No foreground color or other theme token is overridden.

Custom-theme loading, both tokens, `custom:` selection and `refreshInterval`
support were verified in the installed 2.1.317 build, against its bundled loader,
palette and settings schema. See the official [custom-theme reference](https://code.claude.com/docs/en/terminal-config#create-a-custom-theme)
and [status-line reference](https://code.claude.com/docs/en/statusline).

The first status line is `user@host:directory [repo@branch] │ Model · calm`.
Identity is ANSI green (32), directory blue (34), separators gray (90), model
cyan (36), and `calm` color 79. Each colored segment resets; the colon and branch
use the default foreground, with no bold or badge background. Outside Git, the
branch display is omitted. Git still supports branch, exact tag and detached-HEAD
fallbacks. The home directory is shortened to `~`.

The second line shows separate In, Out and Cache counts from
`context_window.current_usage`; Cache sums cache writes and cache reads, while
In excludes both. It is omitted when usage is unavailable. Context percentage
is green below 40%, yellow from 40%, orange (208) from 50%, and red from 70%; the
threshold uses the unrounded percentage. Unknown percentages are omitted.
The status-line refresh interval is 10 seconds.

The `· calm` suffix appears only when `~/.claude/calm-statusline` contains `on`
and is a regular, non-symlink file. Initial load and successful toggles write literal `on`/`off` using the
plugin's HOME environment API. Write failures are harmless. This shared file is
only a last-written UI signal: another session can overwrite it, and it can stay
stale after exit or a write failure. The plugin store is authoritative.

Automated checks cover exact JSON/ANSI values and unchanged user-message
delegation on terminal and desktop with Calm both on and off. They do not paint
the custom theme. After an approved deployment, use an interactive Claude Code
session to check the normal/hover backgrounds, toggle `/calm` twice to confirm
they stay active, and observe the two-line status and idle refresh. A first theme
directory created after session startup may require one restart. Existing
sessions have not been changed by the source-only theme update.

The working-note heuristic follows [Firstmate Calm](https://github.com/kunchenguid/firstmate)
(MIT); this implementation is independent and copies no upstream source code.

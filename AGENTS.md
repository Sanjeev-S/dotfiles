# Dotfiles

Cross-platform (macOS + Linux) dotfiles managed by chezmoi with mise for language runtimes and 1Password for secrets.

Canonical vocabulary lives in [CONTEXT.md](CONTEXT.md) — notably "machine type" (not profile) and "dev box".

## Repo Layout

This repo root IS the chezmoi source directory. Files use chezmoi naming conventions:

| Prefix/Suffix | Effect |
|---------------|--------|
| `dot_` | Deploys as `.filename` in `$HOME` |
| `executable_` | Sets chmod +x |
| `private_` | Sets chmod 600/700 |
| `.tmpl` | Rendered as Go template |

### Key directories

| Source | Deploys to | Purpose |
|--------|-----------|---------|
| `private_dot_claude/` | `~/.claude/` | Claude Code config, hooks, statusline |
| `dot_codex/` | `~/.codex/` | Codex CLI config |
| `dot_gemini/` | `~/.gemini/` | Antigravity CLI (`agy`) instructions |
| `dot_local/bin/` | `~/.local/bin/` | User scripts (`dotup`, `dot-health`, `dot-secrets`, `sync-skills`) |
| `dot_config/mise/` | `~/.config/mise/` | mise tool versions (Node, Python, Codex, axi tools) |
| `.chezmoidata/` | (template data) | Package, machine and skills inventories |
| `dot_config/private_dotfiles/` | `~/.config/dotfiles/` | Rendered non-secret inventories |
| `dot_config/starship.toml` | `~/.config/starship.toml` | Prompt theme |
| `dot_config/karabiner/` | `~/.config/karabiner/` | Karabiner-Elements keymaps (macOS only) |
| `.chezmoiscripts/` | (not deployed) | Install scripts run by chezmoi |
| `docs/` | (not deployed) | ADRs (authoritative), plus dated plans, brainstorms, audits and research (historical) |

## Which docs to trust

Only `docs/adr/`, `CONTEXT.md` and this file describe the repo as it is. Files
under `docs/plans/`, `docs/brainstorms/`, `docs/audits/` and `docs/research/`
are dated records of what was considered at the time: they mention machines,
tools and designs that no longer exist. Check the code before acting on them.

## Conventions

- **chezmoi naming.** All deployed files use chezmoi prefixes (`dot_`, `executable_`, `private_`) and `.tmpl` suffix for templates.
- **Templates for OS differences.** Use `{{ .chezmoi.os }}` and `{{ .machine_type }}` in `.tmpl` files.
- **One directory per agent.** Each AI agent gets its own `dot_` directory.
- **Scripts in .chezmoiscripts/.** Package installs, tool setup, and post-apply actions.
- **Idempotent.** Scripts use `run_once_` or `run_onchange_` prefixes. Guard checks (`command -v`, `[ -d ... ]`).
- **1Password for secrets.** Keep Personal outside automation. No tokens in Git, templates or shell startup. See ADR 0007 for on-demand scopes.

## Adding a New Tool

1. Leave trials unmanaged. For a lasting tool choose shared, OS or machine type in `.chezmoidata/machines.yaml`.
2. Add chezmoi config when needed. Keep special installer logic in `.chezmoiscripts/`.
3. Test in a disposable home. A live apply runs installers and can change services.

## Adding a New Agent

1. Create `dot_agentname/` directory
2. Add config files inside it
3. Add install script to `.chezmoiscripts/` if needed
4. Update `.chezmoiignore` if any files are OS-specific

## Bootstrap

```bash
sh -c "$(curl -fsLS get.chezmoi.io)" -- -b "$HOME/.local/bin" init --apply Sanjeev-S
```

## Update

```bash
dotup --force
```

The scheduled updater follows main, so a merge deploys to every machine within
about a day. Keep unfinished work in a separate checkout.

## Maintenance

- Start with `dot-health status` (over SSH for another machine).
- Asked to look after these machines? [ADR 0010](docs/adr/0010-maintenance.md) says how it works and when to check with the owner.
- Run `python3 -I -B docs/tests/offline.py` before merging. Pass a suite name for one.

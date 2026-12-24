# dotfiles

Cross-platform (macOS + Linux) dotfiles managed by [chezmoi](https://www.chezmoi.io/) with [mise](https://mise.jdx.dev/) for language runtimes and [1Password](https://developer.1password.com/docs/cli/) for secrets.

## Bootstrap

```bash
# Choose the machine type. No credential is required for the inventory.
sh -c "$(curl -fsLS get.chezmoi.io)" -- -b "$HOME/.local/bin" init --apply Sanjeev-S
```

## What goes where

| Change | Source |
| --- | --- |
| Shared packages, machine-specific apps, runtime versions, Infinitary placement | [machines.yaml](.chezmoidata/machines.yaml) |
| Shared skills and agent-specific exceptions | [skills.yaml](.chezmoidata/skills.yaml) |
| Credentials for selected commands | [1Password migration](docs/adr/0007-scoped-secrets.md) |

Try a new app on any machine. Add it to the inventory only if a rebuild should
bring it back.
Choose each new machine's purpose explicitly. The current machine types are
described in [ADR 0009](docs/adr/0009-machine-inventory.md).

## Update

Manual:

```bash
chezmoi apply        # apply current source to $HOME
dotup --force        # run all update steps now
dot-health status    # this machine: last clean run, failures, versions
sync-skills --relink-only  # repair links using existing sources, offline
```

`dotup` fires hourly and skips if it succeeded in the last 24 hours. A failed run
retries the next hour. Unfinished edits in `~/dotfiles` put the source update on
hold. New shells show unresolved failures, and a push follows once updates are
overdue. Claude Code and Codex follow new releases. Node and Python take patches
only. No model runs in any of this. See [ADR 0010](docs/adr/0010-maintenance.md),
which also says how an agent should judge what to fix.

### Outside alarm

A machine that is off or stuck cannot report itself, so every clean run pings
[healthchecks.io](https://healthchecks.io), which emails after a long silence. Each
machine has its own check there. For a new machine, add a check named after its
machine type. Then, on a new or rebuilt machine, save that check's ping URL
outside the repo:

```bash
(umask 077 && pbpaste > ~/.config/dotfiles/ping-url)   # or paste with cat on Linux
dot-health ping && dot-health status
```

### Offline tests

```bash
python3 -I -B docs/tests/offline.py              # all suites, in parallel
python3 -I -B docs/tests/offline.py test_dotup   # one suite
```

They need Python 3.9+, Git and chezmoi, and use fake installers and services.

Overlapping runs skip, including `dotup --force`; the run lock releases automatically
when the running processes exit. On the personal Mac, existing Tailscale app installs
are left alone because cask upgrades require an administrator password. Update
Tailscale interactively through the app or `brew upgrade --cask tailscale-app`.

## Connecting

### Mac (Ghostty + Herdr)

Open Ghostty and run `herdr`. Local, Mac mini, and DGX Spark appear in
one sidebar. Additional machines saved with `herdr machine add <ssh-host>` join
the same interface automatically; no per-host launcher is needed.

Chezmoi manages `~/.config/herdr/config.toml`, Ghostty's config, the rendering
dependencies, and both plugins: `smarzban/herdr-file-viewer` (v1.17.0) and
`persiyanov/herdr-reviewr` (v0.46.0). Plugin versions are pinned to published
releases. Linux ARM64 builds file viewer with mise-managed Rust 1.96.0 because
upstream has no binary for that platform. Ubuntu's `batcat` is exposed as `bat`.

Provision the dev boxes before applying on a fresh personal Mac: its after hook
seeds Herdr's machine catalog over SSH. Existing saved entries are preserved.
The catalog, session state, and plugin registry remain Herdr-owned runtime data.
`herdr machine status --json` checks connectivity.

The prefix is **Ctrl+A**: Space selects a workspace, T creates a tab, D splits
vertically, Shift+D splits horizontally, F opens Files, and V toggles reviewr.
Plugin command tables stay at the end of the shared TOML config.

Updating a binary does not replace a running server; stop/restart an older
session only when its work can be interrupted.

### Mac (iTerm2 native tabs via ET + tmux -CC)
```bash
et sanjeevsuresh@macmini -c 'tmux -CC new-session -A -s main'
```

### Phone (Blink / mosh)
```bash
mosh sanjeevsuresh@macmini -- tmux attach -t main
```

### Plain SSH
```bash
ssh macmini -t 'tmux new-session -A -s main'
```

## What's included

| Tool | Purpose | Platform |
|------|---------|----------|
| Claude Code | AI coding assistant | Both |
| Codex | OpenAI Codex CLI + Matt Pocock skills | Both |
| Composio CLI | Connect coding agents to external app toolkits | Both |
| mise | Language runtime manager (Node, Python) | Both |
| mosh | Mobile-friendly SSH (UDP, roaming) | Both |
| Eternal Terminal | Auto-reconnecting remote shell | Both |
| Tailscale | Mesh VPN reaching the dev boxes (manual sign-in per device) | Both |
| tmux | Terminal multiplexer (persistent sessions) | Both |
| Herdr | Persistent agent workspaces across Local and saved dev boxes | Both |
| Oh My Zsh | Zsh plugin framework | Both |
| Starship | Fast, customizable prompt | Both |
| zsh-autosuggestions | Fish-like command suggestions | Both |
| zsh-syntax-highlighting | Real-time command highlighting | Both |
| ripgrep | Fast recursive search (`rg`) | Both |
| bat | `cat` with syntax highlighting | Both |
| glow | Markdown renderer for Herdr's file viewer | Both |
| fd | Fast `find` alternative | Both |
| fzf | Fuzzy finder | Both |
| delta | Git diff pager | Both |
| zoxide | Smarter `cd` | Both |
| gh | GitHub CLI | Both |
| 1password-cli | Secret management (`op`) | Both |
| ntfy hooks | Push notifications for Claude events | Both |
| ntfy subscriber | Native macOS notifications from ntfy | macOS |
| terminal-notifier | macOS Notification Center integration | macOS |
| JetBrains Mono NF | Nerd Font with icon support | macOS |
| iTerm2 | Terminal emulator | macOS |
| Ghostty | Terminal frontend for the shared Herdr interface | macOS |

## Notifications

Claude Code hooks send push notifications via [ntfy.sh](https://ntfy.sh) when:
- **Claude finishes** a task (Stop)
- **Claude needs input** (AskUserQuestion) — high priority

On macOS, a LaunchAgent subscribes to the ntfy topic and shows native Notification Center alerts via `terminal-notifier`. The subscriber starts automatically at login. An idle-detection wrapper pauses notifications when the terminal is active.

## Secrets

Personal stays separate. Use one read-only Dotfiles service account per
machine that needs it. The updater, new shells and installers no longer load
the global cache. On provisioned machines `hf` and `wandb` get their own
credentials. A trusted project can use `dot-secrets training -- python train.py`.
No project directory automatically grants access.

**Existing machines keep using their current service account** until
`rotate-op-token.sh` installs a replacement. New shells no longer export every
key, so run other tools through `dot-secrets SCOPE -- command`. See
[ADR 0007](docs/adr/0007-scoped-secrets.md).

## Tailnet one-time setup (admin console)

Two account-level settings make "ssh anytime, no re-auth" hold:

- **Once per device, after it joins:** Machines → device → Disable key expiry.
  Otherwise the node key forces a browser re-auth every 180 days and the box
  silently drops off the tailnet.
- **Once per tailnet:** the policy file's `ssh` section needs an `accept` rule.
  The default rule's `check` action re-prompts a browser auth every 12h and
  breaks the non-interactive et bootstrap; a missing `ssh` section denies
  Tailscale SSH entirely:

```jsonc
"ssh": [{
  "action": "accept",
  "src":    ["autogroup:member"],
  "dst":    ["autogroup:self"],
  "users":  ["autogroup:nonroot", "root"]
}]
```

`tailscale up` is declarative: re-running it without `--ssh`/`--hostname`
silently drops those settings — always repeat the full flag set shown in the
runbooks below.

## Mac mini (mac-dev)

Tailscale runs as the open-source `tailscaled` system daemon — not the GUI app —
so the box is on the tailnet from boot with nobody logged in (ADR 0004).
Bring-up or recovery:

```bash
# On the mini (first time: remove any GUI Tailscale.app after signing out of it)
chezmoi update        # installs tailscale formula, registers daemon,
                      # enables Remote Login, starts et
sudo tailscale up --ssh --hostname=macmini
# then: disable key expiry for the new device (see Tailnet one-time setup)

# From any signed-in device
ssh macmini
macmini-connect       # et + tmux -CC
```

If `systemsetup -setremotelogin on` errors (Full Disk Access), enable Remote
Login in System Settings > General > Sharing instead.

The daemon runs a copy of the binary at `/usr/local/bin/tailscaled`, not the
brew-prefix one — after `brew upgrade tailscale`, re-run
`sudo "$(brew --prefix)/bin/tailscaled" install-system-daemon` to refresh it.

### Infinitary

The mini hosts Infinitary. Its [LaunchAgent](https://github.com/infinitary-labs/infinitary-apps/blob/main/docs/run.md)
starts at macOS login and restarts after a crash. Locking the screen is fine.
Logging out stops it. After a reboot it needs a login, even when SSH works.

On a new MacBook, pair once before opening Infinitary. Check the mini’s name
before confirming. This also lets the MacBook run projects assigned to it.

```bash
app=/Applications/Infinitary.app/Contents/MacOS/Infinitary
ssh macmini "$app status"
"$app" work join "$(ssh macmini "$app link --json" | jq -er .link)"
open -a Infinitary
```

Connect a model provider for the mini in the MacBook window. To pair a phone,
use **Settings → Devices → + A phone** or run `ssh macmini "$app link --phone"`
for a one-use QR code. Use Tailscale away from home.

The DGX Spark runs assigned projects. The mini keeps the conversations, memory
and schedules. After a Spark rebuild, run this on the MacBook to pair it again.
This grants the Spark permission to control the mini’s Infinitary too.

```bash
ssh macmini '/Applications/Infinitary.app/Contents/MacOS/Infinitary link --json' |
  jq -er .link |
  ssh dgx-spark 'IFS= read -r link && printf "yes\n" | infinitary work join "$link"'
ssh dgx-spark 'infinitary work status'
```

In the project’s **Runs on** menu, select **dgx-spark**. The Spark uses its own
tools and sign-ins. Its user service needs systemd linger to run after logout.

## DGX Spark

The Spark boots the instant power is connected and has no status LED — fans are
the only sign it is on. Complete NVIDIA's first-boot wizard over Ethernet — the
box's standing primary link, not just a setup convenience; Wi-Fi is fallback-only
(ADR 0005). Create the `sanjeevsuresh` user and do not interrupt the wizard while
it is working.

**A screen is needed exactly once.** The wizard's monitor-free path (a `spark-…`
Wi-Fi hotspot serving a captive-portal setup page) exists only until setup
completes; afterwards the box runs no sshd and no web portal, so nothing remote
can reach it. Recovering that state means a full USB re-image, which itself
requires a display and keyboard, so a one-time HDMI session is always the
cheaper path. After the bootstrap below installs sshd, the screen is never
needed again.

Ubuntu's automatic updater grabs the dpkg lock as soon as the box gets internet;
`chezmoi init` then fails with "could not get lock". Wait it out — never delete
the lock file:

```bash
while sudo fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do sleep 10; done
```

Use DGX Dashboard to install all OS, driver, and firmware updates before
continuing, then run:

```bash
sudo hostnamectl set-hostname dgx-spark
sh -c "$(curl -fsLS get.chezmoi.io)" -- -b "$HOME/.local/bin" init --apply Sanjeev-S
# Choose machine type: dgx-spark

sudo tailscale up --ssh --hostname=dgx-spark
# then: disable key expiry for the new device (see Tailnet one-time setup)
tailscale status
tailscale ip
```

Only the first two commands need the console. Once sshd is up, the rest can be
driven over LAN ssh from another machine — the repo's `authorized_keys` and
passwordless sudo are already in place, and `tailscale up` prints its URL to a
log you can read remotely:

```bash
ssh sanjeevsuresh@<lan-ip> 'nohup sudo tailscale up --ssh --hostname=dgx-spark > /tmp/tsup.log 2>&1 & sleep 10; cat /tmp/tsup.log'
```

Open the authentication URL printed by `tailscale up`, approve the Spark in the
tailnet, and connect from a signed-in device:

```bash
ssh dgx-spark
```

Or one-command: `dgx-spark-connect` (et + tmux -CC). In Herdr, `dgx-spark` is a saved machine.

Tailscale authentication is deliberately not automated: no reusable auth key is
stored in this repo. If the tailnet uses a custom access policy, it must permit both
network access and Tailscale SSH to this device.

The `dgx-spark` machine type treats the box's contents as disposable: it grants the
account passwordless sudo, disables system sleep, enables Wi-Fi autoconnect with
power saving disabled, and gives local agents unrestricted tool access. Do not put
broad personal credentials on this host or advertise home-LAN subnet routes from it.

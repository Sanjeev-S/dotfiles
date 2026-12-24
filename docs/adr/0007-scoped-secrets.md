# Per-machine 1Password access for selected commands

Each provisioned machine gets its **own** read-only service account for the
**Dotfiles** vault. Keep only credentials every such machine may access there.
Use a separate vault and account when the trust boundary differs, as for
an always-on agent fed by outside messages. Any process running as the login user can read the token and reach
the whole vault. The command scopes reduce accidental inheritance only.

## Provisioning and migration

**Until a machine is migrated**, `dot-secrets` reads the service account already
in `~/.config/dotfiles/.env`. It parses that one value and never runs the file.
Alerts and scoped commands therefore keep working. A token installed by
`rotate-op-token.sh` takes precedence. Remove the fallback once every machine
has one.

These are manual changes, separate from bootstrap and apply.

1. Inventory old consumers and pause unattended updates during migration.
   In 1Password create one account per machine with read access to Dotfiles
   only. Verify permissions and vault membership in the console. A successful
   vault lookup alone cannot prove exclusivity or read-only access.
2. Deploy the reviewed source. The helper requires system Python 3.9+ at
   `/usr/bin/python3` and the 1Password CLI in a standard Homebrew or system
   bin directory. Run `bash ~/dotfiles/rotate-op-token.sh` from a trusted
   interactive terminal. Paste the new token at the hidden prompt. It checks
   vault access before atomically replacing the single raw 0600 token file
   `~/.config/dotfiles/private/op-token` in an owned 0700 directory.
   This supports headless SSH, systemd and launchd. The token is plaintext
   and must be excluded from sync and unprotected backups.
3. Test `secrets-refresh` and a scoped tool in a fresh session. Restart
   long-lived shells, tmux sessions, agents and the mac-personal ntfy subscriber
   as appropriate. They can retain old environments or an old topic. Check
   notifications and scheduled updates before retiring previous credentials.
4. Separately remove the legacy `op_token` data entry from the active chezmoi
   config, `~/.config/dotfiles/.env`, `~/.config/dotfiles/secrets.sh` and
   stale temp or backup copies after reviewing other uses. Revoke the previous
   account only after all its consumers migrate. Rotate downstream credentials
   if previously exposed. Apply never performs this cleanup.

For subsequent account rotation repeat steps 1–3 before revocation. For
rollback, disable the new account and remove its token file, then start a
fresh session. Shell startup, bootstrap and the updater work unprovisioned.
Reprovision a known good restricted account if authenticated tools are needed.
No legacy cache is rebuilt.

## Command behavior

- In fresh interactive zsh sessions on provisioned machines, `hf` and `wandb`
  each receive their own credential. Automatic injection accepts executables
  in `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin`
  or `/bin`. Use `command hf` to bypass injection.
- For a **trusted** project or virtual environment, explicitly run
  `dot-secrets training -- python train.py` for Hugging Face and Weights &
  Biases together, or `dot-secrets hf -- python fetch.py` for Hugging Face
  alone. Other scopes are `wandb`, `openrouter`, `composio`, `runpod`,
  `runpod-s3`, `thundercompute` and `pangram`. RunPod API and S3 access
  are separate. Directory changes and project files never select a scope.
- The helper drops inherited managed credentials, 1Password settings and
  other `op://` references. `op run` resolves only the selected map and
  `/usr/bin/env` removes the account token before starting the tool. The tool,
  its plugins and descendants receive the selected credentials. They can log
  or persist them, so review the tool, environment and project first.
- `secrets-refresh` reads only the ntfy topic, which proves an alert could be
  sent. Notifications
  resolve only the ntfy topic, using HTTPS directly to keep it out of command
  arguments. Without an account the check passes with a warning and
  notifications report failure. A broken account fails the check. The
  mac-personal subscriber waits locally for configuration. It reconnects after
  15 seconds, or after 15 minutes if the last attempt failed within 5. Messages
  sent in between reach the phone but not the Mac.
- `op run` uses `--no-masking`. Masking pipes the output, which breaks prompts
  and progress bars. A tool that prints its key will show it.
- Each launch, notification or check needs network access and consumes
  1Password API quota. Avoid calling the launcher inside a tight loop.
  Rotated items take effect on the next invocation or subscriber reconnect.

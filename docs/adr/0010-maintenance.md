# Scripts maintain, agents advise

Amends [ADR 0001](0001-dotup-scheduling-architecture.md). Everything routine is
a plain script, so a normal day uses no model quota. An agent is involved only
when something is wrong or a person asks.

## What runs without an agent

`dotup` still fires hourly and stops if it succeeded in the last 24 hours.

- **Source first.** It fast-forwards `~/dotfiles` and applies it before any other
  step, so a later bug cannot block its own fix. Unfinished edits, or a branch
  other than main, put the source update on hold. They are never stashed or
  applied. A hold counts as a failure after three days.
- **The repo wins.** Apps rewrite their own managed config, and an unforced
  apply stops at the first such file. The apply is forced. Local
  changes it replaced are kept in `~/.local/state/dotup/overwritten-*.diff`, the
  newest ten.
- **Pinned runtimes.** Node and Python take patches within the line set in
  [machines.yaml](../../.chezmoidata/machines.yaml). `dot-health` pushes once
  when a newer line appears. Moving a pin is the owner's decision. Node usually ships fixes only in
  its next minor, so do not leave that pin for long.
- **Health.** `dot-health check` runs the main tools and compares the runtimes
  with their pins.
- **Alerts.** Hourly retries clear most failures, so nothing is pushed until
  there has been no clean run for `alert_after_hours` (30 on the dev boxes, 96 on
  the laptop). It then repeats at most once a day. An undelivered alert is
  retried on the next run.

`dot-health status` prints a machine's state as JSON. It works over SSH and is
the first thing an agent should read. It treats silence as overdue, but a dead
scheduler or a powered-off machine cannot report itself. Neither can a machine
whose 1Password account broke, because the push needs that account.

So each clean run also pings its own [healthchecks.io](https://healthchecks.io)
check, which emails the owner after 36 hours of silence from a dev box or seven
days from the laptop. The free plan covers 20 checks. Pinging Claude Duet instead
is not possible, and having it poll would spend quota every day and stop at a
usage limit. The address stays in `~/.config/dotfiles/ping-url`, outside the repo.

## What an agent may do

The owner settled this on 2026-12-24.

| Without asking | Ask first |
| --- | --- |
| Read status, logs and the `overwritten-*.diff` files | Add or remove a tool, service or feature |
| Rerun `dotup --force`, `sync-skills`, `mise reshim` | Move a runtime to a new minor or major |
| Merge a fix to main that restores existing behavior, once the offline tests pass | Touch credentials, permissions, SSH, Tailscale or sudo |
| | Delete data, discard edits, kill processes, reboot |

When unsure which side something falls on, ask. Merging to main deploys to every
machine within about a day.

These are instructions, not enforcement. The dev boxes run agents without
permission prompts ([ADR 0002](0002-claude-permission-mode-on-dev-boxes.md)).

## Considered and dropped

A coordinated repair queue on the mini collected failure reports, asked Codex
for a diagnosis and could publish one kind of fix, a longer installer timeout.
It was about 1,000 lines. The step timeout it adjusted dates from 2026-12-06 and
had stopped four steps by the time of this decision, none of them an installer.

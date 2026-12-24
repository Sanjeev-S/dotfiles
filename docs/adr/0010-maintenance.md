# Daily updates and local recovery

This amends [ADR 0001](0001-dotup-scheduling-architecture.md). The existing
launchd and systemd timers stay in place. The hourly lock and 24-hour
last-success check remain. A failed forced run also retries at the next
opportunity. The durable banner and one push per changed failure set remain.
Delivery requires [notification credentials](0007-scoped-secrets.md).

## Updates and recovery

The source step checks for edits on main before and after fetching, permits
only a fast-forward to origin/main, checks again, and applies without force.
Local research notes under docs/research are ignored by both the check and
chezmoi. A conflict stops the source step. The independent update steps
continue using the previously deployed files. Work on a detached checkout
so the scheduler never sees unfinished changes.

Node and Python follow the major.minor lines in the
[machine inventory](../../.chezmoidata/machines.yaml). Both the inventory
and the deployed mise config must agree. A broader selector blocks the
upgrade step. Check changes to these lines before merging, since an apply
can also install tools. Claude Code and Codex CLI follow new releases.
The [mise upgrade policy](https://mise.jdx.dev/cli/upgrade.html) keeps old
versions. The updater no longer uninstalls global npm packages or prunes
old installs. Review disk use periodically.

`dot-maintain health` checks that the four main commands return versions
and the runtimes match their series. This smoke check cannot prove every
project works. Look under `~/.local/state/dotup` for these local records.

| File | Contents |
| --- | --- |
| `versions.json` | Current and previous observed releases, updated after passing version checks |
| `history.json` | Transitions, recent checks, open incidents and current inventory observations |
| `report-YYYY-MM.json` | Prior period changes, recoveries, unmanaged software and runtime suggestions |

For a bad update, keep affected sessions open, pause scheduling before
recovery and inspect the recorded previous release. Verify that the old
install still exists. For example, run `mise exec npm:@openai/codex@VERSION -- codex --version`
with the previous version to check it, then launch the same way. Mise may
download a missing release. A native Claude release may need a vendor
reinstall. Neither is automatic rollback. Resolve the update policy before
resuming. An inventory rollback alone does not uninstall anything.

## Monthly report

At the first run in a new UTC month each machine writes its report and
sends a summary of counts and suggested runtime versions when provisioned.
App names and executable names stay local. Discovery covers /Applications,
~/Applications and executable files in ~/.local/bin. Repeat observations
are suggestions to review. They do not indicate actual usage. Discovery
does not run, adopt or remove software. `mise latest` lookups are advisory.
A missed month produces one report for the recorded period when the
machine next runs. Read it locally with `dot-maintain report`.

## One local intervention per incident

The [policy](../../.chezmoidata/maintenance.yaml) selects mac-personal,
mac-dev and dgx-spark. Other machine types stay out unless explicitly
listed. Set `agent: disabled` to stop both agent and fallback repairs.
There is no new scheduler. This code runs under the current update lock.
The supervisor can report a crashed updater. An inactive timer or sleeping
machine still needs to wake before local recovery can run.

1. The first failure records the affected steps and triggers the existing
   alert. The next hourly opportunity retries the full update.
2. Two matching failures with the same exit codes no more than 48 hours apart qualify
   only for skills, Codex, runtime or version checks. A simultaneous
   credential, source, installer or unsupported error prevents intervention.
3. Persist an attempt in history **before** asking the local agent. The
   [Codex adapter](../../dot_local/bin/executable_dot-triage) receives
   only fixed step identifiers. It uses [non-interactive Codex](https://learn.chatgpt.com/docs/non-interactive-mode)
   with an empty working directory, read-only mode, shell tools and web
   search disabled, and user configuration skipped. This may use the machine's
   existing Codex sign-in and model quota. The login user remains the trust
   boundary. The agent gets no update logs or raw command output as input.
4. A valid choice can rebuild mise shims or relink skills from cached sources.
   A review decision, an invalid answer or an incompatible choice triggers
   human review. If the adapter cannot run, allow only an offline relink for
   a skills-only failure or a shim rebuild for a single failed managed CLI
   or runtime accompanied by a failed health check. No model text goes to
   a shell. The fixed actions have a 60-second timeout.
5. Only a subsequent clean update confirms recovery. If still failing, alert
   once and continue the normal hourly retry. A changed error list cannot
   trigger a second intervention before recovery. The monthly history
   records decisions and subsequent results.

The same broken link on two hosts can need two local repairs. A local
intervention cannot edit the repository, push, provision accounts or
restart services. The mini handles persistent failures under the separate
[shared repair rules](0011-shared-repair.md).

## Optional mini monitoring

The `watch` list starts empty. With approved destinations the mini can query
`dot-maintain status` over existing noninteractive SSH with host verification
and no agent forwarding. Only categories, attempt count and a 48-hour stale
flag are reported. Stale or unreachable machines generate an alert. The mini
cannot queue remote repairs via this protocol. No inbound SSH to the Air
is required for local recovery. No watch checks occur until configured.

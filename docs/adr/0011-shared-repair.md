# A single repair queue on the Mac mini

The three machines keep their existing hourly triggers. Each calls
[dot-supervise](../../dot_local/bin/executable_dot-supervise), which runs
`dotup` first. Normal updates and [local recovery](0010-maintenance.md)
continue if another machine or the mini is unavailable.

## What happens after failure

1. Give retries and a permitted local repair time to work. Wait for the
   next run after a local intervention. Send a persistent failure or a
   withdrawal when the evidence changes. Even if the updater crashes before
   writing history, two failed attempts can produce a maintenance incident.
2. The Air sends a report to the mini. The mini reads its own report and
   polls Spark, including on hours when its own daily update skips. Both
   routes use existing batch SSH with strict host verification and no agent
   forwarding. No inbound Air login, new key or new service is needed.
3. [dot-incident](../../dot_local/bin/executable_dot-incident) limits reports
   to the machine type, time, revision, failed steps, exit codes, attempt count
   and numeric tool versions. The mini keeps the latest report per machine
   under `~/.local/state/dotup/inbox`. Evidence expires after 48 hours.
4. [dot-repair](../../dot_local/bin/executable_dot-repair) reserves one case
   per matching revision and failure set, distinguishing installer timeouts.
   A lock serializes the queue. Later matching reports join that case. At most
   one new case runs each hour. A crash leaves a reservation for review.
5. The mini uses Codex to diagnose from filtered observations and selected
   committed updater, skill, maintenance and test sources. It can request
   a corrected proposal once. An eligible change gets a separate Codex review.
   These calls use the mini's existing account and quota. Credentials, raw
   logs and working files stay out of the prompt. Source synchronization
   and credential failures go straight to review without inference.

## What can reach public main

A specific installer can move from **20 to 25 minutes** after two matching
watchdog timeouts. Eligible installers are Claude Code, Cursor, Codex,
Node, Python, axi, Treehouse and no-mistakes. A vendor exit or unrelated
termination does not qualify. The allowed difference is exactly one timeout
value for the reported step. Runtime versions, origins, permissions, secrets,
install commands and the coordinator itself are outside this rule.

A fixed test simulates a 21-minute install, requires the original watchdog
to stop it and the new limit to let it finish, then runs the updater,
maintenance, skill and inventory suites in parallel. Model-supplied tests
never run. This proves the behavior of the timeout. Only the actual machine
can confirm whether the underlying installation succeeds.

The mini builds a one-file commit with a temporary index and a local
`repair/` branch. It checks current reports, policy, clean main, GitHub
destination and remote head before a normal fast-forward push. It never
forces, rebases or retries a rejected push. Machines pick up the change
through their usual updates. Repeating the same failure on the repair
revision goes to review. No external reviewer or additional scheduler
participates.

## Inspection and recovery

Run `dot-repair status` on the mini. Private reports, proposed changes,
diagnoses, commit IDs and outcomes live under `~/.local/state/dotup/repairs`.
A broader proposal stays there without execution or publication. A stale
base, missing sign-in, broken tests or rejected push requires a check.
Notifications need a provisioned account. Record the result of any manual
repair by letting the next update run.

Set `publish: local` in the [policy](../../.chezmoidata/maintenance.yaml)
to keep tested commits on the mini. Set `shared_repairs: false` to stop
coordination or `agent: disabled` to stop automatic repairs. Confirm the
effective policy on the mini before resuming jobs. Revert a published fix
with a new reviewed commit. Keep the queue for diagnosis. Follow the
[first deployment procedure](0012-coordinated-update.md) for the initial
transition from the legacy updater.

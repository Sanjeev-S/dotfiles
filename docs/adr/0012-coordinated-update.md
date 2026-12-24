# Coordinate the first supervised update

The legacy updater on the Air (`mac-personal`), Mac mini (`mac-dev`) and
Spark (`dgx-spark`) loads the old environment and forces an apply.
Publishing to public `main` can change all three at the next eligible run.
Keep work local until publication is approved. Obtain separate approval
for live changes, credentials, installers and running project scripts.

## Preflight with automation disabled

1. Record the previous commit and scheduler state on each host. Preserve
   the Air's overlapping source edits, including the untracked Infinitary
   template, in a private local copy of just those nonsecret files.
   Reconcile them before advancing the checkout. Stop on unexpected drift.
2. Rehearse in disposable homes with synthetic data and scripts excluded.
   Set `agent: disabled`, `shared_repairs: false` and `publish: local` in
   the temporary policy. Keep those overrides out of Git. Check system
   Python 3.9+, pinned runtimes, inventories and scheduler paths.
3. Decide whether each host can reuse an existing approved account,
   needs provisioning under [ADR 0007](0007-scoped-secrets.md), or can
   run without automatic credentials and notifications. Confirm actual
   account permissions and which commands need `hf`, `wandb`, `training`,
   `openrouter`, `composio`, `runpod`, `runpod-s3`, `thundercompute` or
   `pangram`. Scopes limit injection only. Never copy secrets into staging,
   backups, Git, logs or reports. Leave legacy config and caches in place.

## Cutover

1. Pause both launchd jobs for updates and the Spark user timer. Wait for
   active runs and deferred reloads to finish. Confirm all three are idle
   before changing live sources or merging to `main`. If a host must keep
   the legacy setup, defer the merge.
2. Stage the reviewed revision on the mini, Spark and Air. Deploy the
   three inventory JSON files with the temporary policy and the reviewed
   helpers, including `dot-incident`, `dot-repair` and `dot-supervise`.
   Keep scripts excluded. Verify approved scopes in a fresh session before
   switching shell startup and notification hooks. `secrets-refresh` can
   succeed without credentials. Restart the Air subscriber after migration.
3. Check the existing SSH routes with strict host verification. The Air
   sends reports to the mini. The mini polls Spark because Spark lacks a
   trusted host key for the mini. Use synthetic data and an isolated inbox
   to check both routes without adding new trust. Verify the mini can use
   its existing Codex sign-in and GitHub access before enabling repairs.
4. After publication approval, merge and fast-forward each clean checkout.
   Keep jobs paused and the temporary policy in place. Run approved
   installer hooks interactively, excluding the scheduling hook. The
   changed package hook invokes Homebrew on the Macs and can require
   sudo for apt and enabling `tailscaled` on Spark. Review service and
   installer effects before proceeding. Verify mise, skills and updater
   paths on all three machines.
5. Restore the reviewed policy on all three machines with `agent: codex`,
   `shared_repairs: true` and `publish: narrow`. Only the mini publishes.
   Run the scheduling hook last, first on the mini, then Spark, then Air.
   Launchd's `RunAtLoad` and systemd's `enable --now` can trigger immediate
   work. Keep the existing hourly times. Verify each job targets
   `dot-supervise` and check the first eligible update and notifications.
   Retire old credentials only after all consumers migrate and cleanup
   is explicitly approved.

## Rollback

At the first unexpected change, pause all jobs and restore the disabled policy.
Keep working sessions open. Restore affected nonsecret files and job
definitions from the recorded revision with scripts excluded. Defer any
restore that would reactivate legacy credential loading. Preserve
local edits and leave credentials untouched. Recover changed runtimes
separately using [ADR 0010](0010-maintenance.md). If published, revert
the change on `main` with approval before resuming. Verify access and
shell startup first. Keep legacy jobs paused if they would reload old
credentials or force an unsafe apply.

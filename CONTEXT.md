# Dotfiles

Cross-machine environment for one person's fleet — a personal laptop plus
always-on dev boxes, cloud and owned — kept reproducible by chezmoi.

## Language

**Machine type**:
The identity a box declares once at bootstrap (`mac-personal`, `mac-dev`,
`linux-dev`, `dgx-spark`) that drives every per-machine configuration
difference.
Choose future cloud machine types by purpose. A new cloud machine does not
automatically inherit any one dev box's capabilities or credentials.
_Avoid_: machine profile, role, host type

**Dev box**:
An always-on machine used for remote interactive work: the owned hardware `mac-dev` (Mac mini) and
`dgx-spark`, or a cloud `linux-dev` box (none currently).
Everything except the personal laptop.
_Avoid_: server, remote, agent box

**Managed tool**:
A tool declared for installation on rebuild. Unmanaged software stays in
place until explicitly adopted or removed. See [ADR 0009](docs/adr/0009-machine-inventory.md).

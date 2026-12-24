# Declare tools by machine type

Keep the existing chezmoi bootstrap and mise. A machine declares its type once.
[`machines.yaml`](../../.chezmoidata/machines.yaml) holds common packages,
OS-specific additions, and the differences between machine types. The
package hook and mise config reject a type selected on the wrong OS.

| Machine type | Infinitary | Tailscale | Maintenance host |
| --- | --- | --- | --- |
| `mac-personal` | Worker | App | No |
| `mac-dev` | Host | System daemon, [ADR 0004](0004-tailscale-macos-system-daemon.md) | Yes |
| `dgx-spark` | ARM64 worker | Linux daemon | No |
| `linux-dev` | Disabled | Unmanaged | No |

Infinitary bootstraps from a pinned, checksummed release. Only the mini
registers the host at login. Pair workers manually. No pairing credentials
belong in the inventory. Changing the desired mode leaves existing pairings
and services intact.

## Adding tools

- Try software locally. Add it to the inventory when it should survive a rebuild.
- Use `packages.common` for identical Homebrew and apt package names. Use
  `formulae`, `casks` or `apt` under an OS or a machine type for narrower scope.
  Casks map to application names without `.app`. Use an empty name for fonts
  and command-line casks. Explicit installers still handle signed downloads,
  third-party apt repositories and services.
- Use `packages.mise_tools` for shared versions. A machine's `mise_tools`
  adds tools or overrides individual versions. Keep Node and Python on
  quoted major.minor versions for patch updates. Review larger changes
  before moving a pin. Codex and the axi tools follow `latest`.
- The local `~/.config/dotfiles/machine.json` describes the desired tools
  for discovery. `command_names` handles package names that differ from
  their executable. `commands` adds names supplied by other installers.
  Neither field installs software.

Removing an entry stops requesting it on future installs. The package hook
does not reconcile by uninstalling local software. Existing app bundles
stay under their current updater. Revisit this model if two machines of
the same type need different persistent tool sets.

{{- $mode := (index .machines .machine_type).infinitary -}}
{{- if not (has $mode (list "none" "host" "worker")) -}}
{{ fail "Unknown Infinitary mode" }}
{{- end -}}
{{- if ne $mode "none" -}}
{{- $version := "0.8.20" -}}
{{ if eq .chezmoi.os "darwin" -}}
# Install the same signed release on both Macs. Infinitary handles updates.
if [ ! -d /Applications/Infinitary.app ]; then
    (
        version={{ $version }}
        sha256=c64bf4df79c9df772f2b6b65026104d05218b0a80f043d2673a121b8cf6eaf86
        tmp="$(mktemp -d)"
        trap 'rm -rf "$tmp"' EXIT
        curl -fsSL --retry 3 -o "$tmp/infinitary.zip" \
            "https://downloads.getinfinitary.com/releases/v$version/Infinitary-$version-universal.zip"
        echo "$sha256  $tmp/infinitary.zip" | shasum -a 256 -c -
        ditto -x -k "$tmp/infinitary.zip" "$tmp"
        codesign --verify --deep --strict "$tmp/Infinitary.app"
        spctl --assess --type execute "$tmp/Infinitary.app"
        mv -n "$tmp/Infinitary.app" /Applications/
    )
fi
{{ if eq $mode "host" -}}
# Infinitary owns the LaunchAgent. Re-registering it restarts the running host.
if [ ! -f "$HOME/Library/LaunchAgents/com.getinfinitary.infinitary.run.plist" ]; then
    /Applications/Infinitary.app/Contents/MacOS/Infinitary start-at-boot
fi
{{ end -}}
{{ else if and (eq .chezmoi.os "linux") (eq .chezmoi.arch "arm64") (eq $mode "worker") -}}
# The ARM64 package pulls in Xvfb. Pairing installs the user service.
if ! command -v infinitary >/dev/null; then
    (
        version={{ $version }}
        sha256=0d22eedcfcc4da1bdac5116b35cb6da45eed7055a855f2db36cbe76031d81ece
        tmp="$(mktemp -d)"
        trap 'rm -rf "$tmp"' EXIT
        curl -fsSL --retry 3 -o "$tmp/infinitary.deb" \
            "https://github.com/infinitary-labs/infinitary-apps/releases/download/v$version/infinitary-$version-linux-arm64.deb"
        echo "$sha256  $tmp/infinitary.deb" | sha256sum -c -
        chmod 711 "$tmp" # Let _apt traverse the download directory.
        "${SUDO[@]}" apt-get install -y --no-remove --no-install-recommends "$tmp/infinitary.deb"
    )
fi
{{ else -}}
{{ fail "Infinitary requires macOS or a Linux ARM64 worker" }}
{{ end -}}
{{ end -}}

#!/usr/bin/env bash
# This LaunchAgent has KeepAlive. Wait locally until provisioned, then back
# off after disconnects or errors so a bad account cannot spin up op calls.
while true; do
  while [ ! -f "$HOME/.config/dotfiles/private/op-token" ]; do sleep 60; done
  "$HOME/.local/bin/dot-secrets" --subscribe >/dev/null 2>&1
  sleep 900
done

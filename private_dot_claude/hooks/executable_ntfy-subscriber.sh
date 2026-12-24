#!/usr/bin/env bash
# This LaunchAgent has KeepAlive. Wait locally until provisioned. Reconnect
# promptly after a normal disconnect (sleep, Wi-Fi change), but back off when
# the subscription failed at once, so a bad account cannot spin up op calls.
while true; do
  until [ -f "$HOME/.config/dotfiles/private/op-token" ] || [ -f "$HOME/.config/dotfiles/.env" ]; do sleep 60; done
  started=$SECONDS
  "$HOME/.local/bin/dot-secrets" --subscribe >/dev/null 2>&1
  if [ $((SECONDS - started)) -ge 300 ]; then sleep 15; else sleep 900; fi
done

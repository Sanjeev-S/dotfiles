#!/bin/bash
# Run from your reviewed checkout after deployment. Reads a new token from a TTY.
exec "$HOME/.local/bin/dot-secrets" --provision

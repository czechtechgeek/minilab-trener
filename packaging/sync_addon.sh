#!/usr/bin/env bash
# Copy the single source of truth (app/) into the add-on build context.
#
# The add-on build context is addon/, so its Dockerfile cannot reach ../app.
# addon/src/ IS committed, so run this BEFORE EVERY COMMIT - not just before a
# tag - or the committed copy drifts from the real sources and the user
# installs a stale mix.
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"

mkdir -p "$DIR/addon/src"
rsync -a --delete \
  --exclude '__pycache__' --exclude '*.pyc' --exclude '.pytest_cache' \
  "$DIR/app/" "$DIR/addon/src/"

cp "$DIR/requirements.txt" "$DIR/addon/src/requirements.txt"

echo "synced app/ -> addon/src/"
echo "  $(find "$DIR/addon/src" -type f | wc -l) souboru, $(du -sh "$DIR/addon/src" | cut -f1)"

# Guard against the classic mistake: the add-on would start and immediately
# die if the port in config.yaml is not the one the server binds.
PORT_CFG="$(grep -E '^\s*ingress_port:' "$DIR/addon/config.yaml" | tr -dc '0-9')"
PORT_DOCKER="$(grep -E '^EXPOSE' "$DIR/addon/Dockerfile" | tr -dc '0-9')"
PORT_RUN="$(grep -oE 'PORT:-[0-9]+' "$DIR/addon/run.sh" | tr -dc '0-9')"
if [ "$PORT_CFG" != "$PORT_DOCKER" ] || [ "$PORT_CFG" != "$PORT_RUN" ]; then
  echo "PORT MISMATCH: config.yaml=$PORT_CFG Dockerfile=$PORT_DOCKER run.sh=$PORT_RUN" >&2
  exit 1
fi
echo "  port ${PORT_CFG} consistent across config.yaml, Dockerfile, run.sh"

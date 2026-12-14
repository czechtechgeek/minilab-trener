#!/bin/sh
# Plain /bin/sh on purpose: bashio and with-contenv exist only in the HA base
# images and would make this image fail to start outside Home Assistant.
set -e

# /data is the mounted volume that survives add-on updates.
# Nothing that should persist may live inside the image.
export APP_DB="${APP_DB:-/data/minilab.db}"
export PORT="${PORT:-8100}"

# 1 worker + threads: SQLite with a single writer, and this is a personal app.
# More workers would only fight over the write lock.
exec python3 -m gunicorn \
  --bind "0.0.0.0:${PORT}" \
  --workers 1 \
  --threads 4 \
  --timeout 120 \
  --access-logfile - \
  app:app

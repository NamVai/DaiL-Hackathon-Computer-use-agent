#!/bin/bash
# Launcher for the Chromium bundled with the Playwright base image.
CHROME=$(ls -1 /ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | head -1)
if [ -z "$CHROME" ]; then
  CHROME=$(command -v chromium chromium-browser google-chrome 2>/dev/null | head -1)
fi
if [ -z "$CHROME" ]; then
  echo "No chromium binary found" >&2
  exit 1
fi
exec "$CHROME" --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --user-data-dir=/home/agent/.chrome-agent --no-first-run --start-maximized "$@"

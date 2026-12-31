#!/usr/bin/env bash
set -euo pipefail

# Transcribe the most recently modified inbound Telegram audio file.
# Uses the existing ./transcribe.sh pipeline and its shared STT backend switch.

INBOUND_DIR="${INBOUND_DIR:-$HOME/.openclaw/media/inbound}"
EXT_GLOB="${EXT_GLOB:-*.ogg}"

shopt -s nullglob
files=("$INBOUND_DIR"/$EXT_GLOB)
shopt -u nullglob

if [ ${#files[@]} -eq 0 ]; then
  echo "No inbound files found at: $INBOUND_DIR/$EXT_GLOB" >&2
  exit 2
fi

# Pick newest by mtime.
latest_file=$(ls -1t "$INBOUND_DIR"/$EXT_GLOB | head -n 1)

# Print selection metadata up front (helps avoid confusion).
# GNU stat (Linux)
if stat_out=$(stat -c '%y' "$latest_file" 2>/dev/null); then
  latest_mtime="$stat_out"
else
  latest_mtime="(mtime unavailable)"
fi

echo "Selected latest inbound audio: $latest_file" >&2
echo "Modified: $latest_mtime" >&2

# Run the normal pipeline. It writes transcript.txt in the current directory.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR"

./transcribe.sh "$latest_file"

# Echo transcript to stdout for convenience.
cat transcript.txt

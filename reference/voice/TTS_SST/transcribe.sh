#!/bin/bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <input_audio_file> [--context TEXT | --context-file FILE]" >&2
  exit 1
fi
/usr/bin/python3 "$SCRIPT_DIR/sttctl.py" decode "$@"

# Retention safety: keep at most the newest audio file in TTS_SST.
if [ -x "$SCRIPT_DIR/enforce_audio_retention.sh" ]; then
  "$SCRIPT_DIR/enforce_audio_retention.sh" >/dev/null 2>&1 || true
fi

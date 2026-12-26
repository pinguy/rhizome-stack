#!/bin/bash
set -euo pipefail
if [[ $# != 1 ]]; then
  echo "Usage: $0 <input_audio_file>" >&2
  exit 1
fi
components=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
case "${STT_BACKEND:-cohere-transcribe-2.0}" in
  cohere-transcribe-2.0)
    python=${COHERE_PYTHON:-$components/../venvs/cohere/bin/python}
    script=transcribe_cohere.py ;;
  whisper)
    python=${WHISPER_PYTHON:-$components/../venvs/voice/bin/python}
    script=transcribe_faster_whisper.py ;;
  *) echo "Unknown STT_BACKEND: $STT_BACKEND" >&2; exit 2 ;;
esac
wav=$(mktemp --suffix=.wav)
trap 'rm -f "$wav"' EXIT
ffmpeg -loglevel error -y -i "$1" -vn -ar 16000 -ac 1 "$wav"
"$python" "$components/$script" "$wav" "$components/transcript.txt"
if [[ -x "$components/enforce_audio_retention.sh" ]]; then
  "$components/enforce_audio_retention.sh" >/dev/null 2>&1 || true
fi

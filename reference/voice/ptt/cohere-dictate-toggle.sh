#!/usr/bin/env bash
set -euo pipefail
umask 077

# Toggle dictation for focused text input.
# 1st trigger: start mic recording
# 2nd trigger: stop -> local STT -> type into focused input
# --repeat-last: type the most recent successful transcript again
#
# Bound to Pause/Break as a KDE global shortcut; repeat is bound to Scroll Lock.

RUNDIR="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}"
STATE_DIR="$RUNDIR/openclaw-cohere-dictate"
PIDFILE="$STATE_DIR/pw-record.pid"
RAW_WAV="$STATE_DIR/raw.wav"
LOGFILE="$STATE_DIR/last.log"
RUNLOG="$STATE_DIR/run.log"
PROCESSING_LOCK="$STATE_DIR/processing.lock"
PERSISTENT_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/openclaw-cohere-dictate"
LAST_TRANSCRIPT_TXT="$PERSISTENT_STATE_DIR/last-transcript.txt"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
TTS_DIR="$WORKSPACE_DIR/TTS_SST"
BRIDGE_URL="${OPENCLAW_STT_BRIDGE_URL:-http://127.0.0.1:8010/v1/audio/transcriptions}"
BRIDGE_API_KEY="${OPENCLAW_STT_BRIDGE_API_KEY:-local-dev-key}"

mkdir -p "$STATE_DIR" "$PERSISTENT_STATE_DIR"
chmod 700 "$STATE_DIR" "$PERSISTENT_STATE_DIR"

echo "$(date '+%F %T') trigger" >> "$STATE_DIR/hotkey.log"

log() {
  echo "$(date '+%F %T') $*" >> "$RUNLOG"
}

notify() {
  local title="OpenClaw Dictate"
  local msg="$1"
  local body="${2:-}"

  log "notify: $msg ${body}"

  if command -v notify-send >/dev/null 2>&1; then
    if [[ -n "$body" ]]; then
      notify-send "$title" "$msg — $body" || true
    else
      notify-send "$title" "$msg" || true
    fi
  fi
}

is_running() {
  [[ -f "$PIDFILE" ]] || return 1
  local pid
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  [[ -n "$pid" ]] || return 1
  kill -0 "$pid" 2>/dev/null
}

processing_owner_is_alive() {
  [[ -s "$PROCESSING_LOCK" ]] || return 1

  local pid start_ticks current_start_ticks
  read -r pid start_ticks < "$PROCESSING_LOCK" || return 1
  [[ "$pid" =~ ^[0-9]+$ && "$start_ticks" =~ ^[0-9]+$ ]] || return 1
  [[ -r "/proc/$pid/stat" ]] || return 1

  current_start_ticks="$(awk '{print $22}' "/proc/$pid/stat" 2>/dev/null || true)"
  [[ -n "$current_start_ticks" && "$current_start_ticks" == "$start_ticks" ]]
}

paste_text() {
  local text="$1"

  command -v ydotool >/dev/null 2>&1 || command -v wtype >/dev/null 2>&1 || return 1
  printf '%s' "$text" | wl-copy --type 'text/plain;charset=utf-8' 2>/dev/null || return 1
  sleep 0.08
  # Paste exactly once. A successful key dispatch is not an app-level acknowledgement.
  ydotool key 29:1 47:1 47:0 29:0 >/dev/null 2>&1 ||
    wtype -M ctrl -k v -m ctrl >/dev/null 2>&1
}

type_line() {
  [[ -z "$1" ]] ||
    ydotool type -- "$1" >/dev/null 2>&1 ||
    wtype -- "$1" >/dev/null 2>&1 ||
    xdotool type --delay 1 -- "$1" >/dev/null 2>&1
}

insert_text() {
  local text="$1"
  text="${text//$'\r\n'/$'\n'}"
  text="${text//$'\r'/$'\n'}"

  if [[ "$text" != *$'\n'* ]]; then
    type_line "$text" || paste_text "$text"
    return
  fi

  # Clipboard paste preserves paragraphs without generating any Enter key events.
  paste_text "$text" && return 0

  # Never pass multiline text to a typing tool: it can translate LF to bare Enter.
  # Split explicitly so empty lines and a trailing line break are retained.
  while [[ "$text" == *$'\n'* ]]; do
    type_line "${text%%$'\n'*}" || return 1
    ydotool key 42:1 28:1 28:0 42:0 >/dev/null 2>&1 ||
      wtype -M shift -k Return -m shift >/dev/null 2>&1 ||
      xdotool key shift+Return >/dev/null 2>&1 || return 1
    text="${text#*$'\n'}"
  done
  type_line "$text"
}

save_last_transcript() {
  local text="$1"
  local tmp

  tmp="$(mktemp "$PERSISTENT_STATE_DIR/.last-transcript.XXXXXX")"
  printf '%s' "$text" > "$tmp"
  chmod 600 "$tmp"
  mv -f -- "$tmp" "$LAST_TRANSCRIPT_TXT"
  log "last_transcript_saved len=${#text}"
}

repeat_last_transcript() {
  if [[ ! -s "$LAST_TRANSCRIPT_TXT" ]]; then
    notify "Nothing to repeat" "No successful transcript has been saved yet"
    return 0
  fi

  local text
  # The sentinel keeps command substitution from stripping saved line breaks.
  text="$(cat -- "$LAST_TRANSCRIPT_TXT" && printf '.')" || return 1
  text="${text%.}"

  if insert_text "$text"; then
    log "repeat_last_ok len=${#text}"
    notify "Repeated last transcript" "$(printf '%s' "$text" | head -c 120)"
  else
    log "repeat_last_failed len=${#text}"
    notify "Could not repeat transcript" "Focused app may block synthetic typing"
    return 1
  fi
}

save_empty_take() {
  local filtered="$1"
  local history="$STATE_DIR/failed-takes"
  local take previous index
  mkdir -p -- "$history" || return 1
  take="$(mktemp -d -- "$history/take-$(date -u +%Y%m%dT%H%M%S%N)-XXXXXX")" || return 1
  if ! cp -- "$RAW_WAV" "$take/raw.wav" ||
     { [[ -n "$filtered" ]] && ! cp -- "$filtered" "$take/filtered.wav"; }; then
    rm -f -- "$take/raw.wav" "$take/filtered.wav"
    rmdir -- "$take"
    return 1
  fi

  # UTC names sort oldest first. Prune only the files this function creates.
  local attempts=("$history"/take-*)
  for ((index = 0; index < ${#attempts[@]} - 5; index++)); do
    previous="${attempts[index]}"
    if [[ -d "$previous" && ! -L "$previous" ]]; then
      if ! { rm -f -- "$previous/raw.wav" "$previous/filtered.wav" && rmdir -- "$previous"; }; then
        log "failed_take_prune_failed path=$previous"
      fi
    fi
  done
  log "failed_take_saved path=$take"
}

start_recording() {
  if [[ -f "$PROCESSING_LOCK" ]]; then
    notify "Still processing" "Please wait a second"
    return 0
  fi

  rm -f "$RAW_WAV" "$LOGFILE"

  local source
  if ! source="$(pactl get-default-source 2>/dev/null)" || [[ -z "$source" ]]; then
    notify "No selected audio input" "Select an input in desktop sound settings"
    return 1
  fi

  log "capture_source=$source"
  parec --device="$source" --latency-msec=50 --file-format=wav \
    --format=s16le --rate=16000 --channels=1 "$RAW_WAV" >/dev/null 2>"$LOGFILE" &
  echo $! > "$PIDFILE"

  sleep 0.08
  if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    rm -f "$PIDFILE"
    notify "Recording failed" "$(tail -n 2 "$LOGFILE" | tr '\n' ' ' | head -c 220)"
    exit 1
  fi

  notify "Listening…" "Trigger shortcut again to transcribe"
}

stop_and_transcribe() {
  local pid
  pid="$(cat "$PIDFILE")"
  rm -f "$PIDFILE"

  kill "$pid" 2>/dev/null || true
  sleep 0.2

  if [[ ! -s "$RAW_WAV" ]]; then
    notify "No audio captured"
    exit 0
  fi

  local dur="0"
  if command -v ffprobe >/dev/null 2>&1; then
    dur="$(ffprobe -v error -show_entries format=duration -of default=nk=1:nw=1 "$RAW_WAV" 2>/dev/null | cut -d. -f1 || echo 0)"
  fi
  log "audio_duration_sec=$dur"
  if [[ "$dur" -lt 1 ]]; then
    notify "Too short" "Hold hotkey longer, then press again"
    return 0
  fi

  notify "Processing…" "Local speech recognition • CPU"
  # Record both PID and kernel start time. A long transcript can legitimately
  # spend several minutes in transcription or synthetic typing; age alone does
  # not make this lock stale. The start time also guards against PID reuse.
  printf '%s %s\n' "$$" "$(awk '{print $22}' "/proc/$$/stat")" > "$PROCESSING_LOCK"

  (
    set -euo pipefail
    cd "$TTS_DIR"

    local text
    local input="$RAW_WAV"
    local filtered="$STATE_DIR/filtered.wav"
    local submitted_filtered=""
    trap 'rm -f "$filtered" "$PROCESSING_LOCK"' EXIT
    # Keep the legacy marker for post-capture filtering only, not input selection.
    if [[ -f "${XDG_CONFIG_HOME:-$HOME/.config}/openclaw-dictate/prefer-m100" ]] &&
       ffmpeg -nostdin -loglevel error -y -i "$RAW_WAV" -af highpass=f=65:p=2 -c:a pcm_s16le "$filtered" 2>>"$LOGFILE" && [[ -s "$filtered" ]]; then
      input="$filtered"
      submitted_filtered="$filtered"
    fi

    transcribe_input() {
      local bridge_json="$STATE_DIR/bridge-response.json"
      local response backend requested
      log "stt_input=${input##*/}"
      if curl -fsS --connect-timeout 3 --max-time 120 \
           -H "Authorization: Bearer $BRIDGE_API_KEY" \
           -F "file=@$input;type=audio/wav" \
           "$BRIDGE_URL" >"$bridge_json" 2>"$LOGFILE" &&
         response="$(python3 -c 'import json, re, sys
payload = json.load(sys.stdin)
def profile(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value)
backend = payload.get("backend")
requested = payload.get("requested_backend")
if not profile(backend) or not isinstance(payload.get("text"), str):
    sys.exit(1)
print(backend, requested if profile(requested) else "-")
print(payload["text"], end=".")' < "$bridge_json")"; then
        read -r backend requested <<< "${response%%$'\n'*}"
        text="${response#*$'\n'}"
        # Keep the metadata separator even when the transcript is empty.
        text="${text%.}"
        log "stt_backend=bridge:$backend requested=$requested"
        if [[ "$requested" != "-" && "$backend" != "$requested" ]]; then
          notify "Used fallback: $backend" "$requested failed in the speech bridge"
        fi
      else
        log "stt_backend=one_shot:tinyasr"
        notify "Using fallback: tinyasr" "Speech bridge did not return a usable result"
        local output="$STATE_DIR/tinyasr-transcript.txt"
        if ! TINYASR_ROOT="${TINYASR_ROOT:-$WORKSPACE_DIR/models/tinyasr}" python3 "$TTS_DIR/transcribe_tinyasr.py" \
             "$input" "$output" >"$LOGFILE" 2>&1; then
          notify "Transcription failed" "TinyASR could not process this recording"
          return 1
        fi
        text="$(<"$output")"
      fi
    }

    if [[ "$input" == "$filtered" ]]; then
      if ! transcribe_input || [[ -z "${text//[[:space:]]/}" ]]; then
        log "cleaned_audio_retry_raw"
        input="$RAW_WAV"
        transcribe_input || exit 1
      fi
    else
      transcribe_input || exit 1
    fi

    text="$(printf '%s' "$text" | sed -E 's/[[:blank:]]+/ /g; s/^ //; s/ $//')"
    log "transcript_len=${#text}"

    if [[ -z "${text//[[:space:]]/}" ]]; then
      if save_empty_take "$submitted_filtered"; then
        notify "No speech recognised" "Recording kept for troubleshooting"
      else
        notify "No speech recognised" "Could not keep a copy of this recording"
      fi
      exit 0
    fi

    # Save before attempting insertion. If focus is wrong, Scroll Lock can
    # replay the transcript after the intended text field is selected.
    save_last_transcript "$text"

    if insert_text "$text"; then
      log "insert_ok"
      notify "Inserted" "$(echo "$text" | head -c 120)"
    else
      log "insert_failed"
      notify "Transcribed but could not type" "Focused app may block synthetic typing"
      exit 1
    fi
  )
}

# Clear only an orphaned processing lock. Do not use a fixed age threshold:
# typing a large, valid transcript can take longer than two minutes.
if [[ -f "$PROCESSING_LOCK" ]] && ! processing_owner_is_alive; then
  log "clearing_orphaned_processing_lock"
  rm -f "$PROCESSING_LOCK"
fi

if [[ "${1:-}" == "--repeat-last" ]]; then
  repeat_last_transcript
  exit $?
elif [[ $# -gt 0 ]]; then
  notify "Unknown option" "$1"
  exit 2
fi

if is_running; then
  stop_and_transcribe
else
  start_recording
fi

#!/usr/bin/env python3
"""Experimental Moonshine v2 Medium English CPU adapter for the local STT worker."""

from array import array
import json
import os
from pathlib import Path
import subprocess
import sys

from moonshine_voice import ModelArch, Transcriber
from moonshine_voice.errors import MoonshineError

SAMPLE_RATE = 16000
PARAGRAPH_GAP = 1.5
MAX_SECONDS = 300


def transcribe(model, path):
    # Permit the same media inputs as the other workers, without resolving
    # external references. Reject overlong clips rather than dropping the tail.
    with Path(path).open("rb") as source:
        decoded = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "pipe",
             "-threads", "1", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
             "-t", str(MAX_SECONDS + 1), "-f", "f32le", "pipe:1"],
            stdin=source, stdout=subprocess.PIPE, check=True,
        )
    samples = array("f", decoded.stdout)
    if len(samples) > MAX_SECONDS * SAMPLE_RATE:
        raise ValueError(f"Moonshine trial supports clips up to {MAX_SECONDS} seconds")

    parts = []
    previous_end = 0.0
    transcript = model.transcribe_without_streaming(samples, sample_rate=SAMPLE_RATE)
    for line in transcript.lines:
        text = line.text.strip()
        if not text:
            continue
        if parts:
            parts.append("\n\n" if line.start_time - previous_end >= PARAGRAPH_GAP else " ")
        parts.append(text)
        previous_end = line.start_time + line.duration
    return "".join(parts)


def main():
    if sys.argv[1:] != ["--worker"]:
        raise SystemExit("use --worker")
    with Transcriber(
        os.environ["MOONSHINE_MODEL_DIR"], ModelArch.MEDIUM_STREAMING,
        options={"ort_providers": "cpu", "identify_speakers": "false", "log_output_text": "false"},
    ) as model:
        print(json.dumps({"ready": True, "engine": "moonshine-medium"}), flush=True)
        for line in sys.stdin:
            try:
                text = transcribe(model, json.loads(line)["audio_path"])
                result = {"raw_text": text}
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
                    MoonshineError) as error:
                result = {"error": str(error)}
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()

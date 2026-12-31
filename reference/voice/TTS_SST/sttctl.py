#!/usr/bin/env python3
"""Select local STT profiles and run offline batch dictation."""

import argparse
from fcntl import LOCK_EX, flock
import json
from pathlib import Path
import sys

from stt_runtime import (
    FALLBACK, HERE, SELECTION, WORKER_ERRORS, Worker, atomic_text, load_profiles,
    read_selection, selected,
)
from stt_personalisation import read_context_hint

FIXTURES = HERE.parent / "state/tinyasr-quality/fixtures"


def switch(target, profiles):
    SELECTION.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with SELECTION.with_suffix(".lock").open("a") as lock:
        flock(lock, LOCK_EX)
        selection = read_selection()
        previous = selection["active"]
        target = target or selection.get("previous")
        if target not in profiles:
            raise ValueError(f"No registered STT profile named {target!r}")
        if target == previous:
            print(f"Already using {target}")
            return
        with Worker(target, profiles[target]) as worker:
            if not worker.transcribe(FIXTURES / "hold-numbers.wav")["text"]:
                raise RuntimeError(f"{target} produced no text on the speech canary")
            if worker.transcribe(FIXTURES / "hold-silence.wav")["text"]:
                raise RuntimeError(f"{target} produced text on the silence canary")
            if "\n\n" not in worker.transcribe(FIXTURES / "hold-pauses.wav")["text"]:
                raise RuntimeError(f"{target} lost the paragraph break on the pause canary")
        atomic_text(SELECTION, json.dumps({"active": target, "previous": previous}) + "\n")
        print(f"STT: {previous} → {target} (next take; no restart)")


def decode(args, profiles):
    backend = selected()
    source = args.audio.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"No such audio file: {source}")
    context = args.context if args.context is not None else read_context_hint(args.context_file)
    try:
        with Worker(backend, profiles[backend]) as worker:
            result = worker.transcribe(source, context)
    except (KeyError, *WORKER_ERRORS) as error:
        if backend == FALLBACK:
            raise
        print(f"{backend} failed: {error}; retrying with TinyASR", file=sys.stderr)
        backend = FALLBACK
        with Worker(backend, profiles[backend]) as worker:
            result = worker.transcribe(source, context)
    atomic_text(args.output, result["text"] + "\n")
    print(f"Transcribed with {backend}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("status", help="show active, previous and available profiles")
    use = actions.add_parser("use", help="verify and select an installed profile")
    use.add_argument("profile")
    actions.add_parser("rollback", help="switch back to the previous profile")
    batch = actions.add_parser("decode", help="transcribe a local file with the active profile")
    batch.add_argument("audio", type=Path)
    batch.add_argument("--output", type=Path, default=HERE / "transcript.txt")
    context = batch.add_mutually_exclusive_group()
    context.add_argument("--context")
    context.add_argument("--context-file", type=Path)
    args = parser.parse_args()
    try:
        profiles = load_profiles()
        if args.action == "status":
            print(json.dumps({**read_selection(), "fallback": FALLBACK, "available": list(profiles)}, indent=2))
        elif args.action == "decode":
            decode(args, profiles)
        else:
            switch(getattr(args, "profile", None), profiles)
    except (KeyError, *WORKER_ERRORS) as error:
        parser.exit(1, f"STT: {error}\n")


if __name__ == "__main__":
    main()

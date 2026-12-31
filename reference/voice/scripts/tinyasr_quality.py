#!/usr/bin/env python3
"""Score fixed local TinyASR fixtures and optionally evaluate a staged candidate."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state/tinyasr-quality"
FIXTURES = STATE / "fixtures"
sys.path.insert(0, str(ROOT / "TTS_SST"))
from stt_personalisation import DEFAULT_CONFIG, correct_transcript, load_config
from transcribe_tinyasr import TinyASR


def words(text):
    text = text.casefold().replace("’", "'")
    text = re.sub(r"\bhere's\b", "here is", text)
    # Treat the two spellings of the numeric control as equivalent, not 15 and 50.
    text = re.sub(r"\bfifteen\b", "15", text)
    text = re.sub(r"\bfifty\b", "50", text)
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)


def word_errors(reference, actual):
    expected, observed = words(reference), words(actual)
    row = list(range(len(observed) + 1))
    for first in expected:
        next_row = [row[0] + 1]
        for column, second in enumerate(observed, 1):
            next_row.append(min(next_row[-1] + 1, row[column] + 1,
                                row[column - 1] + (first != second)))
        row = next_row
    return row[-1]


def transcribe(pack, references, context=""):
    os.environ["TINYASR_MODEL"] = str(pack)
    start = time.monotonic()
    engine = TinyASR()
    load_seconds = time.monotonic() - start
    results = {}
    try:
        for name in references:
            audio = FIXTURES / name
            if audio.parent != FIXTURES or not name.endswith(".wav"):
                raise ValueError(f"invalid fixture name: {name}")
            start = time.monotonic()
            raw = engine.transcribe(audio, context)
            results[name] = raw, round(time.monotonic() - start, 4)
    finally:
        engine.close()
    return results, round(load_seconds, 4)


def score(references, results, config_path):
    config = load_config(config_path)
    clips = {}
    for name, reference in references.items():
        raw, seconds = results[name]
        text, repairs = correct_transcript(raw, config)
        clips[name] = {
            "reference": reference, "raw": raw, "text": text, "corrections": len(repairs),
            "words": len(words(reference)), "errors": word_errors(reference, text),
            "raw_errors": word_errors(reference, raw), "seconds": seconds,
        }
    return clips


def write_result(path, value):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def compare(references, baseline, alternative, load_seconds):
    regressions = [name for name in references if alternative[name]["errors"] > baseline[name]["errors"]]
    held_out_gain = sum(baseline[name]["errors"] - alternative[name]["errors"]
                        for name in references if name.startswith("hold-"))
    return {"clips": alternative, "load_seconds": load_seconds, "regressions": regressions,
            "held_out_word_error_reduction": held_out_gain,
            "accuracy_screen_pass": not regressions and held_out_gain > 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    candidate = parser.add_mutually_exclusive_group()
    candidate.add_argument("--candidate-model", type=Path)
    candidate.add_argument("--candidate-config", type=Path)
    candidate.add_argument("--candidate-context", type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.environ.setdefault("TINYASR_ROOT", str(args.model.parent))
    os.environ.setdefault("TINYASR_LANGUAGE", "en")
    references = json.loads((FIXTURES / "references.json").read_text(encoding="utf-8"))
    if not references or not any(name.startswith("hold-") for name in references):
        raise ValueError("missing held-out fixtures")
    raw, load = transcribe(args.model, references)
    baseline = score(references, raw, DEFAULT_CONFIG)
    with args.model.open("rb") as stream:
        model_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    result = {"model_sha256": model_hash, "load_seconds": load, "baseline": baseline}
    trials = {}
    if args.candidate_model:
        other, other_load = transcribe(args.candidate_model, references)
        trials["weights"] = compare(references, baseline, score(references, other, DEFAULT_CONFIG), other_load)
    else:
        correction = args.candidate_config or STATE / "candidate-corrections.json"
        context_path = args.candidate_context or STATE / "candidate-context.txt"
        if args.candidate_config or (not args.candidate_context and correction.is_file()):
            trials["corrections"] = compare(references, baseline, score(references, raw, correction), load)
        if args.candidate_context or (not args.candidate_config and context_path.is_file()):
            context = context_path.read_text(encoding="utf-8").strip()
            if not context or len(context) > 500:
                raise ValueError("candidate context must be 1–500 characters")
            other, other_load = transcribe(args.model, references, context)
            trials["context"] = compare(references, baseline, score(references, other, DEFAULT_CONFIG), other_load)
    result["trials"] = trials
    write_result(args.output, result)
    count = sum(clip["words"] for clip in baseline.values())
    errors = sum(clip["errors"] for clip in baseline.values())
    median = statistics.median(clip["seconds"] for clip in baseline.values())
    print(f"TinyASR: {errors}/{count} word errors on {len(baseline)} fixtures; median {median:.3f}s")
    for name, trial in trials.items():
        gain = trial["held_out_word_error_reduction"]
        outcome = "PASS" if trial["accuracy_screen_pass"] else "NO PROMOTION"
        print(f"Candidate {name}: {outcome}; {gain:+d} fewer held-out word errors")
    # A tiny corpus is an early-warning check, not evidence to auto-deploy.
    failed = [name for name in ("hold-silence.wav", "hold-pauses.wav",
                                "hold-numbers.wav", "hold-controls.wav")
              if baseline[name]["errors"]]
    if failed:
        raise SystemExit(f"TinyASR control regression: {', '.join(failed)}")


if __name__ == "__main__":
    main()

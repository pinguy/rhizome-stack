#!/usr/bin/env python3
"""Compare local STT profiles on the same labelled clips without changing the default."""

import argparse
import json
import os
from pathlib import Path
import re
import statistics
import time

from tinyasr_quality import FIXTURES, STATE, word_errors, words, write_result
from stt_personalisation import correct_transcript, load_config
from stt_runtime import Worker, load_profiles, selected


def word_error_counts(reference, actual):
    """Minimum-edit alignment, preferring substitutions over paired insertions/deletions."""
    expected, observed = words(reference), words(actual)
    row = [(column, column, 0, 0) for column in range(len(observed) + 1)]
    for index, first in enumerate(expected, 1):
        next_row = [(index, 0, index, 0)]
        for column, second in enumerate(observed, 1):
            cost, inserted, deleted, substituted = row[column - 1]
            change = int(first != second)
            diagonal = (cost + change, inserted, deleted, substituted + change)
            cost, inserted, deleted, substituted = row[column]
            deletion = (cost + 1, inserted, deleted + 1, substituted)
            cost, inserted, deleted, substituted = next_row[-1]
            insertion = (cost + 1, inserted + 1, deleted, substituted)
            next_row.append(min(diagonal, deletion, insertion))
        row = next_row
    _, inserted, deleted, substituted = row[-1]
    return {"insertions": inserted, "deletions": deleted, "substitutions": substituted}


def load_fixtures(directory):
    directory = directory.resolve()
    reference_path = directory / "references.json"
    references = json.loads(reference_path.read_text(encoding="utf-8"))
    if not isinstance(references, dict) or not references:
        raise ValueError("references.json must map local clip filenames to verbatim transcripts")
    clips = {}
    for name, reference in references.items():
        audio = (directory / name).resolve()
        if (Path(name).name != name or audio.parent != directory
                or audio == reference_path or not audio.is_file()
                or not isinstance(reference, str)):
            raise ValueError(f"invalid labelled clip: {name!r}")
        clips[name] = (audio, reference, len(words(reference)))
    if not any(clip[2] for clip in clips.values()):
        raise ValueError("at least one clip needs a non-empty reference")
    return clips


def cpu_seconds(pid):
    # Sum worker user/system ticks and waited-for child ticks (e.g. FFmpeg).
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
    return sum(map(int, stat[11:15])) / os.sysconf("SC_CLK_TCK")


def peak_worker_rss_kib(pid):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    return None


def controls_for_clip(name, text, errors):
    if name == "hold-silence.wav":
        return {"silence": not text.strip()}
    if name == "hold-pauses.wav":
        return {"pause_words": errors == 0, "paragraph": bool(re.search(r"\n[^\S\n]*\n", text))}
    if name == "hold-numbers.wav":
        return {"numbers_and_negation": errors == 0}
    if name == "hold-controls.wav":
        return {"control_sentence": errors == 0}
    return {}


def evaluate_profile(profile_id, profile, fixtures, candidate):
    clips = {}
    started = time.monotonic()
    with Worker(profile_id, profile) as worker:
        load_seconds = round(time.monotonic() - started, 4)
        initial_cpu = cpu_seconds(worker.pid)
        elapsed = 0.0
        for name, (audio, reference, word_count) in fixtures.items():
            started = time.monotonic()
            result = worker.transcribe(audio)
            duration = time.monotonic() - started
            elapsed += duration
            edits = word_error_counts(reference, result["text"])
            errors = sum(edits.values())
            clip = {
                "words": word_count,
                "raw_errors": word_errors(reference, result["raw_text"]),
                "errors": errors,
                **edits,
                "seconds": round(duration, 4),
                "corrections": len(result["corrections"]),
                "controls": controls_for_clip(name, result["text"], errors),
            }
            if candidate is not None:
                shadow, _ = correct_transcript(
                    result["raw_text"], candidate, collapse_loops=profile.get("collapse_loops", False))
                clip["shadow_errors"] = word_errors(reference, shadow)
            clips[name] = clip
        cpu = cpu_seconds(worker.pid) - initial_cpu
        peak_rss = peak_worker_rss_kib(worker.pid)

    word_count = sum(clip["words"] for clip in clips.values())
    errors = sum(clip["errors"] for clip in clips.values())
    raw_errors = sum(clip["raw_errors"] for clip in clips.values())
    output = {
        "model": str(profile["model"]),
        "load_seconds": load_seconds,
        "median_seconds": round(statistics.median(clip["seconds"] for clip in clips.values()), 4),
        "decode_cpu_core_equivalents": round(cpu / elapsed, 3),
        "peak_worker_rss_kib": peak_rss,
        "words": word_count,
        "raw_errors": raw_errors,
        "errors": errors,
        **{operation: sum(clip[operation] for clip in clips.values())
           for operation in ("insertions", "deletions", "substitutions")},
        "words_on_empty_references": sum(clip["insertions"] for clip in clips.values()
                                         if clip["words"] == 0),
        "raw_wer": round(raw_errors / word_count, 4),
        "wer": round(errors / word_count, 4),
        "clips": clips,
        "failed_controls": [
            control for clip in clips.values() for control, passed in clip["controls"].items() if not passed
        ],
    }
    if candidate is not None:
        shadow_errors = sum(clip["shadow_errors"] for clip in clips.values())
        output["shadow_corrections"] = {
            "errors": shadow_errors,
            "wer": round(shadow_errors / word_count, 4),
            "regressions": [name for name, clip in clips.items() if clip["shadow_errors"] > clip["errors"]],
            "held_out_word_error_reduction": sum(
                clip["errors"] - clip["shadow_errors"]
                for name, clip in clips.items() if name.startswith("hold-")
            ),
        }
    return output


def evaluate(profile_ids, fixtures, output):
    profiles = load_profiles()
    profile_ids = list(dict.fromkeys(profile_ids or [selected()]))
    unknown = [profile_id for profile_id in profile_ids if profile_id not in profiles]
    if unknown:
        raise ValueError(f"unknown STT profile: {', '.join(unknown)}")
    labelled_clips = load_fixtures(fixtures)
    if output.resolve() in {
        (fixtures / "references.json").resolve(), *(clip[0] for clip in labelled_clips.values())
    }:
        raise ValueError("the report cannot overwrite references or fixture audio")
    candidate_path = STATE / "candidate-corrections.json"
    candidate = load_config(candidate_path) if candidate_path.is_file() else None
    results = {
        profile_id: evaluate_profile(profile_id, profiles[profile_id], labelled_clips, candidate)
        for profile_id in profile_ids
    }
    write_result(output, {
        "fixtures": str(fixtures.resolve()),
        "fixture_count": len(labelled_clips),
        "profiles": results,
        "scope": "Labelled clips only; this does not measure everyday speech unless those clips are supplied.",
    })
    for profile_id, result in results.items():
        print(f"{profile_id}: {result['raw_errors']} raw / {result['errors']} final word errors "
              f"on {result['words']} reference words; median {result['median_seconds']:.3f}s")
        if result["failed_controls"]:
            print(f"  controls failed: {', '.join(result['failed_controls'])}")
        if "shadow_corrections" in result:
            trial = result["shadow_corrections"]
            print(f"  shadow corrections: {trial['errors']} errors; "
                  f"{len(trial['regressions'])} clip regressions (not applied)")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles", nargs="*", help="profile IDs; defaults to the active profile")
    parser.add_argument("--fixtures", type=Path, default=FIXTURES,
                        help="directory containing labelled clips and references.json")
    parser.add_argument("--output", type=Path, required=True, help="report path (JSON, no transcripts)")
    parser.add_argument("--check-controls", action="store_true",
                        help="report results and exit nonzero if a labelled control failed")
    args = parser.parse_args()
    try:
        results = evaluate(args.profiles, args.fixtures, args.output)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, f"STT evaluation failed: {error}\n")
    if args.check_controls and any(result["failed_controls"] for result in results.values()):
        parser.exit(1, "STT quality control regression; see comparison report\n")


if __name__ == "__main__":
    main()

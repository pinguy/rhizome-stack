#!/usr/bin/env python3
"""Conservative personal vocabulary and post-ASR repairs for local dictation."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = Path(__file__).with_name("stt_personalisation.json")
MAX_CALLER_CONTEXT_CHARS = 500
MIN_LOOP_CLAUSE_WORDS = 5
LOOP_TRIGGER_REPEATS = 3
_CLAUSE_BOUNDARY = re.compile(r"([^,;.!?]+)([,;.!?]+|$)")
_LEADING_CONNECTORS = {"and", "but", "so", "then", "yeah"}


def load_config(path: str | Path = DEFAULT_CONFIG) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def read_context_hint(
    path: str | Path | None, max_chars: int = MAX_CALLER_CONTEXT_CHARS
) -> str:
    """Read a bounded tail from a caller-supplied dialogue context file."""
    if not path or max_chars <= 0:
        return ""
    context_path = Path(path)
    with context_path.open("rb") as handle:
        handle.seek(0, 2)
        end = handle.tell()
        handle.seek(max(0, end - max(4096, max_chars * 4)))
        tail = handle.read()
    return " ".join(tail.decode("utf-8", errors="ignore").split())[-max_chars:]


def build_hotwords(config: dict[str, Any], caller_context: str = "") -> str:
    """Build a bounded decoder hint; it biases recognition but emits no text itself."""
    terms = [str(item).strip() for item in config.get("hotwords", []) if str(item).strip()]
    base = ", ".join(dict.fromkeys(terms))
    context = " ".join(str(caller_context).split())[:MAX_CALLER_CONTEXT_CHARS]
    return f"{base}. Recent context: {context}" if context else base


def _normalise_loop_clause(clause: str) -> tuple[str, ...]:
    words = tuple(re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", clause.lower()))
    if words and words[0] in _LEADING_CONNECTORS:
        words = words[1:]
    return words


def collapse_repetition_loops(
    text: str,
    min_words: int = MIN_LOOP_CLAUSE_WORDS,
    trigger_repeats: int = LOOP_TRIGGER_REPEATS,
) -> tuple[str, int]:
    """Collapse only obvious Whisper loops of 3+ identical long clauses.

    Two repeats are preserved because they may be intentional speech. Short
    emphatic repetitions such as "no, no, no" are also left untouched.
    """
    units = [(match.group(1), match.group(2)) for match in _CLAUSE_BOUNDARY.finditer(text)]
    if len(units) < trigger_repeats:
        return text, 0

    output: list[str] = []
    removed = 0
    index = 0
    while index < len(units):
        clause, separator = units[index]
        normalised = _normalise_loop_clause(clause)
        end = index + 1
        if len(normalised) >= min_words:
            while end < len(units) and _normalise_loop_clause(units[end][0]) == normalised:
                end += 1

        if end - index >= trigger_repeats:
            output.append(clause + units[end - 1][1])
            removed += end - index - 1
            index = end
            continue

        output.append(clause + separator)
        index += 1

    return "".join(output), removed


def correct_transcript(
    text: str, config: dict[str, Any], *, collapse_loops: bool = True
) -> tuple[str, list[dict[str, Any]]]:
    """Apply only explicit, auditable recognition repairs; never stylistic rewriting."""
    corrected = text
    applied: list[dict[str, Any]] = []
    for rule in config.get("corrections", []):
        contexts = [str(item) for item in rule.get("context_any", [])]
        if contexts and not any(re.search(item, corrected, re.IGNORECASE) for item in contexts):
            continue
        pattern = str(rule["pattern"])
        replacement = str(rule["replacement"])
        corrected, count = re.subn(pattern, replacement, corrected)
        if count:
            applied.append(
                {
                    "pattern": pattern,
                    "replacement": replacement,
                    "count": count,
                    "reason": str(rule.get("reason", "Configured recognition repair")),
                }
            )
    if not collapse_loops:
        return corrected, applied
    corrected, removed_repeats = collapse_repetition_loops(corrected)
    if removed_repeats:
        applied.append(
            {
                "pattern": "<three-or-more-identical-long-clauses>",
                "replacement": "<single-clause>",
                "count": removed_repeats,
                "reason": "Collapsed a high-confidence Whisper repetition loop",
            }
        )
    return corrected, applied

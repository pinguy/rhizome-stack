"""Shared, local STT selection and JSON-lines worker contract."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from select import select
from signal import SIGKILL

from stt_personalisation import correct_transcript, load_config

HERE = Path(__file__).resolve().parent
REGISTRY = HERE / "stt_profiles.json"
SELECTION = HERE.parent / "state/stt/selection.json"
DEFAULT = "parakeet"
FALLBACK = "tinyasr"
WORKER_ERRORS = (OSError, ValueError, RuntimeError)


def load_profiles():
    profiles = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for name, profile in profiles.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
            raise ValueError(f"Invalid STT profile ID: {name}")
        if not Path(profile["python"]).is_absolute() or not Path(profile["model"]).is_absolute():
            raise ValueError(f"Python and model paths must be absolute in {name}")
    if FALLBACK not in profiles:
        raise ValueError(f"STT registry is missing fallback {FALLBACK}")
    return profiles


def read_selection():
    try:
        return json.loads(SELECTION.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"active": DEFAULT, "previous": FALLBACK}


def selected():
    return read_selection()["active"]


def atomic_text(path, text):
    """Publish a complete private file (selection state or batch transcript)."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Worker:
    def __init__(self, profile_id, profile):
        self.profile_id = profile_id
        self.profile = profile
        self.pending = b""
        if not Path(profile["model"]).is_file():
            raise FileNotFoundError(f"Model file missing for {profile_id}: {profile['model']}")
        self.process = subprocess.Popen(
            [profile["python"], str(HERE / profile["worker"]), "--worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
            env={**os.environ, **profile.get("env", {})},
            start_new_session=True,
        )
        try:
            if self._read(25).get("ready") is not True:
                raise RuntimeError(f"{profile_id} did not become ready")
        except BaseException:
            self.close()
            raise

    @property
    def pid(self):
        return self.process.pid

    @property
    def running(self):
        return self.process.poll() is None

    def _read(self, timeout):
        deadline = time.monotonic() + timeout
        descriptor = self.process.stdout.fileno()
        while b"\n" not in self.pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select([descriptor], [], [], remaining)[0]:
                raise TimeoutError(f"{self.profile_id} worker timed out")
            chunk = os.read(descriptor, 65536)
            if not chunk:
                raise RuntimeError(f"{self.profile_id} worker exited without a reply")
            self.pending += chunk
        line, self.pending = self.pending.split(b"\n", 1)
        response = json.loads(line)
        if not isinstance(response, dict):
            raise ValueError(f"{self.profile_id} returned an invalid reply")
        return response

    def transcribe(self, audio, context=""):
        request = json.dumps({"audio_path": str(audio), "context": context[:500]}) + "\n"
        self.process.stdin.write(request.encode("utf-8"))
        response = self._read(85)
        if "error" in response:
            raise RuntimeError(response["error"])
        raw = response.get("raw_text", response.get("text"))
        if not isinstance(raw, str):
            raise ValueError(f"{self.profile_id} did not return transcript text")
        raw = raw.strip()
        text, corrections = correct_transcript(
            raw, load_config(), collapse_loops=self.profile.get("collapse_loops", False)
        )
        return {"text": text, "raw_text": raw, "corrections": corrections}

    def close(self):
        try:
            # Include an ffmpeg child if a timed-out worker is still decoding.
            os.killpg(self.pid, SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

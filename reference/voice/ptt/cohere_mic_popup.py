#!/usr/bin/env python3
"""Small local mic window backed by the existing OpenClaw STT bridge."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

BRIDGE_URL = os.environ.get(
    "OPENCLAW_STT_BRIDGE_URL", "http://127.0.0.1:8010/v1/audio/transcriptions"
)
BRIDGE_API_KEY = os.environ.get("OPENCLAW_STT_BRIDGE_API_KEY", "local-dev-key")
STATE_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache") / "openclaw-cohere-popup"
AUDIO_PATH = STATE_DIR / "speech.wav"


class LocalMicPopup:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.recorder: subprocess.Popen[bytes] | None = None
        self.busy = False

        root.title("Rhizome — Local Mic")
        root.geometry("680x360")
        root.minsize(560, 300)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)

        self.status = tk.StringVar(value="Ready — press Start Listening and speak normally.")
        ttk.Label(frame, textvariable=self.status, font=("Sans", 13, "bold")).pack(anchor="w")
        ttk.Label(
            frame,
            text="Your wording, slang and profanity are preserved. Nothing is sent to the cloud.",
        ).pack(anchor="w", pady=(4, 12))

        self.text = tk.Text(frame, wrap="word", height=9, font=("Sans", 12))
        self.text.pack(fill="both", expand=True)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        self.start_button = ttk.Button(buttons, text="Start Listening", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            buttons, text="Stop & Transcribe", command=self.stop, state="disabled"
        )
        self.stop_button.pack(side="left", padx=8)
        ttk.Button(buttons, text="Copy", command=self.copy_text).pack(side="left")
        ttk.Button(buttons, text="Clear", command=lambda: self.text.delete("1.0", "end")).pack(
            side="left", padx=8
        )
        ttk.Button(buttons, text="Close", command=self.close).pack(side="right")

    def set_status(self, text: str) -> None:
        self.status.set(text)

    def start(self) -> None:
        if self.recorder is not None or self.busy:
            return
        STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        AUDIO_PATH.unlink(missing_ok=True)
        source = ""
        try:
            result = subprocess.run(
                ["pactl", "info"], check=False, capture_output=True, text=True, timeout=3
            )
            for line in result.stdout.splitlines():
                if line.startswith("Default Source: "):
                    source = line.split(": ", 1)[1].strip()
                    break
        except (OSError, subprocess.SubprocessError):
            pass

        command = ["pw-record"]
        if source:
            command.extend(["--target", source])
        command.extend(["--format", "s16", "--rate", "16000", "--channels", "1", str(AUDIO_PATH)])
        try:
            self.recorder = subprocess.Popen(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except OSError as exc:
            self.recorder = None
            messagebox.showerror("Recording failed", str(exc), parent=self.root)
            return

        self.set_status("Listening… speak normally, then press Stop & Transcribe.")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")

    def stop(self) -> None:
        if self.recorder is None or self.busy:
            return
        recorder, self.recorder = self.recorder, None
        recorder.terminate()
        try:
            recorder.wait(timeout=3)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait(timeout=2)

        self.busy = True
        self.stop_button.configure(state="disabled")
        self.set_status("Transcribing locally…")
        threading.Thread(target=self._transcribe, daemon=True).start()

    def _transcribe(self) -> None:
        try:
            if not AUDIO_PATH.exists() or AUDIO_PATH.stat().st_size < 1000:
                raise RuntimeError("No usable audio was captured.")
            result = subprocess.run(
                [
                    "curl",
                    "-fsS",
                    "--connect-timeout",
                    "3",
                    "--max-time",
                    "120",
                    "-H",
                    f"Authorization: Bearer {BRIDGE_API_KEY}",
                    "-F",
                    f"file=@{AUDIO_PATH};type=audio/wav",
                    BRIDGE_URL,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(result.stdout)
            text = payload["text"].strip()
            if not text:
                raise RuntimeError("No speech recognised.")
            self.root.after(0, self._show_result, text, float(payload.get("duration_seconds", 0)))
        except Exception as exc:
            self.root.after(0, self._show_error, str(exc))

    def _show_result(self, text: str, seconds: float) -> None:
        self.busy = False
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.copy_text()
        self.set_status(f"Done in {seconds:.1f}s — transcript copied to clipboard.")
        self.start_button.configure(state="normal")
        self.root.bell()

    def _show_error(self, error: str) -> None:
        self.busy = False
        self.set_status("Transcription failed.")
        self.start_button.configure(state="normal")
        messagebox.showerror("Local transcription failed", error, parent=self.root)

    def copy_text(self) -> None:
        text = self.text.get("1.0", "end-1c")
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()

    def close(self) -> None:
        if self.recorder is not None:
            self.recorder.terminate()
            try:
                self.recorder.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.recorder.kill()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    LocalMicPopup(root)
    root.mainloop()


if __name__ == "__main__":
    main()

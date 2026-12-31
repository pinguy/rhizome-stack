#!/usr/bin/env python3
"""Trigger repeat-last dictation from Scroll Lock outside KGlobalAccel.

KWin registers Scroll Lock in KGlobalAccel but does not dispatch it on this
machine. This monitor reads the already-present keyboard event streams without
grabbing them and ignores every event except an initial KEY_SCROLLLOCK press.
"""

from __future__ import annotations

import os
from pathlib import Path
import selectors
import shlex
import struct
import subprocess
import time


EV_KEY = 0x01
KEY_SCROLLLOCK = 70
KEY_PRESS = 1
INPUT_EVENT = struct.Struct("@llHHi")
DEVICE_NAMES = {
    "K87 BW Gaming Keyboard",
    "keyd virtual keyboard",
    "ydotoold virtual device",  # Included so the path can be safely canary-tested.
}
DEFAULT_COMMAND = [
    str(Path(__file__).with_name("cohere-dictate-toggle.sh")),
    "--repeat-last",
]


def device_name(path: Path) -> str:
    try:
        return (Path("/sys/class/input") / path.name / "device/name").read_text().strip()
    except OSError:
        return ""


def command() -> list[str]:
    override = os.environ.get("OPENCLAW_REPEAT_COMMAND", "").strip()
    return shlex.split(override) if override else DEFAULT_COMMAND


def main() -> int:
    selector = selectors.DefaultSelector()
    devices: dict[str, tuple[object, bytearray, str]] = {}
    last_scan = 0.0
    last_trigger = 0.0

    def scan() -> None:
        for path in sorted(Path("/dev/input").glob("event*")):
            key = str(path)
            if key in devices:
                continue
            name = device_name(path)
            if name not in DEVICE_NAMES:
                continue
            try:
                handle = path.open("rb", buffering=0)
                os.set_blocking(handle.fileno(), False)
                selector.register(handle, selectors.EVENT_READ, key)
                devices[key] = (handle, bytearray(), name)
                print(f"monitoring {path} ({name})", flush=True)
            except OSError as exc:
                print(f"cannot open {path} ({name}): {exc}", flush=True)

    def close_device(key: str) -> None:
        item = devices.pop(key, None)
        if item is None:
            return
        handle, _, name = item
        try:
            selector.unregister(handle)
        except Exception:
            pass
        try:
            handle.close()
        except OSError:
            pass
        print(f"device closed {key} ({name}); will rescan", flush=True)

    print("Scroll Lock repeat monitor starting", flush=True)
    while True:
        now = time.monotonic()
        if now - last_scan >= 5.0:
            scan()
            last_scan = now

        for selected, _ in selector.select(timeout=1.0):
            key = selected.data
            item = devices.get(key)
            if item is None:
                continue
            handle, buffer, name = item
            try:
                chunk = os.read(handle.fileno(), INPUT_EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                close_device(key)
                continue
            if not chunk:
                close_device(key)
                continue

            buffer.extend(chunk)
            while len(buffer) >= INPUT_EVENT.size:
                raw = bytes(buffer[: INPUT_EVENT.size])
                del buffer[: INPUT_EVENT.size]
                _, _, event_type, code, value = INPUT_EVENT.unpack(raw)
                if event_type != EV_KEY or code != KEY_SCROLLLOCK or value != KEY_PRESS:
                    continue

                now = time.monotonic()
                if now - last_trigger < 0.35:
                    continue
                last_trigger = now
                cmd = command()
                print(f"Scroll Lock detected from {name}; launching repeat action", flush=True)
                subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )


if __name__ == "__main__":
    raise SystemExit(main())

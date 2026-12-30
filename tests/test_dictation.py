"""Exercise the shipped replay command without a desktop or real keystrokes."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "components/cohere-dictate.sh"

DISPATCH = """\
import json
import os
import sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
backend = os.environ["TEST_BACKEND"]
if name == "notify-send":
    sys.exit(0)
if name == "wl-copy":
    if backend != "paste":
        sys.exit(1)
    args = [sys.stdin.read()]
elif name != ("ydotool" if backend == "paste" else backend):
    sys.exit(1)
with open(os.environ["TEST_EVENTS"], "a") as log:
    print(json.dumps([name, *args]), file=log)
"""


class DictationTests(unittest.TestCase):
    def replay(self, backend):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for name in ("notify-send", "wl-copy", "ydotool", "wtype", "xdotool"):
                command = bin_dir / name
                command.write_text(f"#!{sys.executable}\n{DISPATCH}")
                command.chmod(0o700)
            saved = root / "state/rhizome-cohere-dictate/last-transcript.txt"
            saved.parent.mkdir(parents=True)
            saved.write_bytes(b"-First\r\n\r\nSecond\r")
            events = root / "events.jsonl"
            env = os.environ | {
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "XDG_RUNTIME_DIR": str(root / "run"),
                "XDG_STATE_HOME": str(root / "state"),
                "TEST_BACKEND": backend,
                "TEST_EVENTS": str(events),
            }
            subprocess.run(["bash", str(SCRIPT), "--repeat-last"], env=env,
                           check=True, timeout=10)
            return [json.loads(line) for line in events.read_text().splitlines()]

    def test_multiline_uses_one_paste_and_no_typing(self):
        self.assertEqual(self.replay("paste"), [
            ["wl-copy", "-First\n\nSecond\n"],
            ["ydotool", "key", "29:1", "47:1", "47:0", "29:0"],
        ])

    def test_keyboard_fallback_uses_only_modified_return(self):
        backends = {
            "ydotool": (["type", "--"], ["key", "42:1", "28:1", "28:0", "42:0"]),
            "wtype": (["--"], ["-M", "shift", "-k", "Return", "-m", "shift"]),
            "xdotool": (["type", "--delay", "1", "--"], ["key", "shift+Return"]),
        }
        for name, (type_args, break_args) in backends.items():
            with self.subTest(backend=name):
                newline = [name, *break_args]
                self.assertEqual(self.replay(name), [
                    [name, *type_args, "-First"], newline, newline,
                    [name, *type_args, "Second"], newline,
                ])


if __name__ == "__main__":
    unittest.main()

"""Portable Lifeboat source boundaries."""

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    lifeboat = ROOT / "components/lifeboat"
    for required in (
        lifeboat / "README.md",
        lifeboat / "config.example.toml",
        lifeboat / "src/rhizome_lifeboat/checkpoint.py",
        lifeboat / "src/rhizome_lifeboat/recovery.py",
        lifeboat / "src/rhizome_lifeboat/retention.py",
    ):
        check(required.is_file(), f"missing companion source: {required.relative_to(ROOT)}")

    shipped = "\n".join(
        path.read_text(errors="replace")
        for path in lifeboat.rglob("*")
        if (path.is_file()
            and "__pycache__" not in path.parts
            and "node_modules" not in path.parts
            and path.suffix != ".pyc"
            and path.stat().st_size < 5 * 1024 * 1024)
    ).casefold()
    for forbidden in (
        "/home/" + "ping" + "uy",
        "an" + "toni nor" + "man",
        "gpu-" + "105de105",
        "gpu-" + "00e5dba8",
    ):
        check(forbidden not in shipped, f"reference-machine value leaked: {forbidden}")

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(lifeboat / "tests")],
        cwd=ROOT,
        env={**__import__("os").environ, "PYTHONPATH": str(lifeboat / "src")},
        capture_output=True,
        text=True,
        timeout=180,
    )
    check(result.returncode == 0, result.stdout + result.stderr)
    print("PASS Lifeboat portable source boundaries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

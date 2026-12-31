"""Security boundary for UCS executable outcome verifiers.

Executable verification is deliberately opt-in.  A plain dictionary can come
from JSON, retrieved text or model output and therefore cannot authorise code
execution.  A trusted host must wrap the verifier configuration with
``trusted_verifier_config``.  Commands then run in a Bubblewrap namespace with
no network, no inherited environment, bounded resources and only the Python
runtime plus the disposable work directory mounted.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Mapping, Sequence


class TrustedVerifierConfig(dict):
    """Marker created by a trusted in-process host, never by JSON loading."""


def trusted_verifier_config(config: Mapping[str, Any]) -> TrustedVerifierConfig:
    """Return an explicitly authorised copy of one RLVR configuration."""
    if not isinstance(config, Mapping):
        raise TypeError("trusted verifier configuration must be a mapping")
    return TrustedVerifierConfig(dict(config))


@dataclass(frozen=True)
class SandboxLimits:
    """Resource ceilings applied to Bubblewrap and its descendants."""

    memory_bytes: int = 1_073_741_824
    file_bytes: int = 16_777_216
    processes: int = 32
    open_files: int = 64


class SandboxUnavailable(RuntimeError):
    """Raised when the required local isolation boundary is unavailable."""


def _current_user_processes() -> int:
    return sum(
        1
        for entry in Path("/proc").iterdir()
        if entry.name.isdigit()
        and _owned_by_current_user(entry)
    )


def _owned_by_current_user(path: Path) -> bool:
    try:
        return path.stat().st_uid == os.getuid()
    except OSError:
        return False


def _runtime_mounts() -> list[str]:
    mounts = ["--ro-bind", "/usr", "/usr"]
    for name in ("bin", "lib", "lib64"):
        path = Path("/") / name
        if path.is_symlink():
            mounts.extend(["--symlink", os.readlink(path), str(path)])
        elif path.is_dir():
            mounts.extend(["--ro-bind", str(path), str(path)])
    prefix = Path(sys.prefix).resolve()
    if prefix != Path("/usr") and prefix.exists():
        mounts.extend(["--ro-bind", str(prefix), str(prefix)])
    return mounts


def run_sandboxed(
    argv: Sequence[str],
    *,
    workdir: Path,
    timeout: float,
    explicit_env: Mapping[str, str] | None = None,
    limits: SandboxLimits | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a trusted verifier command around untrusted candidate material.

    The command configuration is trusted, but candidate code is not.  The
    sandbox exposes ``/usr``, the active virtual environment (read-only) and
    ``/work`` (read-write).  It deliberately exposes neither the caller's home
    nor its credentials and creates a fresh network namespace with no devices
    capable of reaching the host network.
    """
    if not argv or not all(isinstance(item, str) and item for item in argv):
        raise ValueError("sandbox command must be a non-empty string sequence")
    root = workdir.resolve()
    if not root.is_dir():
        raise ValueError("sandbox work directory does not exist")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise SandboxUnavailable("bubblewrap is required for executable verification")

    safe_env = {
        "PATH": f"{Path(sys.prefix) / 'bin'}:/usr/bin:/bin",
        "HOME": "/nonexistent",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for key, value in dict(explicit_env or {}).items():
        key = str(key)
        if not key or "=" in key or "\x00" in key or "\x00" in str(value):
            raise ValueError(f"invalid sandbox environment key: {key!r}")
        safe_env[key] = str(value)

    command = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        *_runtime_mounts(),
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",
        "--bind", str(root), "/work",
        "--chdir", "/work",
        "--cap-drop", "ALL",
    ]
    for key, value in safe_env.items():
        command.extend(["--setenv", key, value])

    active_limits = limits or SandboxLimits()
    cpu_seconds = max(1, int(math.ceil(timeout)) + 1)
    process_ceiling = _current_user_processes() + active_limits.processes
    command.extend([
        "/usr/bin/prlimit",
        f"--as={active_limits.memory_bytes}",
        f"--fsize={active_limits.file_bytes}",
        f"--nproc={process_ceiling}",
        f"--nofile={active_limits.open_files}",
        "--core=0",
        f"--cpu={cpu_seconds}",
        "--",
    ])
    command.extend(argv)
    return subprocess.run(
        command,
        cwd=root,
        env={},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )

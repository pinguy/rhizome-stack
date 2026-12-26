#!/usr/bin/env python3
"""Install Rhizome Stack without importing state from the reference machine."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from file_utils import atomic_write_text


PROJECT = Path(__file__).resolve().parents[1]
VERSIONS = json.loads((PROJECT / "manifests/versions.json").read_text())
HOME = Path.home()
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "rhizome-stack"
STACK_ROOT = Path(os.environ.get("RHIZOME_STACK_ROOT", HOME / ".local/share/rhizome-stack")).expanduser()
UNIT_DIR = HOME / ".config/systemd/user"
OPENCLAW_HOME = HOME / ".openclaw"
RUNTIME_PYTHON = sys.executable


class InstallError(RuntimeError):
    pass


def read_os_release() -> dict[str, str]:
    values: dict[str, str] = {}
    path = Path("/etc/os-release")
    if not path.is_file():
        return values
    for raw in path.read_text().splitlines():
        if "=" not in raw or raw.lstrip().startswith("#"):
            continue
        key, value = raw.split("=", 1)
        values[key] = value.strip().strip('"')
    return values


def is_wsl() -> bool:
    if os.environ.get("WSL_INTEROP") or os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower()
    except OSError:
        return False


def distro_family(info: dict[str, str]) -> str:
    names = {info.get("ID", ""), *info.get("ID_LIKE", "").split()}
    if names & {"arch", "cachyos", "manjaro"}:
        return "arch"
    if names & {"debian", "ubuntu", "linuxmint", "pop"}:
        return "debian"
    raise InstallError(
        f"unsupported distribution {info.get('PRETTY_NAME', 'unknown')!r}; "
        "supported families are Arch/CachyOS and Debian/Ubuntu"
    )


def command_text(command: list[str]) -> str:
    return " ".join(shlex_quote(part) for part in command)


def shlex_quote(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", value):
        return value
    return "'" + value.replace("'", "'\"'\"'") + "'"


class Runner:
    def __init__(self, dry_run: bool):
        self.dry_run = dry_run

    def run(self, command: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str] | None:
        print("+", command_text(command))
        if self.dry_run:
            return None
        return subprocess.run(command, text=True, check=check)

    def write(self, path: Path, content: str, mode: int = 0o644) -> None:
        print(f"+ write {path} mode={mode:o}")
        if self.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_text() == content:
            path.chmod(mode)
            return
        if path.exists():
            backup = path.with_name(path.name + ".before-rhizome-stack")
            if not backup.exists():
                shutil.copy2(path, backup)
                print(f"  backup: {backup}")
        # Create privately and exclusively: a predictable .tmp can be a symlink,
        # and writing before chmod briefly exposes newly generated credentials.
        atomic_write_text(path, content, mode)

    def copy_tree(self, source: Path, destination: Path) -> None:
        print(f"+ seed {destination} from {source}")
        if self.dry_run:
            return
        destination.mkdir(parents=True, exist_ok=True)
        for source_path in sorted(source.rglob("*")):
            if not source_path.is_file():
                continue
            relative = source_path.relative_to(source)
            target = destination / relative
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, target)

    def deploy_tree(self, source: Path, destination: Path) -> None:
        """Refresh shipped code; seed-only copying is reserved for user content."""
        for source_path in sorted(source.rglob("*")):
            if (not source_path.is_file()
                    or "__pycache__" in source_path.parts
                    or "node_modules" in source_path.parts
                    or source_path.suffix == ".pyc"):
                continue
            target = destination / source_path.relative_to(source)
            if target == source_path:
                continue
            self.write(target, source_path.read_text(), source_path.stat().st_mode & 0o777)


def require_preflight(target: str) -> str:
    if platform.machine() not in {"x86_64", "amd64"}:
        raise InstallError("the first release supports x86-64 only")
    wsl = is_wsl()
    if target == "wsl" and not wsl:
        raise InstallError("install-wsl.sh must run inside WSL2")
    if target == "linux" and wsl:
        raise InstallError("WSL detected; use install-wsl.sh")
    if target == "wsl" and Path("/proc/1/comm").read_text().strip() != "systemd":
        raise InstallError(
            "WSL systemd is not enabled. Add '[boot]\\nsystemd=true' to "
            "/etc/wsl.conf, run 'wsl --shutdown' from Windows, then retry."
        )
    return distro_family(read_os_release())


def package_command(family: str, *, voice: bool, jupyter: bool, creative: bool,
                    gpu_unlock: bool = False) -> list[str]:
    common_arch = [
        "base-devel", "curl", "git", "jq", "nodejs", "npm", "python", "python-pip",
        "python-virtualenv", "rsync", "sqlite", "patch", "xz", "zstd",
    ]
    common_debian = [
        "build-essential", "ca-certificates", "curl", "git", "jq", "nodejs", "npm",
        "python3", "python3-pip", "python3-venv", "rsync", "sqlite3", "patch", "xz-utils", "zstd",
    ]
    if voice or creative:
        common_arch.append("ffmpeg")
        common_debian.append("ffmpeg")
    if jupyter:
        common_arch.append("podman")
        common_debian.append("podman")
    if gpu_unlock:
        common_arch.append("dkms")
        common_debian.extend(["dkms", "debhelper", "devscripts"])
    if family == "arch":
        return ["sudo", "pacman", "-S", "--needed", *common_arch]
    return ["sudo", "apt-get", "install", "-y", *common_debian]


def install_ollama(runner: Runner, family: str) -> None:
    """Install Ollama only when explicitly requested and missing."""
    if shutil.which("ollama"):
        print("+ preserve existing Ollama installation (no package or service changes)")
        return

    if family == "arch":
        packages = ["ollama"]
        # Arch ships the NVIDIA runtime separately from its base Ollama package.
        if shutil.which("nvidia-smi"):
            packages.append("ollama-cuda")
        runner.run(["sudo", "pacman", "-S", "--needed", *packages])
    elif family == "debian":
        url = "https://ollama.com/install.sh"
        print(f"+ fetch and execute official Ollama installer from {url}")
        if not runner.dry_run:
            # Download completely over HTTPS before executing; never pipe a
            # partial download into a privileged shell.
            with urllib.request.urlopen(url, timeout=30) as response:
                script = response.read(256 * 1024 + 1)
            if not script or len(script) > 256 * 1024:
                raise InstallError("Ollama installer download was empty or too large")
            with tempfile.TemporaryDirectory(prefix="rhizome-ollama-") as temp:
                path = Path(temp) / "install.sh"
                path.write_bytes(script)
                runner.run(["sh", str(path)])
    else:
        raise InstallError(f"unsupported Ollama installation family: {family}")

    if not runner.dry_run and not shutil.which("ollama"):
        raise InstallError("Ollama installer finished but the ollama command is missing")
    # Only manage the service when this invocation installed Ollama.
    runner.run(["sudo", "systemctl", "enable", "--now", "ollama"])


def render_unit(name: str, stack_root: Path) -> str:
    template = (PROJECT / "systemd" / name).read_text()
    return (template.replace("@@STACK_ROOT@@", str(stack_root)).replace("@@HOME@@", str(HOME))
            .replace(str(HOME / ".config/rhizome-stack/stack.env"), str(CONFIG_DIR / "stack.env")))


def set_env_values(content: str, updates: dict[str, str]) -> str:
    lines = []
    pending = dict(updates)
    for line in content.splitlines():
        key = line.partition("=")[0]
        if key in updates:
            line = f"{key}={shlex.quote(updates[key])}"
            pending.pop(key, None)
        lines.append(line)
    lines.extend(f"{key}={shlex.quote(value)}" for key, value in pending.items())
    return "\n".join(lines) + "\n"


def populate_secrets(content: str) -> str:
    values = parse_env(content)
    updates = {}
    for key in ("OPENCLAW_GATEWAY_TOKEN", "WEBUI_SECRET_KEY", "RHIZOME_ADAPTER_TOKEN", "JUPYTER_TOKEN"):
        if not values.get(key) or (key == "RHIZOME_ADAPTER_TOKEN" and values[key] == "local-adapter"):
            updates[key] = secrets.token_urlsafe(48)
    token = updates.get("RHIZOME_ADAPTER_TOKEN", values.get("RHIZOME_ADAPTER_TOKEN", ""))
    # Open WebUI uses aligned semicolon-separated URL/key lists. Change only
    # this stack's loopback adapter slot, preserving other provider credentials.
    urls = values.get("OPENAI_API_BASE_URLS", "").split(";")
    keys = values.get("OPENAI_API_KEYS", "").split(";")
    port = values.get("OPENCLAW_WEBUI_ADAPTER_PORT", values.get("ADAPTER_PORT", "18888"))
    for index, url in enumerate(urls):
        if url.rstrip("/") in {f"http://127.0.0.1:{port}/v1", f"http://localhost:{port}/v1"}:
            while len(keys) <= index:
                keys.append("")
            keys[index] = token
            updates["OPENAI_API_KEYS"] = ";".join(keys)
    return set_env_values(content, updates)


def jupyter_settings(content: str) -> str:
    token = parse_env(content)["JUPYTER_TOKEN"]
    updates = {}
    for prefix in ("CODE_EXECUTION", "CODE_INTERPRETER"):
        updates.update({f"{prefix}_ENGINE": "jupyter",
                        f"{prefix}_JUPYTER_URL": "http://127.0.0.1:8889",
                        f"{prefix}_JUPYTER_AUTH": "token",
                        f"{prefix}_JUPYTER_AUTH_TOKEN": token})
    return set_env_values(content, updates)


def render_env(existing: str | None = None) -> str:
    if existing:
        return populate_secrets(existing)
    sample = (PROJECT / "config/stack.env.example").read_text()
    sample = sample.replace("%h/.local/share/rhizome-stack", str(STACK_ROOT)).replace("%h", str(HOME))
    return populate_secrets(sample)


def parse_env(content: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in content.splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        try:
            parsed = shlex.split(value)
        except ValueError as exc:
            raise InstallError(f"invalid quoting in stack.env setting {key}") from exc
        values[key] = " ".join(parsed)
    return values


def render_openclaw(env: dict[str, str], *, with_strata: bool = False) -> str:
    content = (PROJECT / "config/openclaw.template.json").read_text()
    replacements = {
        "${STACK_ROOT}": str(STACK_ROOT),
        "${DEFAULT_OLLAMA_MODEL}": env.get("DEFAULT_OLLAMA_MODEL", "qwen3:8b"),
        "${OPENCLAW_GATEWAY_TOKEN}": env["OPENCLAW_GATEWAY_TOKEN"],
    }
    for needle, value in replacements.items():
        # Placeholders live inside JSON strings; shell quoting has already
        # been removed by parse_env. Preserve quotes and backslashes as data.
        content = content.replace(needle, json.dumps(value)[1:-1])
    config = json.loads(content)
    if with_strata:
        providers = config.setdefault("models", {}).setdefault("providers", {})
        common = {
            "api": "openai-completions",
            "apiKey": "strata-local-loopback",
            "timeoutSeconds": 3500,
        }
        models = (
            ("strata", "http://127.0.0.1:47831/v1", "gyro-gyro-m", "Qwen3.8-Flash-Next Gyro-M (Strata, local)"),
            ("strata-s", "http://127.0.0.1:47832/v1", "gyro-gyro-s", "Qwen3.8-Flash-Next Gyro-S (Strata, local fast)"),
        )
        for provider, base_url, model_id, name in models:
            providers[provider] = {**common, "baseUrl": base_url, "models": [{
                "id": model_id, "name": name, "reasoning": True,
                "input": ["text", "image"], "cost": {"input": 0, "output": 0,
                    "cacheRead": 0, "cacheWrite": 0},
                "contextWindow": 131072, "contextTokens": 114688, "maxTokens": 16384,
                "compat": {"supportsStore": False, "supportsDeveloperRole": False,
                    "supportsReasoningEffort": True, "supportsUsageInStreaming": True,
                    "supportsStrictMode": False, "maxTokensField": "max_tokens"},
            }]}
        primary = config["agents"]["defaults"]["model"]["primary"]
        main_agent = next(agent for agent in config["agents"]["list"]
                          if agent.get("id") == "main")
        main_agent["model"] = {
            "primary": primary,
            "fallbacks": ["strata/gyro-gyro-m"],
        }
    return json.dumps(config, indent=2) + "\n"


def configure_files(runner: Runner, *, with_jupyter: bool = False,
                    with_strata: bool = False) -> None:
    env_path = CONFIG_DIR / "stack.env"
    existing = env_path.read_text() if env_path.is_file() else None
    env_content = render_env(existing)
    if with_jupyter:
        env_content = jupyter_settings(env_content)
    runner.write(env_path, env_content, 0o600)
    openclaw_config = OPENCLAW_HOME / "openclaw.json"
    if not openclaw_config.exists():
        runner.write(openclaw_config, render_openclaw(parse_env(env_content), with_strata=with_strata), 0o600)
    else:
        print(f"+ preserve existing {openclaw_config}")
    runner.copy_tree(PROJECT / "workspace-template", STACK_ROOT / "workspace")
    for directory in ["components", "state/openwebui-data/uploads", "state/openwebui-code-work", "creative/state"]:
        path = STACK_ROOT / directory
        print(f"+ ensure {path}")
        if not runner.dry_run:
            path.mkdir(parents=True, exist_ok=True)
    for unit in sorted((PROJECT / "systemd").glob("*.service")) + sorted((PROJECT / "systemd").glob("*.timer")):
        runner.write(UNIT_DIR / unit.name, render_unit(unit.name, STACK_ROOT))
    runner.write(HOME / ".local/bin/rhizome-stack", (PROJECT / "bin/rhizome-stack").read_text(), 0o755)


def install_node_runtime(runner: Runner) -> Path:
    version = VERSIONS["node_runtime"]
    runtime = STACK_ROOT / f"runtime/node-v{version}-linux-x64"
    node_bin = runtime / "bin"
    if node_bin.joinpath("node").is_file():
        print(f"+ preserve existing Node runtime {runtime}")
        return node_bin
    archive_name = f"node-v{version}-linux-x64.tar.xz"
    base_url = f"https://nodejs.org/dist/v{version}"
    print(f"+ install verified Node runtime {version} under {runtime}")
    if runner.dry_run:
        return node_bin
    cache = STACK_ROOT / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / archive_name
    sums = cache / f"node-v{version}-SHASUMS256.txt"
    download_atomic(f"{base_url}/SHASUMS256.txt", sums)
    wanted = None
    for line in sums.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        if name.lstrip("*") == archive_name:
            wanted = digest
            break
    if not wanted:
        raise InstallError(f"Node checksum missing for {archive_name}")
    import hashlib
    if archive.exists():
        got = hashlib.sha256(archive.read_bytes()).hexdigest()
        if got != wanted:
            quarantine = archive.with_name(archive.name + f".invalid-{int(time.time())}")
            archive.replace(quarantine)
            print(f"  quarantined invalid cached archive: {quarantine}")
    if not archive.exists():
        download_atomic(f"{base_url}/{archive_name}", archive)
    got = hashlib.sha256(archive.read_bytes()).hexdigest()
    if got != wanted:
        raise InstallError(f"Node archive checksum mismatch: got {got}, expected {wanted}")
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runner.run(["tar", "-xJf", str(archive), "-C", str(runtime.parent)])
    return node_bin


def download_atomic(url: str, destination: Path, attempts: int = 3) -> None:
    """Download through curl with continuation, bounded stalls and atomic promotion."""
    part = destination.with_name(destination.name + ".part")
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error: subprocess.CalledProcessError | None = None
    for attempt in range(1, attempts + 1):
        try:
            subprocess.run([
                "curl", "--fail", "--location", "--continue-at", "-",
                "--connect-timeout", "15", "--speed-limit", "1024",
                "--speed-time", "30", "--retry", "3", "--retry-all-errors",
                "--output", str(part), url,
            ], check=True)
            part.replace(destination)
            return
        except subprocess.CalledProcessError as exc:
            last_error = exc
            if attempt < attempts:
                delay = 2 ** attempt
                print(
                    f"  transient download failure ({attempt}/{attempts}); "
                    f"keeping {part.name} and retrying in {delay}s"
                )
                time.sleep(delay)
    raise InstallError(f"download failed after {attempts} attempts: {url}: {last_error}")


def python_supported(executable: str) -> bool:
    try:
        result = subprocess.run([executable, "-c", "import json, sys; print(json.dumps(list(sys.version_info[:2])))"],
                                capture_output=True, text=True, check=True, timeout=10)
        version = tuple(json.loads(result.stdout))
        minimum = tuple(map(int, VERSIONS["python_min"].split(".")))
        maximum = tuple(map(int, VERSIONS["python_max_exclusive"].split(".")))
        return minimum <= version < maximum
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return False


def select_runtime_python(explicit: str | None = None) -> str:
    candidates = [explicit] if explicit else [sys.executable, shutil.which("python3.12"), shutil.which("python3.11")]
    for candidate in dict.fromkeys(candidates):
        if candidate and python_supported(candidate):
            return candidate
    raise InstallError("Open WebUI requires Python 3.11–3.12. Install Python 3.12 with venv support "
                       "and retry with --python /path/to/python3.12; Python 3.13+ is unsupported.")


def check_existing_venvs() -> None:
    for config in sorted((STACK_ROOT / "venvs").glob("*/pyvenv.cfg")):
        if not python_supported(str(config.parent / "bin/python")):
            raise InstallError(f"Unsupported or broken existing venv: {config.parent}. "
                               "Back it up and recreate it with Python 3.11–3.12 before retrying; no files changed.")


def install_runtime(runner: Runner) -> Path:
    node_bin = install_node_runtime(runner)
    npm_prefix = HOME / ".npm-global"
    openclaw_spec = f"openclaw@{VERSIONS['openclaw']}"
    node_path = f"PATH={node_bin}:/usr/local/bin:/usr/bin:/bin"
    runner.run(["env", node_path, str(node_bin / "npm"), "install", "--global", "--prefix", str(npm_prefix), openclaw_spec])
    openclaw_dist = npm_prefix / "lib/node_modules/openclaw/dist"
    runner.run([
        sys.executable, str(PROJECT / "tools/apply_patch_set.py"),
        str(PROJECT / "patches/openclaw" / VERSIONS["openclaw"]), str(openclaw_dist),
    ])
    wiki_deps = STACK_ROOT / "runtime/memory-wiki-runtime-deps"
    runner.write(wiki_deps / "package.json", (PROJECT / "manifests/memory-wiki-runtime-package.json").read_text())
    runner.run(["env", node_path, str(node_bin / "npm"), "install", "--prefix", str(wiki_deps)])
    wiki_link = openclaw_dist / "extensions/memory-wiki/node_modules"
    print(f"+ ensure runtime dependency link {wiki_link} -> {wiki_deps / 'node_modules'}")
    if not runner.dry_run:
        if wiki_link.is_symlink():
            if wiki_link.resolve() != (wiki_deps / "node_modules").resolve():
                raise InstallError(f"unexpected existing symlink: {wiki_link}")
        elif wiki_link.exists():
            raise InstallError(f"refusing to replace existing path: {wiki_link}")
        else:
            wiki_link.symlink_to(wiki_deps / "node_modules", target_is_directory=True)
    webui_venv = STACK_ROOT / "venvs/open-webui"
    if not runner.dry_run and not webui_venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(webui_venv)])
    runner.run([str(webui_venv / "bin/pip"), "install", "--upgrade", "pip"])
    runner.run([str(webui_venv / "bin/pip"), "install", f"open-webui=={VERSIONS['open_webui']}"])
    patch_set = PROJECT / "patches/open-webui" / VERSIONS["open_webui"]
    if runner.dry_run:
        print(f"+ apply hash-guarded patch set {patch_set} to the Open WebUI site-packages root")
    else:
        site_root = subprocess.check_output([
            str(webui_venv / "bin/python"), "-c",
            "import site; print(site.getsitepackages()[0])",
        ], text=True).strip()
        runner.run([sys.executable, str(PROJECT / "tools/apply_patch_set.py"), str(patch_set), site_root])
    components_venv = STACK_ROOT / "venvs/components"
    if not runner.dry_run and not components_venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(components_venv)])
    runner.run([str(components_venv / "bin/pip"), "install", "-r", str(PROJECT / "components/requirements.txt")])
    return node_bin


def install_voice(runner: Runner, download_models: bool) -> None:
    venv = STACK_ROOT / "venvs/voice"
    if not runner.dry_run and not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    pip = venv / "bin/pip"
    runner.run([str(pip), "install", "--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.10.0"])
    runner.run([str(pip), "install", "-r", str(PROJECT / "components/requirements-voice.txt")])
    cohere = STACK_ROOT / "venvs/cohere"
    if not cohere.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(cohere)])
    cohere_pip = str(cohere / "bin/pip")
    runner.run([cohere_pip, "install", "--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.13.0"])
    runner.run([cohere_pip, "install", "transformers==5.27.1", "librosa==1.0.1"])
    source = STACK_ROOT / "src/chatterbox"
    if not source.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/resemble-ai/chatterbox.git", str(source)])
        runner.run(["git", "-C", str(source), "checkout", "--detach", VERSIONS["chatterbox_git"]])
    patch = PROJECT / "patches/chatterbox/5de7a54-float32-inputs.patch"
    if not runner.dry_run:
        forward = subprocess.run(["git", "-C", str(source), "apply", "--check", str(patch)])
        if forward.returncode == 0:
            runner.run(["git", "-C", str(source), "apply", str(patch)])
        else:
            reverse = subprocess.run(["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)])
            if reverse.returncode != 0:
                raise InstallError("Chatterbox patch is neither applicable nor already applied")
    runner.run([str(pip), "install", "--editable", str(source)])
    if download_models:
        runner.run([str(venv / "bin/python"), str(PROJECT / "tools/fetch_voice_models.py"),
                    "--model-root", str(STACK_ROOT / "models")])


def validate_openclaw_candidate(runner: Runner, node_path: str, candidate: str) -> None:
    """Validate an exact candidate without exposing it as the active config."""
    OPENCLAW_HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=OPENCLAW_HOME,
        prefix=".openclaw-memory-candidate.", suffix=".json", delete=False,
    ) as stream:
        candidate_path = Path(stream.name)
        try:
            stream.write(candidate)
            stream.flush()
            os.fsync(stream.fileno())
            candidate_path.chmod(0o600)
        except Exception:
            candidate_path.unlink(missing_ok=True)
            raise
    try:
        runner.run([
            "env", node_path, f"OPENCLAW_CONFIG_PATH={candidate_path}",
            f"OPENCLAW_STATE_DIR={OPENCLAW_HOME}",
            str(HOME / ".npm-global/bin/openclaw"), "config", "validate",
        ])
    finally:
        candidate_path.unlink(missing_ok=True)


def install_memory(runner: Runner, node_bin: Path) -> None:
    venv = STACK_ROOT / "venvs/memory"
    if not runner.dry_run and not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    runner.run([str(venv / "bin/pip"), "install", "-r", str(PROJECT / "components/requirements-memory.txt")])
    runner.run([str(venv / "bin/python"), str(PROJECT / "tools/initialise_empty_memory.py")])
    plugin = STACK_ROOT / "components/memory-rhizome"
    node_path = f"PATH={node_bin}:/usr/local/bin:/usr/bin:/bin"
    runner.run(["env", node_path, str(node_bin / "npm"), "install", "--prefix", str(plugin)])
    runner.run(["env", node_path, str(node_bin / "npm"), "run", "--prefix", str(plugin), "build"])
    if not runner.dry_run:
        config_path = OPENCLAW_HOME / "openclaw.json"
        config = json.loads(config_path.read_text())
        plugins = config.setdefault("plugins", {})
        load_paths = plugins.setdefault("load", {}).setdefault("paths", [])
        if str(plugin) not in load_paths:
            load_paths.append(str(plugin))
        plugins.setdefault("slots", {})["memory"] = "memory-rhizome"
        plugins.setdefault("entries", {})["memory-rhizome"] = {
            "enabled": True,
            "config": {
                "pythonPath": str(venv / "bin/python"),
                "workspaceDir": str(STACK_ROOT / "workspace"),
                "baseDir": str(STACK_ROOT / "memory/archive"),
                "indexPath": str(STACK_ROOT / "memory/archive/memory.index"),
                "textsPath": str(STACK_ROOT / "memory/archive/memory_texts.npy"),
                "metadataPath": str(STACK_ROOT / "memory/archive/memory_metadata.pkl"),
                "embedModel": "sentence-transformers/all-MiniLM-L6-v2",
                "device": "cpu",
                "topK": 12,
                "snippetMaxChars": 700,
                "requestTimeoutMs": 30000,
                "maxResponseBytes": 1048576,
            },
        }
        candidate = json.dumps(config, indent=2) + "\n"
        validate_openclaw_candidate(runner, node_path, candidate)
        backup = config_path.with_suffix(".json.before-memory-rhizome")
        if not backup.exists():
            shutil.copy2(config_path, backup)
        atomic_write_text(config_path, candidate)


def install_routing(runner: Runner) -> None:
    """Install optional CPU classifier dependencies, without fetching model weights."""
    venv = STACK_ROOT / "venvs/routing"
    if runner.dry_run or not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    runner.run([str(venv / "bin/pip"), "install", "--index-url",
                "https://download.pytorch.org/whl/cpu", "torch==2.10.0"])
    runner.run([str(venv / "bin/pip"), "install", "-r",
                str(PROJECT / "components/requirements-routing.txt")])


def install_retrieval(runner: Runner) -> None:
    """Install the explicit CPU MiniLM path and enable it in the private config."""
    venv = STACK_ROOT / "venvs/retrieval"
    if runner.dry_run or not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    runner.run([str(venv / "bin/pip"), "install", "--index-url",
                "https://download.pytorch.org/whl/cpu", "torch==2.10.0"])
    runner.run([str(venv / "bin/pip"), "install", "-r",
                str(PROJECT / "components/requirements-retrieval.txt")])
    runner.run([str(venv / "bin/python"), str(PROJECT / "tools/fetch_minilm.py")])
    target = CONFIG_DIR / "workforce.json"
    if target.is_file():
        config = json.loads(target.read_text())
    else:
        config = json.loads((PROJECT / "config/workforce.example.json").read_text())
    defaults = json.loads((PROJECT / "config/workforce.example.json").read_text())["retrieval"]
    retrieval = config.setdefault("retrieval", {})
    for key, value in defaults.items():
        retrieval.setdefault(key, value)
    retrieval["enabled"] = True
    rendered = json.dumps(config, indent=2).replace("%h", str(HOME))
    runner.write(target, rendered + "\n", 0o600)


def install_creative(runner: Runner, download_models: bool) -> None:
    """Install pinned ComfyUI plus the one hash-guarded GGUF compatibility patch."""
    source = STACK_ROOT / "creative/ComfyUI"
    if not source.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/Comfy-Org/ComfyUI.git", str(source)])
        runner.run(["git", "-C", str(source), "checkout", "--detach", VERSIONS["comfyui_git"]])
    venv = source / ".venv"
    if runner.dry_run or not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    pip = venv / "bin/pip"
    runner.run([str(pip), "install", "--upgrade", "pip"])
    runner.run([str(pip), "install", "--index-url", VERSIONS["creative_torch_index"],
                f"torch=={VERSIONS['creative_torch']}",
                f"torchvision=={VERSIONS['creative_torchvision']}",
                f"torchaudio=={VERSIONS['creative_torchaudio']}"])
    runner.run([str(pip), "install", "-r", str(source / "requirements.txt")])
    gguf = source / "custom_nodes/ComfyUI-GGUF"
    if not gguf.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/city96/ComfyUI-GGUF.git", str(gguf)])
        runner.run(["git", "-C", str(gguf), "checkout", "--detach", VERSIONS["comfyui_gguf_git"]])
    runner.run([str(pip), "install", "-r", str(gguf / "requirements.txt")])
    patch_set = PROJECT / "patches/comfyui-gguf" / VERSIONS["comfyui_gguf_git"]
    if runner.dry_run:
        print(f"+ apply hash-guarded patch set {patch_set} to {gguf}")
    else:
        runner.run([sys.executable, str(PROJECT / "tools/apply_patch_set.py"), str(patch_set), str(gguf)])
    diffsynth = STACK_ROOT / "creative/DiffSynth-Studio"
    if not diffsynth.exists():
        runner.run(["git", "clone", "--filter=blob:none",
                    "https://github.com/modelscope/DiffSynth-Studio.git", str(diffsynth)])
        runner.run(["git", "-C", str(diffsynth), "checkout", "--detach",
                    VERSIONS["diffsynth_git"]])
    h3_runtime = STACK_ROOT / "creative/h3-runtime/site-packages"
    runner.run([str(pip), "install", "--target", str(h3_runtime),
                "accelerate==1.15.0", "bitsandbytes==0.50.2", "imageio[ffmpeg]==2.38.1"])
    cutroom_ui = STACK_ROOT / "components/cutroom/ui"
    node_bin = STACK_ROOT / f"runtime/node-v{VERSIONS['node_runtime']}-linux-x64/bin"
    node_path = f"PATH={node_bin}:/usr/local/bin:/usr/bin:/bin"
    runner.run(["env", node_path, str(node_bin / "npm"), "ci", "--prefix", str(cutroom_ui)])
    runner.run(["env", node_path, str(node_bin / "npm"), "run", "--prefix", str(cutroom_ui), "build"])
    if download_models:
        runner.run([str(venv / "bin/python"), str(PROJECT / "tools/fetch_creative_models.py"),
                    "--comfy-root", str(source)])


def install_jupyter(runner: Runner) -> None:
    runner.run([
        "podman", "build", "--tag", "localhost/rhizome-stack-jupyter:1",
        "--file", str(PROJECT / "containers/jupyter/Containerfile"),
        str(PROJECT / "containers/jupyter"),
    ])


def require_git_revision(runner: Runner, source: Path, revision: str) -> None:
    print(f"+ verify {source} is pinned to {revision}")
    if runner.dry_run:
        return
    current = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if current != revision:
        raise InstallError(
            f"existing checkout {source} is at {current}, expected {revision}; "
            "preserved it unchanged"
        )


def configure_existing_openclaw_strata(runner: Runner) -> None:
    """Add the two loopback providers without replacing an existing config."""
    config_path = OPENCLAW_HOME / "openclaw.json"
    if runner.dry_run:
        print(f"+ merge Strata providers into {config_path}")
        return
    config = json.loads(config_path.read_text())
    rendered = render_openclaw(parse_env((CONFIG_DIR / "stack.env").read_text()), with_strata=True)
    providers = json.loads(rendered)["models"]["providers"]
    destination = config.setdefault("models", {}).setdefault("providers", {})
    destination["strata"] = providers["strata"]
    destination["strata-s"] = providers["strata-s"]
    backup = config_path.with_suffix(".json.before-strata")
    if not backup.exists():
        shutil.copy2(config_path, backup)
    atomic_write_text(config_path, json.dumps(config, indent=2) + "\n", 0o600)


def configure_strata_profiles(source: Path) -> None:
    helper = STACK_ROOT / "components/strata_peer_unload.py"
    mapping = {"gyro-gyro-m": (47831, 47832), "gyro-gyro-s": (47832, 47831)}
    found: set[str] = set()
    for path in sorted(source.glob("strata-*.json")):
        try:
            config = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        identity = " ".join([str(config.get("model_name", "")), *map(str, config.get("aliases") or [])]).lower()
        profile = next((name for name in mapping if name in identity), None)
        if not profile:
            continue
        port, peer = mapping[profile]
        config.update(host="127.0.0.1", port=port, open_browser=False,
                      aliases=[profile], idle_unload_s=600, min_free_vram_mib=512,
                      before_load=[sys.executable, str(helper), f"http://127.0.0.1:{peer}"],
                      before_load_timeout_s=180, before_load_strict=True)
        atomic_write_text(path, json.dumps(config, indent=2) + "\n", 0o600)
        found.add(profile)
    missing = sorted(set(mapping) - found)
    if missing:
        raise InstallError(f"Strata setup did not create profiles: {', '.join(missing)}")


def install_strata(runner: Runner, download_models: bool) -> None:
    source = STACK_ROOT / "src/Strata"
    if not source.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/Niko1221/Strata.git", str(source)])
        runner.run(["git", "-C", str(source), "checkout", "--detach", VERSIONS["strata_git"]])
    require_git_revision(runner, source, VERSIONS["strata_git"])
    if not download_models:
        print("+ Strata source staged; rerun with --download-strata-models for the pinned Gyro-S and Gyro-M weights")
    else:
        data = STACK_ROOT / "models/strata"
        common = ["--family", "gyro", "--context", "131072", "--kv", "int8",
                  "--vision", "cpu", "--host", "127.0.0.1", "--no-browser",
                  "--data-dir", str(data), "--no-start", "--yes", "--prebuilt",
                  f"https://github.com/Niko1221/Strata/releases/download/{VERSIONS['strata_release']}/"]
        runner.run([str(source / "setup.sh"), "--model", "Gyro-S", "--port", "47832", *common])
        runner.run([str(source / "setup.sh"), "--setup", "--model", "Gyro-M", "--port", "47831", *common])
        if not runner.dry_run:
            configure_strata_profiles(source)
    configure_existing_openclaw_strata(runner)


def install_comet(runner: Runner, download_model: bool) -> None:
    source = STACK_ROOT / "src/comet-atomic-2020"
    if not source.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/allenai/comet-atomic-2020.git", str(source)])
        runner.run(["git", "-C", str(source), "checkout", "--detach", VERSIONS["comet_atomic_git"]])
    require_git_revision(runner, source, VERSIONS["comet_atomic_git"])
    venv = STACK_ROOT / "venvs/comet"
    if runner.dry_run or not venv.exists():
        runner.run([RUNTIME_PYTHON, "-m", "venv", str(venv)])
    pip = venv / "bin/pip"
    runner.run([str(pip), "install", "--index-url", VERSIONS["creative_torch_index"],
                f"torch=={VERSIONS['creative_torch']}"])
    runner.run([str(pip), "install", "-r", str(PROJECT / "components/requirements-comet.txt")])
    bridge = STACK_ROOT / "components/comet_atomic/comet_weightspace.py"
    launcher = "#!/bin/sh\nexec " + shlex_quote(str(venv / "bin/python")) + " " + shlex_quote(str(bridge)) + ' "$@"\n'
    runner.write(HOME / ".local/bin/comet-atomic", launcher, 0o755)
    if download_model:
        runner.run([str(venv / "bin/python"), str(PROJECT / "tools/fetch_comet_model.py"),
                    "--output", str(STACK_ROOT / "models/comet-atomic/comet-bart-ai2")])


def install_gpu_unlock(runner: Runner, target: str) -> None:
    if not re.fullmatch(r"0000:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", target):
        raise InstallError("--gpu-unlock-target must look like 0000:02:00.0")
    source = STACK_ROOT / "src/gpu-unlock"
    if not source.exists():
        runner.run(["git", "clone", "--filter=blob:none", "https://github.com/Zagitta/gpu-unlock.git", str(source)])
        runner.run(["git", "-C", str(source), "checkout", "--detach", VERSIONS["gpu_unlock_git"]])
    require_git_revision(runner, source, VERSIONS["gpu_unlock_git"])
    runner.run(["make", "-C", str(source), "install"])
    backup = Path("/var/backups") / f"rhizome-stack-gpu-unlock-{int(time.time())}"
    runner.run(["sudo", sys.executable, str(PROJECT / "tools/configure_grub_gpu_unlock.py"),
                "--target", target, "--backup-dir", str(backup)])
    if shutil.which("grub-mkconfig"):
        runner.run(["sudo", "grub-mkconfig", "-o", "/boot/grub/grub.cfg"])
    elif shutil.which("update-grub"):
        runner.run(["sudo", "update-grub"])
    else:
        raise InstallError("GRUB regeneration command not found; boot configuration was not regenerated")
    print("gpu-unlock staged; reboot was deliberately not performed")
    print(f"one-boot rollback: edit the GRUB entry and remove gpu_unlock.targets={target}")
    print(f"persistent backup: {backup}")


def install_components(runner: Runner) -> None:
    source = PROJECT / "components"
    if source.is_dir():
        runner.deploy_tree(source, STACK_ROOT / "components")
    else:
        raise InstallError("components directory missing; release is incomplete")
    # The installed welcome wizard can re-run the installer only if its
    # manifests, patches and templates travel with it.
    for directory in ["tools", "manifests", "patches", "config", "systemd", "containers", "workspace-template", "bin", "third_party"]:
        runner.deploy_tree(PROJECT / directory, STACK_ROOT / directory)
    runner.write(STACK_ROOT / "VERSION", (PROJECT / "VERSION").read_text())


def main() -> int:
    global RUNTIME_PYTHON
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["linux", "wsl"], required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-packages", action="store_true")
    parser.add_argument("--skip-runtime", action="store_true")
    parser.add_argument("--python", help="Python 3.11 or 3.12 interpreter for runtime environments")
    parser.add_argument("--with-ollama", action="store_true", help="install Ollama if missing; leave existing installations untouched")
    parser.add_argument("--with-voice", action="store_true")
    parser.add_argument("--download-models", action="store_true", help="download large voice/STT weights; requires --with-voice")
    parser.add_argument("--with-memory", action="store_true")
    parser.add_argument("--with-jupyter", action="store_true")
    parser.add_argument("--with-routing", action="store_true", help="install optional CPU GLiNER dependencies; no model download or routing activation")
    parser.add_argument("--with-retrieval", action="store_true", help="install and enable optional CPU MiniLM workforce retrieval")
    parser.add_argument("--with-creative", action="store_true", help="install pinned ComfyUI plus Qwen, MiniMax and WAN Desks")
    parser.add_argument("--download-creative-models", action="store_true", help="download hash-verified Qwen, MiniMax and WAN weights; requires --with-creative")
    parser.add_argument("--with-skills", action="store_true", help="install the seven core reliability skills")
    parser.add_argument("--with-strata", action="store_true", help="install pinned Strata source and dual loopback integration")
    parser.add_argument("--download-strata-models", action="store_true", help="download pinned Gyro-S and Gyro-M weights; requires --with-strata")
    parser.add_argument("--with-comet", action="store_true", help="install COMET-ATOMIC-2020 plus the WeightSpace bridge")
    parser.add_argument("--download-comet-model", action="store_true", help="download and verify the 1.6 GB COMET checkpoint; requires --with-comet")
    parser.add_argument("--with-gpu-unlock", action="store_true", help="install gpu-unlock and stage one explicit GRUB target (native Linux only)")
    parser.add_argument("--gpu-unlock-target", help="full PCI address, for example 0000:02:00.0")
    parser.add_argument("--accept-gpu-unlock-boot-risk", action="store_true", help="required acknowledgement for the boot-critical gpu-unlock stage")
    parser.add_argument("--reference-profile", action="store_true", help="select the reference stack profiles, including Strata and COMET but not gpu-unlock or model downloads")
    args = parser.parse_args()
    runner = Runner(args.dry_run)
    try:
        if args.reference_profile:
            args.with_voice = args.with_memory = args.with_jupyter = True
            args.with_routing = args.with_retrieval = args.with_creative = True
            args.with_skills = args.with_strata = args.with_comet = True
            args.with_ollama = True
        if args.download_models and not args.with_voice:
            raise InstallError("--download-models requires --with-voice")
        if args.download_creative_models and not args.with_creative:
            raise InstallError("--download-creative-models requires --with-creative")
        if args.download_strata_models and not args.with_strata:
            raise InstallError("--download-strata-models requires --with-strata")
        if args.download_comet_model and not args.with_comet:
            raise InstallError("--download-comet-model requires --with-comet")
        if args.with_gpu_unlock and (args.target != "linux" or not args.gpu_unlock_target
                                    or not args.accept_gpu_unlock_boot_risk):
            raise InstallError("gpu-unlock requires native Linux, --gpu-unlock-target and --accept-gpu-unlock-boot-risk")
        family = require_preflight(args.target)
        if not args.skip_runtime:
            RUNTIME_PYTHON = select_runtime_python(args.python)
            check_existing_venvs()
            print(f"runtime Python: {RUNTIME_PYTHON}")
        print(f"preflight: target={args.target} family={family} architecture={platform.machine()}")
        if not args.skip_packages:
            if family == "debian":
                runner.run(["sudo", "apt-get", "update"])
            runner.run(package_command(family, voice=args.with_voice, jupyter=args.with_jupyter,
                                       creative=args.with_creative, gpu_unlock=args.with_gpu_unlock))
        if args.with_ollama:
            install_ollama(runner, family)
        configure_files(runner, with_jupyter=args.with_jupyter, with_strata=args.with_strata)
        install_components(runner)
        if args.with_skills:
            # Use the source copy in dry runs, without writing installed state.
            command = [sys.executable, str(PROJECT / "tools/skills.py"), "install", "--profile", "core"]
            if runner.dry_run:
                command += ["--dry-run"]
            runner.run(command)
        if not args.skip_runtime:
            node_bin = install_runtime(runner)
            if args.with_voice:
                install_voice(runner, args.download_models)
            if args.with_memory:
                install_memory(runner, node_bin)
            if args.with_jupyter:
                install_jupyter(runner)
            if args.with_routing:
                install_routing(runner)
            if args.with_retrieval:
                install_retrieval(runner)
            if args.with_creative:
                install_creative(runner, args.download_creative_models)
            if args.with_strata:
                install_strata(runner, args.download_strata_models)
            if args.with_comet:
                install_comet(runner, args.download_comet_model)
        if args.with_gpu_unlock:
            install_gpu_unlock(runner, args.gpu_unlock_target)
        if not args.dry_run:
            runner.run(["systemctl", "--user", "daemon-reload"])
        print("installation staged successfully")
        print(f"configuration: {CONFIG_DIR / 'stack.env'}")
        print("services are not started automatically; run 'rhizome-stack welcome' next")
        return 0
    except (InstallError, OSError, subprocess.CalledProcessError) as exc:
        print(f"install failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

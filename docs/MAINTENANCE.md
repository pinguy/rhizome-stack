# Updating and troubleshooting

## Reference stack backup

This repository is an off-box source backup for verified reference-stack
changes as well as the portable distribution. Mirror portable code, pinned
upstream references and sanitised validation and rollback instructions after
local verification. Use the [recovery runbook](RECOVERY.md) to rebuild from a
fresh machine. Never mirror the running workspace wholesale: credentials,
populated configuration, recordings, weights, memory and state need private
backups. Publishing source here does not deploy it, restart a service, or
create a downloadable release.

The reference machine keeps its customised OpenClaw baseline. Its upstream
watch is read-only: report potentially applicable security or essential
compatibility fixes, verify the relevant downstream path, and test a minimal
backport against a disposable copy before installing it with a verified
rollback. Do not upgrade the whole stack or change the version pin just to
take a fix. The 31 December review did not deploy a security patch.

Reference model watches notify about verified updates without downloading or
switching weights. Speech recognition runs CPU-only; chat inference keeps
the GPU. Where the reference Strata provider is already configured, the
global and main-agent chat primary is `strata/qwen4:35b-a3b-q4_K_M`, with
empty automatic fallback lists. Other registered models remain available for
explicit selection. A saved per-chat override can supersede a default; clear
the override (`model: null` on the gateway session patch), not the chat
history, when an existing session is meant to inherit. Verify the effective
model after reopening the app and restarting the gateway, and check that
manual models still appear. This is not a change to the portable installer's
provider defaults.

## Update a working installation

Keep your working configuration and data backed up. From a clean checkout:

```bash
git pull --ff-only
python3 tools/check.py
./install-linux.sh --dry-run --with-skills
rhizome-stack stop
./install-linux.sh --with-skills
rhizome-stack doctor
rhizome-stack start
rhizome-stack smoke
```

Use the same optional flags you need and the WSL launcher where applicable.
Read the diff before updating an installation with local code patches.

Shipped components, tools, manifests, patches and templates are refreshed.
The first overwritten copy of a deployed file is retained with the suffix
`.before-rhizome-stack`; this is a first-change backup, not a complete versioned
backup system. Workspace notes are seeded only when absent. Existing
`stack.env` and OpenClaw settings are preserved except for explicitly selected
configuration steps, such as enabling the memory plugin.
When a missing OpenClaw configuration is rebuilt, quoted `stack.env` values
are decoded and safely escaped for JSON; tokens retain their literal value.

The installer does not upgrade the OpenClaw/Open WebUI version pins. Restoring
an earlier checkout alone does not roll back installed packages or databases.
Do not downgrade a migrated database without its matching backup.

Core lifecycle commands manage the gateway, adapter and Open WebUI. Stop any
optional services you have separately enabled before modifying their files.

## Patch application and recovery

The patch installer first copies the affected upstream files into a temporary
staging directory, applies the complete patch set there and verifies every
result against its expected SHA-256. A malformed patch or corrupt replacement
therefore fails before installed files change. File modes, including executable
bits, are preserved when the verified files are installed.

Before installation, the clean hashes are checked again and original files are
saved under `.rhizome-stack-patch-backup` in the upstream package root. Ordinary
write failures trigger restoration of files already changed, provided those
files still match this run's replacements. The backup remains for inspection;
reconcile it before retrying. Never remove a backup or bypass a hash mismatch
just to make an update proceed.

Individual replacements are atomic; the complete multi-file installation is
not a power-loss transaction. Stop the affected services first. A process kill,
power loss, concurrent modification or failed restoration still needs inspection
and recovery from the retained originals. An older downstream patch set is not
a clean upstream base and remains an explicit compatibility failure.

## Check failures

| Symptom | Check |
| --- | --- |
| `rhizome-stack: command not found` | Use `~/.local/bin/rhizome-stack`, then add that directory to PATH |
| `doctor` reports missing runtime files | Re-run installation; `--skip-runtime` deliberately leaves dependencies absent |
| Provider catalogue succeeds but chat fails | Test credentials, quota and the exact configured model using a real chat |
| Ollama model not found | Compare the selected name/tag with `ollama list`; rerun welcome or configure |
| OAuth refresh/persistence failure | Check ownership of the local auth files, then use the provider login flow exposed by `openclaw configure` |
| PDF/DOCX import lacks dependencies | Install `--with-memory`; the importer uses that environment when available |
| New import is not visible | Run `import --reindex` if it was only staged, then restart the gateway |
| Skills are not discovered | Check the configured workspace and start a new session |
| First code execution after idle cannot reach Jupyter | Check `openwebui-code-jupyter.service`, its image preflight and the idle-guard timer; the pinned Open WebUI patch starts the service and retries bounded connection failures |
| Audio port already in use | Inspect whether the stack or Chatterbox add-on owns the overlapping services |
| WSL has no user services | Enable systemd, shut down WSL from Windows and reopen the distribution |

The curated-memory helper has bounded child-process requests and output. If its
vector worker is missing, exits, hangs or emits invalid/oversized JSON, status
reports it unavailable and retrieval can continue through the workspace
Markdown fallback. That fallback uses the configured OpenClaw workspace, not
the parent directory of the vector archive.

Useful logs:

```bash
systemctl --user --no-pager status openclaw-gateway openclaw-openwebui-adapter open-webui
journalctl --user -u openclaw-gateway -u openclaw-openwebui-adapter -u open-webui -n 100 --no-pager
```

Review logs before sharing them: they may contain prompts, private paths or
provider information.

## Verification levels

- `doctor` checks commands, installed files and required local configuration.
- `smoke` checks HTTP reachability, with bounded connection/request timeouts.
- The welcome wizard checks the selected model in the provider catalogue.
- A real chat in Open WebUI checks the request path and inference.
- Memory, voice and Jupyter each need their own real acceptance check.

The packaged Jupyter unit refuses to pull a missing local image and therefore
fails once, clearly, instead of entering a registry-pull restart loop. Its idle
guard starts the sandbox when a local Ollama runner is present and stops it only
after both Ollama and the authenticated Jupyter kernel list are empty. The
pinned `code_interpreter.py` patch also starts the user service on the first
connection failure and retries ten times at five-second intervals, covering a
cold first call and hosted-provider chats that do not load Ollama.

Static success must not be reported as a complete native/WSL installation.
The [Open WebUI regression skill](../components/skills/openwebui-regression-test/SKILL.md)
describes testing through the actual browser path.

## Release maintenance

`manifests/release-files.json` is the explicit distribution file list. Add new
distributable source/docs paths there. Never generate it from a runtime install,
and never add private state just to make a release check pass.

The release builder runs the privacy audit, creates a SHA-256 manifest and
produces deterministic ZIP and tar.zst output. Verification also checks byte
counts, the release allow-list and the absence of symlinks. Compare two independent builds before
publishing an archive. GitHub source commits and downloadable release archives
are different deliverables; pushing this repository does not create a release.

`uninstall.sh --dry-run` resolves `RHIZOME_STACK_ROOT`, verifies installed unit
ownership against the rendered shipped templates and lists everything it would
move. Uninstall is recoverable: owned files are archived under the user's state
directory and pre-existing unit backups are restored. Modified or unknown unit
files stop the operation before any service or file is changed.

The adapter reads `OPENCLAW_PORT`; model sync reads `OPENCLAW_BIN` and
`OLLAMA_BASE_URL`. Both prefer `OPENCLAW_CONFIG_PATH`, with `OPENCLAW_CONFIG`
as a compatibility fallback, and pass that same config path to the CLI.
For model sync, a failed one-shot sync
now marks its systemd run as failed instead of reporting success. Existing
aliases and model parameters survive catalogue refreshes.

The welcome wizard also adds its selected model to `agents.defaults.models`,
so the adapter can advertise it, and retains existing fallback routes and model
tuning. If an earlier wizard run selected a model which is missing from the
picker, rerun welcome with that provider/model and check a real chat afterwards.

The audio bridge honours `AUDIO_BRIDGE_PORT`. If changing it, also update both
Open WebUI audio base URLs; set `CHATTERBOX_BASE` when moving the TTS backend.
STT worker startup and decoding have separate timeouts, configurable through
`STT_STARTUP_TIMEOUT_SECONDS` (120 by default) and
`STT_DECODE_TIMEOUT_SECONDS` (300). A timeout reaps the TinyASR worker so the
next request can start fresh. Worker stderr goes to service logs. Idle unload
(`STT_MODEL_IDLE_SECONDS`, default 300) waits for decoding to finish and ignores
timers cancelled by newer requests. If the new settings are absent, existing
`WHISPER_*` timeout settings still apply to TinyASR. After upgrading, check
`/health` for `default_stt_backend: tinyasr` and make a real transcription.
The installer does not change any saved Open WebUI audio settings: for TinyASR,
its STT engine must point at the local OpenAI-compatible bridge.
Speech stop takes effect after the current backend call; it does not interrupt
Chatterbox mid-generation or stop its service.

Voice previews restore the cached configured or bundled default conditioning,
even after a generation failure. After updating the optional voice services,
check a transcription, a preview followed by normal speech, and stop during a
long utterance. Synthetic lifecycle regressions do not establish audio quality.

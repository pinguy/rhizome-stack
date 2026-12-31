# Rhizome Stack

Built by Antoni Norman with heavy AI-assisted development, manual testing,
direction, tuning and final integration. Built on and alongside OpenClaw,
Open WebUI and other open-source projects; upstream authorship is preserved in
[LICENSES.md](LICENSES.md).

**A portable OpenClaw + Open WebUI setup, with local memory, practical agent
skills and optional speech.** Start with one working model, then add what you
need. Linux and WSL2 use the same setup wizard.

**Status: 0.1.0-alpha.19 candidate.** Installer and regression checks are automated; complete
native Linux and WSL2 installations still need acceptance testing.
Read [known limitations](KNOWN_LIMITATIONS.md) before installing on a working machine.
End-to-end runtime testing so far has been on the author's machine; automated
regressions also run separately, but clean native Linux and WSL2 acceptance is pending.

## December update and reasoning research

- [10 December reference-stack update](docs/STACK_UPDATE_2026-12-10.md): Qwen4 on Strata, dreaming, direct Open WebUI telemetry and CPU-only Scylla’s Band speech, with 512K context retained. These are local integration results, not new alpha.19 installer defaults.
- [30 December inference update](docs/STRATA_QWEN4_SSD_PREFIX.md): SSD prefix restore cut first-token time after model unload from 25.54 s to 18.54 s on the reference Qwen4 profile. Includes the tested settings, rollback, and decode trade-offs. Not an installer default.
- [BPPF Cognitive Objective](docs/BPPF.md): proposed Bayes–Popper–Pólya–Feynman evaluation and training objective. Not yet implemented or experimentally validated.

## What the reference box has actually done

Measured on the author's HP Z440 (Xeon E5-2673 v4, 64 GiB ECC RAM, RTX 3060
12 GiB + GTX 1660 6 GiB):

- **Voice without using either GPU:** Open WebUI selects Scylla’s Band TTS
  (LiteRT/XNNPACK, `ink` British-English voice) on CPU. Chatterbox-Nano remains
  the bridge’s engine-less default and the packaged voice option. The reference
  deployment uses Parakeet INT8 on CPU with TinyASR as fallback; the portable
  installer still uses TinyASR. See the [voice recovery source and evidence](reference/voice/README.md).
- **Gyro-S:** 40.4 token/s median on the RTX 3060 alone. Adding the GTX 1660
  reduced it to 35.4 token/s, so that apparently clever placement was rejected.
- **Gyro-Coder-L:** 20–23 token/s with the RTX 3060 as the main cache and the
  GTX 1660 providing useful helper cache for its larger working set.
- **MiniCPM v4.6:** 136.57 token/s while fully resident on the RTX 3060.
- **Rhizome herself (Qwen4 MoE, q4_K_M):** ~64 token/s median decode
  (63.0 / 72.5 / 63.8 over three runs, 2026-12-24) on the same RTX 3060, with
  ~11.3 GiB of the model resident in VRAM. Yes, the assistant this repo is
  named after runs on the "frankly kinda old" box; how that works, including a
  tag-vs-metadata parameter-count caveat, is in
  [Reference-machine results](docs/REFERENCE_MACHINE_RESULTS.md#rhizome-herself-qwen4-35b-a3b-moe).
- **Image and video:** Qwen Image, MiniMax Music, WAN 2.2 and MiniMax H3 have
  completed through saved Open WebUI chats using serialised GPU hand-off rather
  than pretending every large runtime can coexist in VRAM.

These are reference-machine results, not minimum requirements or performance
promises. The measurements, rejected placements and unfinished-experiment
boundary are in [Reference-machine results](docs/REFERENCE_MACHINE_RESULTS.md).

## What you get

| Component | Purpose | Included by default? |
| --- | --- | --- |
| OpenClaw gateway + Open WebUI | Agent runtime and browser interface, joined by a model adapter | Yes |
| Pinned upstream patches | Preserve the integration against specific upstream builds | Yes |
| Skills | Seven core reliability skills; 22 bundled skills available on demand | Optional |
| Five Rules + [UCS](docs/INTEGRATIONS.md#unified-cognition-system) | Operational guidance seeded into new workspaces; pinned Unified Cognition System for standalone CLI or embedding | Guidance by default; UCS is opt-in |
| GLiNER + Ornith workforce | Optional routing advice and a bounded, text-only local worker under Rhizome | Optional; configured separately |
| Semantic memory | Import your own documents, chat exports and RhizomeML data; hybrid retrieval | Optional |
| Voice | Chatterbox-Nano TTS, TinyASR STT and local Voice Lab | Optional |
| Code interpreter | Podman-backed Jupyter environment | Optional |
| CPU MiniLM retrieval | Revision-pinned semantic support for bounded workforce jobs | Optional |
| Qwen Image Desk | Local image generation/editing from its desk or directly inside an Open WebUI chat | Optional |
| MiniMax Music 3 | Local song generation from its desk or directly inside an Open WebUI chat | Optional |
| Video Desk | WAN 2.2 or MiniMax H3 text/first-frame video, plus Lanczos or Real-ESRGAN 1080p masters | Optional |
| Cutroom | Music-first planning, generation, timeline editing and deterministic FFmpeg rendering | Optional creative companion |
| Strata + Gyro-S/Gyro-M | Pinned local MoE runtime, two lazy loopback APIs and OpenClaw providers | Optional; weights are separate downloads |
| COMET-ATOMIC-2020 + WeightSpace | Modern commonsense generation, tensor inspection and budgeted model work | Optional; checkpoint is a separate verified download |
| gpu-unlock | Hardware-gated NVIDIA tensor-throughput unlock | Explicit native-Linux boot-critical option only |
| Rhizome Lifeboat | Independent checkpoint/recovery controller source and tests | Source companion; never armed automatically |

OpenClaw stays pinned to **2026.7.1-2** and Open WebUI to **0.11.0**.
The pinned versions are compatibility choices, not promises that they are the
latest releases. Upgrading them requires checking the patches and real request
path first.

## Reference-machine integrations in alpha.19

Release 19 turns the reference machine's Strata and COMET/WeightSpace paths into
sanitised installer profiles. Source revisions, service templates, bridge code,
provider shapes and model checks are included; model weights, tokens, tuning
records, logs and machine paths are not. `gpu-unlock` is also installer-managed,
but only behind an explicit PCI target and boot-risk acknowledgement. The
installer never reboots the target.

The reference HP Z440 has also produced a useful body of measured results:
CPU-only on-demand voice without occupying either GPU, local MoE inference with
a VRAM/RAM/NVMe expert hierarchy, workload-specific use of an RTX 3060 and GTX
1660, and serialised GPU hand-off across chat, image and video runtimes. The
numbers, negative results and unfinished-experiment boundary are recorded in
[Reference-machine results](docs/REFERENCE_MACHINE_RESULTS.md).

## Images, music and video inside Open WebUI

Qwen Image Desk, MiniMax Music 3 and Video Desk are not limited to their standalone web
interfaces. After the creative profile and packaged Open WebUI tools are
installed, an ordinary saved chat can:

- create a Qwen image and keep the PNG inline in that chat;
- edit an image uploaded by the signed-in Open WebUI user or reuse a PNG from
  the same saved chat as a reference;
- create a MiniMax song and keep the MP3 as a native playable file card;
- create or image-condition a WAN or MiniMax H3 video, keep the MP4 inline in the chat and
  retain the take in Video Desk; and
- continue the conversation with the local chat model after generation.

The packaged `qwen_image`, `minimax_music_3` and `wan_video` tools share
`components/openwebui_local_media.py`. It serialises media jobs, refuses to
interrupt active ComfyUI work, releases and verifies either Ollama or Strata
allocations before generation, starts the selected local generator, attaches
the finished file to Open WebUI, then frees the owned ComfyUI engine and restores
only the chat allocation that the job released.

See
[Open WebUI local media](docs/OPENWEBUI_MEDIA.md) for the exact data flow,
setup, safety boundaries and chat examples. The [browser showcase](docs/SHOWCASE.md)
contains current screenshots of all three standalone desks, Qwen generation and
reference editing, the native MP3 Preview and the inline MP4 player inside a
Strata-backed saved Open WebUI chat.

## Start here

Rebuilding after a disk or machine failure? Start with the
[recovery runbook](docs/RECOVERY.md). This repository backs up the stack's
rebuildable source, not the running machine's private data.

Requirements: x86-64 Linux, Python **3.11–3.12**, an Arch/CachyOS or Debian/Ubuntu
family distribution, and systemd user services. Under WSL2 use Ubuntu or Debian
with systemd enabled. Downloads require internet access; the optional voice and
memory environments can use substantial disk space.

Clone the repository, inspect the installer, and preview its actions:

```bash
git clone https://github.com/pinguy/rhizome-stack.git
cd rhizome-stack
./install-linux.sh --dry-run --with-skills
./install-linux.sh --with-skills
```

If you want a local Ollama backend, the welcome wizard offers to install
Ollama when it is missing. You can also install it explicitly before onboarding
with `./install-linux.sh --with-ollama`. Existing Ollama installations are
preserved. In the Ollama welcome flow, you can choose
[`ornith-1.5:9b`](https://ollama.com/library/ornith-1.5:9b) (6.6 GB),
[`ornith-1.5:35b`](https://ollama.com/library/ornith-1.5:35b) (23 GB),
or another model ID. Missing Ornith models are pulled only with explicit
confirmation (default No); catalogue verification is not an inference test.

On WSL2 substitute `./install-wsl.sh`; see [WSL setup](docs/WSL.md).
System packages use interactive sudo; services are staged but not started.

If `~/.local/bin` is not on your PATH, use the full command:

```bash
~/.local/bin/rhizome-stack welcome
~/.local/bin/rhizome-stack doctor
~/.local/bin/rhizome-stack start
~/.local/bin/rhizome-stack smoke
```

Open **http://localhost:8080**, create the first local administrator, choose a
model and send a real message. A model catalogue or healthy HTTP endpoint does
not prove that inference works. [First-run guide](docs/FIRST_RUN.md) covers
provider setup, optional modules and packaged Open WebUI tools. The Qwen,
MiniMax and video tools are opt-in registrations: they safely hand the local GPU from an
idle Ollama or Strata model to ComfyUI, persist the generated file in the saved
chat, and then release ComfyUI and restore the prior chat allocation so inference
can resume.

## Add what you need

```bash
# Profiles can be combined; no model blobs are in this repository.
./install-linux.sh --with-memory --with-skills
./install-linux.sh --with-voice --download-models
./install-linux.sh --with-jupyter
./install-linux.sh --with-routing
./install-linux.sh --with-retrieval
./install-linux.sh --with-creative --download-creative-models
./install-linux.sh --with-strata --download-strata-models
./install-linux.sh --with-comet --download-comet-model

# Select every portable reference-machine profile. Large weights remain opt-in.
./install-linux.sh --reference-profile

# Exact full-profile download (large: inspect the dry run and storage first).
./install-linux.sh --reference-profile --download-models \
  --download-creative-models --download-strata-models --download-comet-model

# Native Linux/GRUB only. This stages boot changes but deliberately does not reboot.
./install-linux.sh --with-gpu-unlock --gpu-unlock-target 0000:02:00.0 \
  --accept-gpu-unlock-boot-risk

# Launch a creative app after installation.
rhizome-stack creative qwen
rhizome-stack creative minimax
rhizome-stack creative wan
rhizome-stack creative cutroom

# Prepare, preview and select a local Chatterbox voice.
rhizome-stack voice-lab

# See the collection, or install the extra skills deliberately.
rhizome-stack skills list
rhizome-stack skills install --profile all --dry-run
rhizome-stack skills install --profile all

# Preview a private import before writing anything.
rhizome-stack import ~/Downloads/conversations.json --type chatgpt --dry-run
rhizome-stack import ~/Downloads/conversations.json --type chatgpt
rhizome-stack import ~/Downloads/memory.jsonl.gz --type rhizomeml
```

Ollama installation is opt-in (`--with-ollama` or the local-backend welcome
prompt), and models are selected or imported separately. On Arch/CachyOS the
installer uses pacman (including ollama-cuda when NVIDIA is detected); on
Debian/Ubuntu it runs Ollama's official HTTPS-downloaded installation script
after the user opts in. Existing installations are never updated by this path.
Hosted provider credentials are
entered on the target machine. Memory, chats, credentials, voice references,
browser profiles, model weights and host tuning records are never seeded from
the reference machine.

### TinyASR dictation (optional Linux desktop)

With a current stable Rust toolchain (Cargo on PATH or in `~/.cargo/bin`),
install the voice profile with `./install-linux.sh --with-voice --download-models`.
[Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) runs
locally on CPU. The installer builds the pinned runtime and fetches the INT4
English/Russian/Ukrainian pack and its VAD and paragraph models; inference
does not fetch anything. English is the default. Set `TINYASR_LANGUAGE=ru`
or `uk` for the other languages in this pack. Language selection is explicit,
not automatic.

For an existing installation, rerun the voice install and restart
`openwebui-audio-bridge.service`. TinyASR is the only STT engine in the stack's
voice profile. Old `STT_BACKEND=whisper` or `cohere-transcribe-2.0` settings
resolve to TinyASR without rewriting your configuration or deleting old files.
The bridge advertises `tinyasr` at `/v1/models`. In Open WebUI, select the
OpenAI-compatible STT engine pointing to the local bridge rather than the
upstream built-in recogniser.

In KDE System Settings → Shortcuts, add these commands (use the full path
under your installation root in place of `~`):

| Key | Command |
| --- | --- |
| Pause/Break | `~/.local/share/rhizome-stack/components/cohere-dictate.sh` |
| Scroll Lock | `~/.local/share/rhizome-stack/components/cohere-dictate.sh --repeat-last` |

Press Pause once to record and again to insert into the focused draft. Silence
finalises speech segments inside the same take; resumed speech continues the
transcript. Neither silence nor the stop shortcut submits the draft. This needs
PipeWire (`pw-record`), FFmpeg, curl and a working typing tool such as ydotool,
wtype or xdotool. Existing desktop bindings are not overwritten. Dictation checks
that the bridge actually used TinyASR and otherwise runs the same model locally.
The old shortcut filename is retained so existing bindings and saved text carry over.
Scroll Lock reinserts the last successful transcript without recording.
Multiline dictation and replay prefer one Wayland clipboard paste
(`wl-copy` plus ydotool or wtype); otherwise they insert line breaks with
Shift+Enter, never bare Enter. Paste leaves the transcript on the clipboard.
The focused app must support paste or treat Shift+Enter as a line break.

To update just dictation on an existing TinyASR installation, back up the
installed `components/cohere-dictate.sh` and replace it with the new copy,
preserving its executable mode. To roll back, restore that backup while not
recording. No service restart is needed. The old script can submit multiline
text accidentally, so avoid multiline dictation or replay after rollback.

For files, `components/transcribe.sh AUDIO` transcribes with TinyASR and writes
`components/transcript.txt`.

## Guides

- [First run and model verification](docs/FIRST_RUN.md)
- [Memory formats, provenance and rebuilding](docs/MEMORY.md)
- [Skills and companion projects](docs/INTEGRATIONS.md)
- [GLiNER routing advice and the Ornith workforce](docs/WORKFORCE.md)
- [ComfyUI, Qwen Image Desk, MiniMax Music 3, Video Desk and Cutroom](docs/CREATIVE.md)
- [Browser showcase: all three desks and Open WebUI media embeds](docs/SHOWCASE.md)
- [Measured reference-machine voice and GPU results](docs/REFERENCE_MACHINE_RESULTS.md)
- [Updating and troubleshooting](docs/MAINTENANCE.md)
- [Native Linux](docs/LINUX.md) · [WSL2](docs/WSL.md)
- [Changes](CHANGELOG.md) · [Known limitations](KNOWN_LIMITATIONS.md)

## Development and releases

```bash
# Keep the test environment outside the source tree.
python3 -m venv /tmp/rhizome-stack-tests
/tmp/rhizome-stack-tests/bin/python -m pip install -r tests/requirements.txt
/tmp/rhizome-stack-tests/bin/python tools/check.py
python3 tools/export_release.py --output /tmp/rhizome-stack-release
python3 tools/build_release.py --output-root /tmp/rhizome-stack-build
```

The test runner discovers every `tests/test_*.py` suite and returns a failure
if any suite fails. Node is needed for the creative JavaScript regression;
FAISS storage checks skip explicitly when its dependencies are absent.
See the [16 October hygiene follow-up](docs/HYGIENE_REVIEW_2026-10-16.md)
for the alpha.14 fixes and checks, the [18 October independent-audit response](docs/AUDIT_RESPONSE_2026-10-18.md),
the [16 October release review](docs/RELEASE_REVIEW_2026-10-16.md)
for the preceding stack capture, the [14 October hygiene review](docs/HYGIENE_REVIEW_2026-10-14.md),
the [13 October integration review](docs/HYGIENE_REVIEW_2026-10-13.md),
and the [earlier review](docs/HYGIENE_REVIEW.md).

The exporter copies only the paths in `manifests/release-files.json`, then runs
the privacy audit and SHA-256 manifest verification. Unlisted files are excluded.
Inspect the resulting manifest and diff before distributing a release.

Original glue and documentation are MIT; bundled Skills retain Apache-2.0,
and upstream patches retain their upstream terms. See [LICENSES.md](LICENSES.md).

### Security update for existing installations

The adapter now requires a generated shared secret, and the optional Jupyter
service requires its own token. Existing Open WebUI installations may retain
saved connection settings that override environment variables. Follow
[the security migration steps](docs/SECURITY_UPGRADE.md) when updating.
The installer selects Python 3.11 or 3.12; use `--python /path/to/python3.12`
when your default `python3` is newer. It rejects unsupported existing venvs
before making installation changes.

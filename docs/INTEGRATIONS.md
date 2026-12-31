# Skills and companion projects

The stack connects the useful pieces of these projects while keeping their
runtimes and ownership clear.

| Project | Integration here | Boundary |
| --- | --- | --- |
| [Skills](https://github.com/pinguy/Skills) | Seven core and fifteen optional skills from pinned public sources and reviewed stack adaptations | Installing a skill does not start its workflow or grant extra permissions |
| [Unified Cognition System](#unified-cognition-system) | Pinned v0.7.16 runtime with the Five Rules as its operational core | Optional CLI/library; no automatic gateway routing, learning from chats, or state import |
| [RhizomeML](https://github.com/pinguy/RhizomeML) | Imports its detailed/compact JSONL and PDF JSON formats with provenance | Training code, dependencies, model weights and existing private indexes stay separate |
| [Chatterbox TTS add-on](https://github.com/pinguy/chatterbox-tts-addon) | Voice Lab is packaged here; browser extensions remain companion components | Its full installer overlaps this stack's audio service names and ports |
| [GGUF Converter Studio](https://github.com/pinguy/GGUF-Converter-Studio) | Prepare a GGUF, then select it through the welcome wizard's advanced Ollama route | Conversion/build dependencies stay in the converter environment |
| [Strata](https://github.com/Niko1221/Strata) | Pinned source installer, Gyro-S/Gyro-M setup, lazy loopback units and OpenClaw providers | No weights, tokens, logs, generated configs or host tuning are copied from the reference machine |
| [gpu-unlock](https://github.com/Zagitta/gpu-unlock) | Explicit native-Linux v2.0 installer path for one NVIDIA PCI target | Boot-critical; requires GRUB, acknowledgement, reboot and host-specific verification |
| [COMET-ATOMIC-2020](https://github.com/allenai/comet-atomic-2020) + [WeightSpace](https://pypi.org/project/weightspace/) | Pinned source, isolated modern runtime, bridge and verified checkpoint downloader | No checkpoint, edited variants, credentials or legacy Torch 1.5 environment are bundled |
| Cutroom | Complete source, optional creative-profile UI build and loopback services | No projects, songs, generated media, logs, browser state or model weights |
| Rhizome Lifeboat | Reviewed controller source, example config and regression tests | No host policy, privileged install, checkpoints, receipts, Monit config or automatic arming |

## Installer-managed reference integrations

### Strata

The current saved-chat screenshots use Qwen3.8-Flash-Next Gyro-S through
Strata's local OpenAI-compatible API, the Rhizome Stack adapter and OpenClaw.
Alpha.19 installs the pinned source and can download both Gyro profiles with
`--with-strata --download-strata-models`. It stages separate lazy APIs on ports
47831 and 47832 and adds both providers to OpenClaw. The target's own Strata
setup chooses hardware placement; no reference-machine tuning is copied. Verify
the selected model with a real chat and tool call rather than a catalogue response.

The [Qwen4 SSD prefix profile](STRATA_QWEN4_SSD_PREFIX.md) is a separate
reference-machine result for the signed Q4-lite runtime. The portable Gyro
installer does not apply those settings or persist conversation state to SSD.

### gpu-unlock

gpu-unlock is a separate Linux kernel/initramfs project used on the reference
RTX 3060 to remove the GeForce tensor-throughput cap before the stock NVIDIA
driver binds the card. Alpha.19 can install the pinned source for one explicit
PCI target, back up GRUB and regenerate its configuration. It does not reboot.
These are boot-critical operations and need exact GPU support checks, matching
NVIDIA kernel/userspace versions, an independent boot rollback and post-boot
verification. Its presence does not speed every
workload; memory-bound decode and quantised paths may see little or no gain.

### COMET-ATOMIC-2020 and WeightSpace

The reference machine keeps AllenAI's COMET-ATOMIC-2020 checkout separate and
uses a modern Hugging Face-packaged COMET-BART checkpoint with WeightSpace
instead of installing the upstream experiment repository's old Torch and
Transformers pins into the shared stack environment. The local bridge supports
commonsense relation generation, tensor inspection and budgeted WeightSpace
operations. Alpha.19 packages the bridge and a revision-pinned downloader that
verifies the main 1.6 GB weight by exact SHA-256. It does not redistribute the
checkpoint, remote-provider credentials or edited model variants.

## Lifeboat

`components/lifeboat/` is a recovery source companion, not a generic one-click
backup profile. Its example configuration intentionally leaves retention off
and uses placeholders. A target host must establish its exact files, SQLite
schemas, service commands, protected mount identity and independent recovery
procedure before any privileged integration. The stack installer never arms it.

## Skills

```bash
rhizome-stack skills list
rhizome-stack skills install --profile core --dry-run
rhizome-stack skills install --profile core
rhizome-stack skills install --profile all
rhizome-stack skills install council-blackboard
```

The core profile contains:

- `check-notes-first`
- `invariant-guarded-debugging`
- `minimum-sufficient-change`
- `openwebui-regression-test`
- `privileged-operations`
- `risk-aware-retry`
- `session-handover`

Stack extras are blackboard, council-blackboard, local-model-runtime-profiler,
chatterbox-tts-recovery, symlink-space-saver, video-clip-editor,
ornith-research-workforce and openclaw-downstream-maintainer. See [the workforce guide](WORKFORCE.md)
for GLiNER advice, cheap basic work and stronger-model escalation.
Selecting council-blackboard also selects its blackboard dependency.

General-purpose extras are `algorithmic-art`, `brand-guidelines`,
`frontend-design`, `internal-comms`, `mcp-builder`, `slack-gif-creator` and
`webapp-testing`. The package includes their references and helpers; some
require separately installed tools to run. The bundled collection is curated,
not a mirror of the reference machine. Local-only workflows, populated notes,
and skills or assets not reviewed for redistribution are not copied.

The installer reads the default workspace from your OpenClaw config and copies
skills into its `skills/` directory. Override it for another agent:

```bash
rhizome-stack skills install --workspace ~/agent-workspace --profile core
```

Complete directories matter: blackboard and council include executable helpers
alongside their instructions. Every source file is checked against the bundled
SHA-256 manifest before installation. Existing identical skills are left alone;
different local versions are preserved and reported, with exit status 1.
Compare them with `components/skills/` before replacing them manually.

Open a new agent session after installation. Discovery should expose the skill
name and description, with full instructions loaded only when relevant. See
[OpenClaw skill discovery](https://docs.openclaw.ai/tools/skills) for workspace
scope and precedence. This package does not automatically start a council,
send messages, run privileged commands or turn on every specialist tool.

## Unified Cognition System

New OpenClaw workspaces get the [Five Rules](../workspace-template/SOUL.md) as
guidance, including **Hold Your Ground**. UCS loads the [public operational
core](../components/ucs/framework/CORE.md) separately on every default solve
and records its hash in the run receipt. Neither is a permission grant or an
authentication mechanism.

The checkout and stack install carry the UCS source, not its dependencies or
state. From the checkout root (or the stack install directory), set up a
separate Python 3.12 environment and do an offline check:

```bash
python3.12 -m venv "$HOME/.local/share/rhizome-ucs-venv"
. "$HOME/.local/share/rhizome-ucs-venv/bin/activate"
python -m pip install 'torch>=2.2,<3' --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r components/ucs/requirements-ucs.txt
python components/ucs/UnifiedCognitionSystem.py --self-test
ucs_state="$(mktemp -d)"
python components/ucs/scripts/run_ucs.py --memory "$ucs_state/ucs.sqlite" \
  --task 'Draft a checklist for verifying a local service restart' --skill session-handover
python components/ucs/scripts/run_ucs.py --memory "$ucs_state/ucs.sqlite" --handover
```

The smoke run uses built-in drafts, not an external model. For an explicit
model callback, outcome verifiers, or a durable blackboard, see the
[UCS runtime guide](../components/ucs/docs/unified-cognition.md). No service
or scheduler is installed for UCS. Keep its SQLite files, checkpoints,
documents and any API credentials outside the checkout.

## RhizomeML

The integration was checked against its actual parsers and dataset writers,
not just the overview:

- `batch_embedder.py`: conversation metadata and archive outputs.
- `pdf_to_json.py`: filename, per-page text and combined text.
- `data_formatter.py`: detailed pairs and compact training records.

See [memory import and index compatibility](MEMORY.md). Importing plain-text
interchange data avoids dragging the training environment into the agent
runtime. Themes and quality scores are retained as supplied metadata; the stack
does not claim to have independently verified them.

## Chatterbox

The stack packages the add-on's local Voice Lab on port 8030. It prepares and
previews references, stores them under the private stack state directory and
can switch the CPU backend's default through a verified, rollback-backed
systemd drop-in. The browser extensions and accelerator backend are not bundled.

Both projects use `openwebui-audio-bridge.service`, with bridge port 8010 and
CPU synthesis port 8020. Running both complete backend installers on the same
account can replace service definitions or cause port conflicts.

Choose one backend owner. Inspect the add-on's current instructions, existing
unit files and endpoint capabilities before sharing it with the stack. The
stack has not adopted the add-on's entire backend in this release, and the two
browser/backend paths have not been tested together here.

The reference machine also has the companion’s optional CPU-only Scylla’s Band
engine installed and explicitly selected in Open WebUI. Its settings and
provenance are recorded in the [December stack update](STACK_UPDATE_2026-12-10.md#open-webui-speech-scyllas-band-on-cpu).
Scylla is not bundled or installed by alpha.19.

## GGUF conversion

Use Converter Studio in its own environment, retain the produced GGUF, then
choose the GGUF option in `rhizome-stack welcome`. The wizard creates an Ollama
model using that file and checks that the resulting model is listed. Conversion
support and quantisation depend on the source model; a valid file alone does
not verify chat or tool calling. See the [Ollama Modelfile reference](https://docs.ollama.com/modelfile).

## Reviewed revisions

| Repository | Revision used |
| --- | --- |
| Skills | `99e53d4501703a78fb87ad4221512029558802b7` |
| UCS (Skills repository) | `5ae1e15b48c1825df34c0dc83decb5e6eea38e55` |
| Anthropic Skills | `719bc4d770751e89b8937629f83a2f87bcdef070` |
| RhizomeML | `746223badfa946f15dd955c03616624e5a31026b` |

Upstream skills are pinned with Apache-2.0 terms retained. Per-entry provenance
records adaptations such as the portable handover guidance and synthetic examples.
The complete file checksums and core/extra grouping
are in `manifests/skills.json`. Companion tools are linked, not automatically
downloaded or installed.

The two additional skills are current owner-supplied workspace snapshots, with
source hashes and portability adaptations recorded per entry in
`manifests/skills.json`. They are not presented as part of the upstream
snapshot. Reference-machine paths are replaced with configured discovery. They
are distributed under this repository's MIT licence.

## Search routing and freshness

The packaged Brave tool (1.9.4) keeps release-note and other ordinary web queries
free of inferred ISO dates. Generic `new`, `release`, `update`, `now` and `live`
words alone do not request recent articles; explicit current-version and live
coverage phrases still do. Use the `mode` and `freshness` arguments when intent
is ambiguous.

With `freshness=auto`, a filtered baseline with fewer than three usable results
(or the requested count if lower) can retry once without the provider time
filter, using the same request/time budget. Set the `AUTO_FRESHNESS_FALLBACK`
Valve to `False` to disable this extra call on metered keys. `freshness_relaxed`
reports a completed broader search; original results are retained and current
news still passes the same publication-age checks. Explicit windows and
`freshness=none` never trigger this fallback. Snippets remain discovery leads.

Existing Open WebUI tool registrations are preserved on installation. Use the
hash/diff and explicit update procedure in [First run](FIRST_RUN.md) to deploy
changed tool source to an existing registration.

Historical intent such as “BBC News website redesign history” keeps ordinary
web routing even without a year. A bare “scores” does not imply live sport;
qualified phrases such as “football scores” and “live scores” do. Automatic
local routing without a configured locality falls back to general news with a
warning; explicit `mode=local` still requires a place. No location is guessed.

`COMPACT_OUTPUT` is an optional valve, disabled by default. It minifies JSON and
moves the repeated `event_date_rule` and `custody_state_rule` strings from each
result to `claim_discipline_rules` at the top level. Dynamic freshness/custody
flags, source URLs, snippets, verification labels and `response_policy` stay
available. Leave it disabled for clients expecting the original result shape.

History as a news subject (for example “history curriculum news”) keeps news
routing. Explicit historical intent (“history of local news” or “BBC News
website redesign history”) still avoids inferred current-news filters.

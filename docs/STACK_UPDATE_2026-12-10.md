# Reference-stack update — 10 December 2026

This is a sanitised account of local integration receipts, **not a new installer
release or a clean-machine acceptance result**. The alpha.19 package pins and
installer defaults remain unchanged. No private configuration or runtime data is
included here.

## Qwen4 through Strata

The reference OpenClaw deployment uses `strata/qwen4:35b-a3b-q4_K_M` as its first
fallback and supervised coder sous-chef, with `strata-s/gyro-gyro-s` as second
fallback. A supervised Qwen4 shift completed without fallback. The configured
primary remains separate; fallback does not mean replacing it permanently.

Qwen4 stays on Strata, not Ollama, with **524,288 tokens (512K)** configured.
Catalogue/health confirmation of this ceiling is not a full 512K prompt stress
test and is not a guarantee of throughput at that length.

## Dreaming

Quiet-day exploration, the Five Rules promotion gate and diary generation were
moved from a retired Ollama model alias to Strata's OpenAI-compatible API.
Thinking was disabled for these bounded generation jobs; strict JSON-schema
output was used for the gate. Existing privacy checks, exact-key coverage and
fail-closed promotion safeguards were preserved.

Generation-only checks produced a 489-word exploration and a 200-word diary
sample. A real diary cron completed in 6.491 seconds, wrote one entry and reset
its consecutive-error count from five to zero. This demonstrates that local
execution path, not improved memory quality or BPPF performance.

## Open WebUI: direct inference versus the agent route

The reference deployment now offers **Qwen4 (Strata Direct)** alongside its
existing OpenClaw-backed Qwen4 entry:

| Route | Purpose | Observed behaviour |
| --- | --- | --- |
| Open WebUI → Strata | Direct model conversation | Native thinking display and timing statistics |
| Open WebUI → adapter → OpenClaw → Strata | Agent-backed work | Aggregate usage retained; native reasoning/timing fields lost at the bridge |

Strata already supplied the fields and Open WebUI 0.11.0 could parse them; no
frontend patch was needed. The local direct entry used Strata's advertised
`gyro-coder-l` compatibility alias to avoid collision with an Ollama Qwen4 ID.
That alias is deployment-specific: verify the served model and context in the
provider catalogue before reusing it. Direct inference does not inherit the
OpenClaw agent's tool execution or memory orchestration.

A saved and reloaded Chrome chat retained the thinking item and native telemetry:

- Prompt processing: **1,682.5 tokens/s**.
- Generation: **62.2 tokens/s**.
- Speculative drafts accepted: **3 of 5**.
- GPU expert-cache hit rate: **92.9%**.

These are one canary's provider-reported statistics, not repeated benchmark
medians. Compared route requests had different prompt sizes (28,467 tokens via
the agent bridge; 11,524 direct), so they do not establish a controlled speedup
ratio. No engine tuning flags were changed for this integration.

## Open WebUI speech: Scylla’s Band on CPU

The live Open WebUI TTS selection was checked on 10 December: it explicitly
selects **Scylla’s Band**, not the bridge’s Chatterbox-Nano default. Speech stays
on CPU so it does not take VRAM from Strata or the creative models.

| Setting | Reference deployment |
| --- | --- |
| Open WebUI TTS engine | `openai` (API compatibility, not a remote OpenAI speech request) |
| API base URL | `http://127.0.0.1:8010/v1` — shared local audio bridge |
| Model field | `tts-1` — compatibility label, not the underlying model identity |
| Voice | `ink` |
| Additional request parameters | `{"engine":"scyllasband","language":"en_gb"}` |
| Backend | Scylla’s Band `v4-20261106`, LiteRT/XNNPACK, CPU-only |
| Backend endpoint | `http://127.0.0.1:8022` |
| Output | 24,000 Hz, mono |
| Reference-machine threads | 28; a local setting, not a universal optimum |
| Lifetime | Starts on demand; exits after 1,200 seconds idle |

Use the bridge credential configured on your own installation; no credential,
voice recording or model weights are included here. These settings require the
Scylla-capable companion bridge; they do not add Scylla support to the older
portable bridge by themselves.

Live backend health reported `device=cpu`, `gpu_enabled=false`, `backend=litert`
and `default_voice=ink`. The bridge was healthy and exposed Scylla as available.
This update checked configuration and health, not a new audible browser test.
Earlier integration acceptance measured a warm 7.424-second WAV generated in
0.750 seconds and a cold on-demand bridge request in 4.756 seconds. Those are
historical single-canary measurements, not fresh benchmarks or cross-machine
performance guarantees. Open WebUI receives a complete WAV per API request;
this is not genuine incremental audio streaming.

The bridge still chooses **Chatterbox-Nano** when no engine is specified. That
is a default-selection rule, not automatic failover from a failed Scylla request.
The portable stack already includes Chatterbox-Nano CPU service code, Voice Lab
and a downloader for `ResembleAI/chatterbox-nano`; Scylla’s Band is a separately
installed reference-machine integration, **not an alpha.19 installer feature**.

Source/provenance from the integration receipt:

- [Scylla’s Band upstream](https://github.com/lowkeytea/scyllasband), revision
  `1b8482fee277c1e864d46f3a9983a59b3bf29203`.
- Model bundle: `spybyscript/scyllasband`, revision
  `b0fe862261f24923fe94eb5527e5e4f64285c93a`.
- [Chatterbox TTS companion](https://github.com/pinguy/chatterbox-tts-addon),
  reviewed integration revision `4e286833163295327353b33c77437cf8bed619a0`.

Do not install both projects’ complete audio backends over one another: they
share service names and ports. See [integration ownership](INTEGRATIONS.md#chatterbox).

## Evidence and remaining boundaries

Local source receipts: `qwen4-openclaw-dream-routing-20261210/REPORT.md` and
`openwebui-qwen4-strata-direct-20261210/REPORT.md`. These are receipt identifiers,
not bundled private logs. Their findings are summarised here; private databases,
chat contents and rollback material are intentionally excluded.

The preference is one shared, newest **compatible and tested** engine for both
models. The reviewed receipts do not establish completion of engine consolidation;
Control's version must not be confused with the inference engine version.

Portable installer migration of these Qwen4/dreaming/direct-connection defaults
still requires pinned dependencies, parameterised configuration and disposable
Linux/WSL acceptance. Today's reference-machine results must not be presented as
proof that alpha.19 installs those newer routes.

The [BPPF Cognitive Objective](BPPF.md) is a separate proposed evaluation/training
framework for this stack. It was not used to produce or score these measurements.

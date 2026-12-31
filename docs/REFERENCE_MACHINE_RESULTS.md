# Reference-machine results

Rhizome Stack is developed on an ageing HP Z440 rather than a laboratory
cluster. That constraint is useful: it forces the stack to treat memory,
bandwidth, model lifetime and recovery as first-class engineering problems.

This page records measured results from the author's machine. They are not
minimum requirements, clean-install acceptance, or promises that another
machine will reproduce the same numbers. Model weights, private data, host
configuration and tuning records are not included in this repository.

## The box

- HP Z440 workstation
- Intel Xeon E5-2673 v4: 20 cores / 40 threads
- 64 GiB ECC DDR4 across all four memory-controller channels
- NVIDIA RTX 3060 12 GiB plus GTX 1660 6 GiB
- NVMe system/model storage plus a SATA SSD data volume

The December 2026 memory upgrade mattered more than the sideways CPU swap. A
real local Gyro-S worker left about 20 GiB available instead of roughly 6.3 GiB
on the previous 39 GiB configuration, with essentially no compressed-swap use.
A 40-thread memory-copy harness measured about 33.6 GiB/s aggregate DRAM
traffic. This is a capacity-and-bandwidth machine, not a high-end compute box.

## Voice without occupying either GPU

The voice path deliberately keeps speech off the GPUs. As checked on
10 December, Open WebUI explicitly selects Scylla’s Band (LiteRT/XNNPACK,
CPU-only, `ink`/`en_gb`, 24 kHz mono). See the
[current speech setup](STACK_UPDATE_2026-12-10.md#open-webui-speech-scyllas-band-on-cpu).
The portable voice option and bridge’s engine-less default remain Chatterbox:

- Chatterbox-Nano TTS runs CPU-only and starts on demand;
- the reference recogniser now runs Parakeet TDT 0.6B v3 INT8 on CPU with
  TinyASR as fallback (see the [31 December recovery snapshot](../reference/voice/README.md));
- the TTS process stays warm for follow-up requests, then exits after its
  configured idle window; and
- the OpenAI-compatible bridge lets Open WebUI and OpenClaw share the same
  local services.

The reference deployment uses 19 participating Torch/BLAS threads for
Chatterbox and one inter-op thread. The portable service keeps paths and voice
references target-local. This repository contains service code and setup—not
the author's voice reference, model weights or machine-specific drop-ins.

The important result is architectural: voice remains available without taking
VRAM away from chat, image or video work. The live voice model was not changed
or restarted for this documentation update.

## Local language-model inference

The reference machine runs models larger than either GPU by treating VRAM, RAM
and NVMe as a hierarchy rather than pretending every weight must remain on one
card.

| Workload | Measured result | Placement |
| --- | ---: | --- |
| Strata Gyro-S decode | 40.4 token/s median | RTX 3060 only |
| Strata Gyro-S with GTX 1660 assisting | 35.4 token/s median | Rejected: slower than the single-GPU placement |
| Strata Gyro-Coder-L decode | 20–23 token/s | RTX 3060 main cache plus GTX 1660 helper cache |
| MiniCPM v4.6 decode | 136.57 token/s | RTX 3060, fully GPU-resident |
| Qwen4 MoE decode, tagged 35b-a3b (Rhizome's own runtime) | ~64 token/s median (63.0 / 72.5 / 63.8, three runs) | RTX 3060 hot tier (~11.3 GiB resident) plus RAM/NVMe tiers |

The Gyro-S expert pack is about 25.8 GB. In the measured configuration Strata
kept roughly 5.43 GiB of hot experts in RTX VRAM, about 12 GiB in a resident RAM
tier and the remainder on NVMe-backed storage. Recent requests observed roughly
87.5–90.9% expert-cache hit rates. This is why bandwidth, cache policy and
working-set shape matter as much as raw FLOPS.

The mixed-GPU results also supply a useful negative result: a second GPU is not
automatically faster. Gyro-S regressed when the display-class GTX 1660 joined
the hot path, so that helper is disabled for Gyro-S. Gyro-Coder-L has a larger
working set and benefits from the extra cache. Placement is selected from
measurements, not from the number of visible CUDA devices.

## Rhizome herself: Qwen4 35B-A3B MoE

The assistant that answers messages on this stack runs as
`qwen4:35b-a3b-q4_K_M` (36,981,025,364 bytes, Q4_K_M, 1M-context GGUF) under
the Strata q4_lite engine. Measured decode is ~64 token/s median on the RTX
3060, with ~11.3 GiB of the model resident in VRAM at the time of writing and
the remainder spread across the RAM and NVMe tiers, the same hierarchy described
above.

One naming caveat, recorded because this repo records naming caveats: the tag
says "35b" but Ollama's own metadata reports 56.4B parameters, and the 37 GB
file size at Q4_K_M is consistent with the metadata rather than the tag. The
claims below therefore rely on the measured active-parameter behaviour, not on
the tag name.

Why a 2016-vintage Xeon E5-2673 v4 still holds up here:

- **The model is sparse, not dense.** The A3B naming denotes roughly 3B active
  parameters per token. Decode speed is bounded by the bandwidth of the *active*
  weights, not the file size, so the machine behaves like a much smaller dense
  model during generation.
- **Bandwidth, not FLOPS, is the decode bottleneck.** The E5-2673 v4 platform
moves ~33.6 GiB/s aggregate DRAM traffic (measured above); the RTX 3060 adds
~360 GB/s of VRAM bandwidth for the hot tier. Old server DDR4 plus a consumer
GPU is a reasonable decode pipe for a sparse model.
- **Placement is measured, not assumed.** The same rule that rejected the GTX
  1660 for Gyro-S applies here: the hot tier lives wherever the measurements say
  it is fastest, and the rest waits in RAM/NVMe behind an expert cache.

The honest boundary: ~64 token/s is one machine, one engine version (Strata
q4_lite 0.1.93), one quantisation, decoded on 2026-12-24. It is a reference
result, not a promise, and prompt processing, long-context behaviour and
throughput under concurrent load are separate measurements this section does not
claim.

The [30 December Qwen4 update](STRATA_QWEN4_SSD_PREFIX.md) records the later
0.1.97 deployment. Matched tests found a 5–9% decode loss versus 0.1.94, but SSD
prefix restoration made a measured long-conversation reload 27% faster to
first token. These are different metrics; the earlier ~64 token/s result
remains a historical observation, not the current baseline.

## Image and video GPU hand-off

The same GPUs also run the optional creative stack. Rhizome Stack therefore
serialises ownership instead of hoping multiple large runtimes will coexist:

1. verify that the current Ollama or Strata allocation is idle;
2. unload only the allocation owned by the request path;
3. start the required ComfyUI profile;
4. validate and retain the generated media; and
5. release ComfyUI and restore only the chat allocation that was handed off.

Measured examples on the reference box include:

- WAN 2.2 image-to-video loading about 9.96 GB on the RTX 3060 while offloading
  about 1.86 GB; selected text-to-video VAE decode also made useful use of the
  GTX 1660;
- MiniMax H3 text/vision conditioning falling from 153.3 seconds on CPU to
  46.6 seconds on a cold GPU path and 10.1 seconds warm, with encoder VRAM
  purged before the video model loads; and
- Qwen image generation, MiniMax Music, WAN video and H3 video completing
  through saved Open WebUI chats with their generated files retained.

These are reference-machine acceptance results. Clean native-Linux and WSL2
installations, driver compatibility and every optional model still need their
own real-path checks.

## GPU unlock: measured, gated, and not universal

On the supported RTX 3060, the separately packaged `gpu-unlock` path increased
matched FP16/BF16 matrix throughput by roughly 76–81% over the stock state while
control paths stayed flat. That is a machine-specific measured result—not a
general NVIDIA claim.

The installer keeps this path outside ordinary profiles. It requires native
Linux, one exact PCI target, an explicit boot-risk acknowledgement, a preserved
GRUB rollback and a separate reboot performed by the operator. It never treats
"Linux still boots" as proof that the full Rhizome stack recovered.

An experimental mixed-GPU peer-memory/VRAM-sharing investigation is deliberately
absent from these results: recovery preflight and stock-path baselines existed,
but the live peer-memory trial was not completed. An unfinished experiment is
not a feature.

## What the measurements support

- CPU voice is a good trade when VRAM is the scarce shared resource.
- Large local MoE models can be practical on consumer GPUs when expert weights
  move through a measured VRAM/RAM/NVMe hierarchy.
- More hardware is not automatically more speed; workload-specific placement
  wins over symmetrical-looking configuration.
- GPU ownership, idle unloading, rollback and real-path verification are part
  of performance engineering, not administrative extras.
- Negative results belong in the record. They prevent the next person from
  repeating attractive but slower configurations.

See [Integrations](INTEGRATIONS.md), [Open WebUI local media](OPENWEBUI_MEDIA.md)
and [Known limitations](../KNOWN_LIMITATIONS.md) for the portable setup and its
safety boundaries.

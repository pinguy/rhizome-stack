# Licensing and provenance

Rhizome Stack is a packaging and integration project, not a claim of original
authorship over OpenClaw, Open WebUI or the other projects it connects.

| Material | Licence | Upstream |
|---|---|---|
| Original installer, wizard, importers, glue and documentation | MIT (`LICENSE`) | This repository |
| Cutroom UI, backend, workflow adapters and renderer | MIT (`LICENSE`) | Original Rhizome Stack material; Slopus informed product study only, no source/assets copied |
| Rhizome Lifeboat controller and retention source | MIT (`LICENSE`) | Original companion source at the pinned revision in `manifests/versions.json` |
| `patches/openclaw/` and OpenClaw-derived integration behaviour | MIT | https://github.com/openclaw/openclaw |
| `patches/open-webui/` and Open WebUI-derived modifications | Open WebUI multi-licence terms | https://github.com/open-webui/open-webui |
| Chatterbox integration and upstream source installed at runtime | MIT | https://github.com/resemble-ai/chatterbox |
| TinyASR runtime and quantised models (optional; not bundled) | Apache-2.0 | https://github.com/dkaraush/tinyasr and https://huggingface.co/TelegramMessenger/TinyASR |
| Silero VAD (downloaded for TinyASR) | MIT | https://github.com/snakers4/silero-vad |
| Ollama integration | MIT | https://github.com/ollama/ollama |
| Skills vendored from `pinguy/Skills`, including the adapted handover skill | Apache-2.0 (`third_party/skills-LICENSE`) | https://github.com/pinguy/Skills |
| General-purpose extras, with synthetic-example adaptations where noted | Apache-2.0 (each skill’s `LICENSE.txt`) | https://github.com/anthropics/skills |
| Owner-supplied `ornith-research-workforce` and `openclaw-downstream-maintainer`, with stack adaptations | MIT (`LICENSE`) | Owner-supplied archive; per-entry provenance in `manifests/skills.json` |
| UCS v0.7.16 runtime, framework, docs and tests | Apache-2.0 (`components/ucs/LICENSE`) | https://github.com/pinguy/Skills at the `ucs_git` pin in `manifests/versions.json` |
| Optional GLiNER2 library and GLiNER2.5-Decide weights | Apache-2.0 upstream terms; weights are not bundled | https://github.com/fastino-ai/GLiNER2 and https://huggingface.co/fastino/GLiNER2.5-Decide |
| ComfyUI installed at runtime | GPL-3.0 | https://github.com/Comfy-Org/ComfyUI |
| ComfyUI-GGUF installed at runtime and one-line compatibility patch | Apache-2.0 | https://github.com/city96/ComfyUI-GGUF |
| DiffSynth-Studio installed at runtime for MiniMax H3 | Apache-2.0 | https://github.com/modelscope/DiffSynth-Studio |
| MiniMax H3 NF4 and processor files | Upstream repository/model terms; weights are not bundled | https://huggingface.co/DiffSynth-Studio/MiniMax-H3-NF4 and https://huggingface.co/MiniMaxAI/MiniMax-H3 |
| Optional external Real-ESRGAN NCNN/Vulkan executable and models | Upstream terms; not downloaded or bundled by this stack | https://github.com/xinntao/Real-ESRGAN |
| Qwen Image 2.1 model files | Qwen Research licence; weights are not bundled | https://huggingface.co/Comfy-Org/Qwen-Image-2.1 |
| Qwen Image 2.1 Uncensored GGUF | Repository terms; weights are not bundled | https://huggingface.co/abenzerps/Qwen-Image-2.1-Uncensored-GGUF |
| WAN Rapid GGUF and supporting WAN/UMT5 model files | Upstream repository/model terms; weights are not bundled | https://huggingface.co/befox/WAN2.2-14B-Rapid-AllInOne-GGUF and supporting repositories in `manifests/creative-models.json` |
| MiniMax Music 3 ComfyUI model files | Apache-2.0 repository terms; weights are not bundled | https://huggingface.co/Comfy-Org/MiniMax-Music-3 |
| sentence-transformers/all-MiniLM-L6-v2 | Apache-2.0; weights are downloaded separately | https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 |
| Strata source installed at runtime | MIT | https://github.com/Niko1221/Strata |
| gpu-unlock source/packages installed at runtime | GPL-2.0-only plus retained NVIDIA/CMP notices | https://github.com/Zagitta/gpu-unlock |
| COMET-ATOMIC-2020 source installed at runtime | Apache-2.0 | https://github.com/allenai/comet-atomic-2020 |
| WeightSpace Python package | Apache-2.0 | https://github.com/leofmarciano/weightspace |
| `mismayil/comet-bart-ai2` checkpoint | AFL-3.0 model-card tag; weights downloaded separately | https://huggingface.co/mismayil/comet-bart-ai2 |

The upstream Skills snapshot is pinned to a full commit and every bundled skill file is
SHA-256 checked by `manifests/skills.json`. Keep the complete directories and
their Apache notice together when redistributing them. The original MIT grant
does not relicense those upstream files. Per-entry provenance/licence fields
override the manifest-level upstream defaults for adapted skills and skills
from other sources.

RhizomeML is a companion pipeline. The stack reads its JSON/JSONL interchange
formats; it does not bundle its training code, dependencies or private indexes.
The reviewed source commit and integration boundary are in
[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

Exact upstream notices retained by this distribution are under `third_party/`.
The installer downloads upstream packages instead of republishing complete
package trees or model weights. Hash-guarded patches do not change the licence
of the upstream material they modify.

Open WebUI's current licence includes a branding condition. This project does
not remove or replace Open WebUI branding.

Creative model names containing “Uncensored” or “NSFW” are upstream labels,
not licence classifications. The download manifest records exact repository
revisions; check those revisions' model and derivative terms separately from
this repository's MIT licence. This document is not a licence-clearance audit.

# Experimental handover: image-triggered recall

**State:** standalone, opt-in research branch. No gateway, installer defaults,
active memory slot or dream schedule changed. No private photographs, memory
records, SQLite databases or weights belong in the distribution. The public
fixture archive contains four invented written episodes; it is not evidence
about anybody's biography.

## What was already there

The text plugin supplies memory_search / memory_get backed by FAISS; the
archive query utility provides local model resolution, citations, attribution
risk and snippets. Existing image understanding can describe an image but is
not by itself an index of experiences. A targeted search of handovers, skills,
experiments, the late-December diary/dream files and hybrid memory recall found
earlier conceptual work on associative retrieval but no running visual-memory
prototype in those sources. This is not a claim that no earlier discussion
exists. The reference installation uses MiniLM-L12 on CPU; the portable stack
normally uses L6. No same-dimension cross-model comparisons are valid.

## Measurements

Linux, 62 GiB RAM, RTX 3060 12 GiB and GTX 1660 6 GiB visible. The encoder
ran on CPU using Python 3.12, torch 2.13, torchvision 0.28. Each row below
used the same four stored references, four different-view positives, one
exact repeat and one held-out similar negative. Default 0.72 threshold,
no tuning of individual cases. Sample sizes are too small for general rates.

| Method | Exact repeat | Different views: top-1 | Wrong candidate on negative | Relevant returned visual records | Median warm image query |
|---|---:|---:|---:|---:|---:|
| Inferred class labels only, token coverage | 1/1 | 0/4 | 0/1 | 1/1 | 24.2 ms |
| Visual cosine | 1/1 | 3/4 | 0/1 | 4/4 | 27.8 ms |
| Combined, including owner-cue route | 1/1 | 3/4 | 0/1 | 4/4 | 25.1 ms |

The encoder import/load took 4.66 s; the benchmark process peaked at 848 MiB
RSS. No demo/encoder/archive process appeared in the NVIDIA compute-process
sample during recall (no observed GPU allocation; not whole-machine VRAM).
An MCP server and its cold archive subprocess sampled at about 885 and 1,055
MiB RSS respectively; do not sum those readings as unique physical memory.

Cross-view successes: a second photograph of a mural, the opposite camera in
a stereo calibration pair and a second 1969 Apollo 11 photograph. A photo
from the different Apollo 12 landing site triggered no candidate. The small
box embedded in a cluttered scene was **missed**. Zero asserted identities
is a property of the output contract; zero false candidates on *one* negative
is not a validated false-recognition rate. Historical lunar scenes exercise
cross-photo recall, not 80-year changes to a terrestrial landmark.

**End-to-end:** the independent stdio client sent a held-out Apollo 11 photo.
Its top reference's owner cue recalled the synthetic checklist episode about
a spare blue binder (1/1 relevant text, plus one candidate photo). A
plain-language caption sent directly to the same archive returned no episode
at 0.35. The image-only mode returns no written episodes by design. The label
baseline above is not a general evaluation of modern captioning models. After
starting a new server, a text query returned both the stored photo and that
episode. The independent client checked the URI, numeric plugin reference,
shared budget, rejected path traversal, and unchanged record count. First
end-to-end run: 20.57 s cold image call; 16.54 s text call after restart. The
archive subprocess reloads MiniLM on each call: the millisecond timings above
are **not** latencies for retrieving a written episode.

## Decisions, failures and next shift

- An initial weighted average suppressed the correct historical match when
  the labels disagreed. Keep strong visual evidence independently; replaying
  the same benchmark changed combined different-view hits from 2/4 to 3/4.
  This adjustment used the evaluation set; collect a new holdout before
  drawing comparative conclusions.
- A local capability-checked VLM caption attempt timed out at 90 s. No VLM
  caption score is claimed. The plain-language baseline is supplied with the
  demo, not misrepresented as live VLM output.
- A hand-guessed historical image URL failed. Fixture setup uses verified NASA
  asset IDs, multiple actual photos and pinned hashes, not greyscale filters.
- One-layer cue propagation is intentionally conservative. Weak lexical text
  recall, no large-gallery speed/accuracy study, no open-world calibration,
  and no prospective test on independently annotated autobiographical episodes.
  Exact-pair vetoes don't generalize to other views. Classifier tags can be
  wrong. No automated writes to dreaming, diary or handover.
- Regression commands and model setup: [architecture and runbook](VISUAL_MEMORY.md).
  The store suite uses an independent synthetic encoder contract and distinct
  vector dimensions to test persistence across replacement, not a claim that
  a second trained encoder has been deployed.
- **Ownership:** research branch only. **Protected:** production archive, active
  plugin, original images and user notes. No migration or background service.
  Next shift: rerun the offline demo; add a blind, owner-approved test set
  of same-location/different-era pairs and architectural lookalikes before
  changing thresholds. Profile the archive reload before enabling interactive
  use. Rollback by disconnecting the experimental stdio server.

**Verification record:** an independent read-only reviewer ran the 10 store
tests and checked the real-photo and MCP outputs. The reference branch ran
all 20 stack suites successfully. Exported allow-list tree: 328 files,
release verifier and privacy audit passed. The exported demo itself was tested,
not just the development copy. No live MCP configuration was activated.

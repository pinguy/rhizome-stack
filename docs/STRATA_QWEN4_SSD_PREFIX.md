# Qwen4 on Strata: SSD prefix reuse and mapped weights

**Reference deployment, 30 December 2026:** RTX 3060 12 GiB, Xeon E5-2673 v4,
64 GiB RAM, SATA SSD for checkpoints, signed Strata Q4-lite 0.1.97 and
Control 0.1.98, Qwen4 Q4_K_M. This is not a change to the portable Gyro
installer. It uses existing [Strata](https://github.com/Niko1221/Strata)
features; no Basalt code or Blackwell kernels were needed.

## What changed

- Memory-map the host experts and PLE backing instead of pinning the expert
  complement. Keep ranked and adaptive GPU expert placement. The pinned
  profile repeatedly tripped the swap-growth guard on cold starts; a capped
  8 GiB pinned tier also failed under cold sustained decode. File-backed
  placement can slow down when other workloads evict its pages.
- Raise the configured VRAM reserve from 512 to 768 MiB. Keep streamed INT8 KV,
  16,384 GPU-resident KV cells, the 524,288 configured context ceiling, the
  speculative policy, adaptive swap lag 2, overlap off, and 600 s idle unload.
- Persist native conversation checkpoints on graceful model unload. Disable
  timed between-turn writes; normal eviction may still write earlier. An
  abrupt stop may lose the latest turn, but a fresh process can restore a
  previously saved checkpoint.

## What was measured

| Check | Result |
| --- | --- |
| One matched production cold reload pair, ~18K input | First token **25.54 → 18.54 s** (27.4% faster), with the exact same expected response |
| Genuine disk restoration | Fresh engine read a stored 17,815-position state in **1.17 s** and reused **16,384** positions; uncached control reused zero |
| Save cost for that state | About **391 MiB**, **1.10 s** capture/write, **3.44 s** total unload |
| Correctness | Production text, exact tool-call arguments, image recognition and a real OpenClaw Gateway turn passed |
| Capacity | Isolated **125,033-input-token** retrieval passed at **66.60 s** to first token; the configured 524K ceiling is not a validated usable limit |
| Resources | Monitored mapped-production canaries stayed at or above **797 MiB** free VRAM and **40.7 GiB** available RAM; peak GPU **62°C / 138 W**, peak net zram growth **240 MiB** |

The live result is one pair, not a latency distribution, and the SSD timing
is elapsed restore time rather than raw uncached media throughput. A separate
isolated SATA test restored 40,964 positions after a fresh Control process
started. An early-diverging prompt in the isolated restart tests matched no
prefix and returned the correct independent answer.

Matched ABBA tests with mapped weights, the same settings and 384 generated
tokens per sample found **5–9% lower median decode** on 0.1.97 than 0.1.94
across short prose, an inventory prompt and a reasoning stream. The reasoning
probe produced no visible answer within its budget; it was not a quality test.
There was no universal 65 → 53 tok/s drop, and the SSD change did not recover
raw decode speed. The newer build was retained for its streamed-KV verifier
guards. Smaller KV formats saved memory but slowed prefill by 11–18%; shifting
VRAM between KV and experts gave no repeatable speedup. Expert-transfer
overlap moved median decode from 52.65 to 52.90 tok/s in the tested workload
while increasing first-token latency. Those settings were left alone.

## Reproducing the profile on a compatible installation

Back up the existing signed Q4-lite profile. Check the installed engine
supports these flags before using them; the portable source-based Gyro profiles
are not equivalent. This is a delta to the existing Qwen4 profile, not a
complete launch command.

1. Remove `--resident-experts`. Set both the Control profile's
   `vram_reserve_mib` and the engine's `--vram-reserve-mib` to `768` for
   this hardware. Do not append duplicate options.
2. Add these engine arguments, replacing the example directory with an
   absolute path on the intended SSD:

   ```text
   --mmap-experts
   --ple-io mmap
   --conversation-spill-dir /path/to/private-ssd-cache
   --conversation-spill-mib 2048
   --conversation-spill-persist
   --conversation-spill-idle-s 0
   ```

   Use a service-owned directory with mode `0700`. Checkpoint files contain
   private conversation state; don't share the directory across users or
   include it in source control. The 2 GiB native cap bounds checkpoint data,
   not its age; these settings don't expire it by time.
3. At an idle point, compare an uncached synthetic request against the same
   prefix after a confirmed graceful unload and reload. Check the actual
   restored and reused positions, expected output, first-token latency,
   checkpoint size and save time. Include a divergent prompt and, separately,
   a new service process. Watch swap growth and actual free VRAM throughout;
   don't substitute a configured reserve for observed headroom. Compare warm
   decode separately and retain the existing startup and resource guards.

**Rollback:** At an idle point, restore the backed-up profile (or reverse only
these edits if the profile has since been updated), restart only its service,
and verify readiness plus a real inference request. Retire the private
checkpoint directory separately once the service no longer uses it. There
was no driver, kernel or binary change in the reference deployment.

# Reference voice recovery source

This tree backs up the reference machine's CPU speech-to-text implementation
as verified on 31 December 2026. It is **not** the optional voice profile
installed by the portable stack, which still ships TinyASR. Nothing in this
tree is installed or enabled by that installer.

## Restore to a private staging directory

1. Copy this tree outside the checkout. Restore the previous model files and
   adapted weights from your local backup, or fetch a pinned upstream version
   explicitly. Keep your existing installations, settings and service
   limits. Do not replace a working bridge or its service unit just to try
   the snapshot.
2. Use Python 3.11 or 3.12 and FFmpeg. For the bridge, use its own Python
   environment with Flask and Requests. The [Parakeet INT8 export][parakeet]
   requires its three ONNX graphs, `tokens.txt`, and the [Silero model][vad]
   in one directory. The reference worker used `sherpa-onnx==2.0.4` in a
   separate CPU-only environment on a Broadwell Xeon with AVX2 (no AVX-512).
   Match the individual SHA-256 digests below before use. Keep the TinyASR
   shared library and weights together (see the portable
   [TinyASR installer](../../tools/install_tinyasr.py) for layout).
3. Copy the two `TTS_SST/*.example.json` files to the same names without
   `.example`. Fill in the absolute interpreter and model paths. Restore
   your private correction rules locally if available; the example has
   none. Model-specific context and weights do not transfer between engines.
4. For switch checks, provide local synthetic WAVs under
   `state/tinyasr-quality/fixtures/`: `hold-numbers.wav` must contain
   speech, `hold-silence.wav` must be silent, and `hold-pauses.wav` must have
   two spoken passages with a paragraph-length gap. For scoring, add
   `references.json` mapping each WAV filename to its exact transcript
   (an empty string for silence). Use only audio explicitly approved for
   this comparison. Do not copy fixture audio, references or reports to Git.
5. Run the commands below from the staged copy. The selector follows the
   profile on the next take without restarting the bridge. A failed
   preflight does not change the selector. Decoder failure retries TinyASR
   without changing the selection; recognised silence does not trigger
   fallback. The bridge ignores the client model label and returns the
   requested and actual backend. For an HTTP canary use a spare loopback
   port (`AUDIO_BRIDGE_PORT`), a non-default `BRIDGE_API_KEY` and one
   approved clip sent to `/v1/audio/transcriptions`. Do not expose the
   reference bridge on a network interface.

```bash
python3 TTS_SST/sttctl.py status
python3 scripts/stt_quality.py parakeet tinyasr --output state/comparison.json
python3 TTS_SST/sttctl.py use tinyasr
python3 TTS_SST/sttctl.py rollback
```

The desktop toggle uses Pause/Break to start and stop; the separate Scroll
Lock listener replays the last transcript. Test both on an isolated text
editor before reattaching the existing shortcuts. Paragraphs must be pasted
as text and neither silence nor transcription may submit the draft. The
popup and Open WebUI use the bridge; explicit Telegram batch transcription
uses the same selector via `transcribe.sh`. No watcher calls the microphone
or reads inbound messages.

To undo a model selection use `sttctl.py rollback`; to undo a deployment
restore the previous code, unit, configuration and selector from your local
backup. This source archive cannot restore private runtime state by itself.

## Verified reference behaviour

- Parakeet TDT 0.6B v3 INT8, four CPU threads, is the reference default with
  TinyASR as the CPU fallback. The bridge response for a real microphone
  take identified Parakeet as both requested and actual backend. The desktop
  distinguishes bridge-internal fallback from a one-shot TinyASR retry.
- On identical synthetic audio (123 reference words), Parakeet made 9
  errors, TinyASR 37 and Moonshine v2 Medium 17. This does not measure the
  owner's accent or everyday dictation. Moonshine was tested using
  `moonshine-voice==0.1.6` with the English Medium Streaming CPU model; its
  adapter is retained here but not registered or selected.
- An isolated quiet-speech test showed late speech detection could drop
  words before Parakeet decoded them. More pre-roll recovered those words
  in the test. The shipped snapshot retains the original VAD settings;
  the tuning experiment was not deployed.

[parakeet]: https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/tree/1b9656b62082e659d631466eedad15e7fa75b2e0
[vad]: https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models

| Parakeet asset | SHA-256 |
| --- | --- |
| encoder.int8.onnx | `75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f` |
| decoder.int8.onnx | `0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5` |
| joiner.int8.onnx | `cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98` |
| silero_vad.onnx | `9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6` |

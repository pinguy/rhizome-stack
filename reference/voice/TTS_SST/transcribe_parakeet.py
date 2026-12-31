#!/usr/bin/env python3
"""Local Parakeet INT8 dictation: AUDIO OUTPUT or --worker (JSON lines)."""

import argparse
from array import array
import json
import os
from pathlib import Path
import subprocess
import sys

import sherpa_onnx

ROOT = Path(os.environ.get('PARAKEET_ROOT', Path(__file__).resolve().parents[1] / 'models/parakeet-tdt-0.6b-v3-int8'))
SAMPLE_RATE = 16000
PARAGRAPH_GAP = int(1.5 * SAMPLE_RATE)


class Parakeet:
    def __init__(self):
        threads = int(os.environ.get('PARAKEET_THREADS', '4'))
        if threads < 1:
            raise ValueError('PARAKEET_THREADS must be positive')
        self.asr = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(ROOT / 'encoder.int8.onnx'),
            decoder=str(ROOT / 'decoder.int8.onnx'),
            joiner=str(ROOT / 'joiner.int8.onnx'),
            tokens=str(ROOT / 'tokens.txt'),
            model_type='nemo_transducer',
            sample_rate=SAMPLE_RATE,
            num_threads=threads,
            provider='cpu',
        )

        config = sherpa_onnx.VadModelConfig()
        config.sample_rate = SAMPLE_RATE
        config.provider = 'cpu'
        config.num_threads = 1
        config.silero_vad.model = str(ROOT / 'silero_vad.onnx')
        config.silero_vad.min_silence_duration = 0.4
        config.silero_vad.min_speech_duration = 0.16
        config.silero_vad.max_speech_duration = 16.0
        self.vad_config = config

    def transcribe(self, path):
        vad = sherpa_onnx.VoiceActivityDetector(self.vad_config, buffer_size_in_seconds=64)
        history = array('f')
        history_start = 0
        pieces = []
        previous_end = 0

        def drain():
            nonlocal previous_end
            while not vad.empty():
                segment = vad.front
                stream = self.asr.create_stream()
                start = max(0, segment.start - history_start - 5120)
                stop = segment.start - history_start + len(segment.samples) + 3200
                samples = history[start:stop]
                peak = max(map(abs, samples), default=0)
                if peak and peak < 0.8:
                    gain = min(0.8 / peak, 12.0)
                    samples = array('f', (sample * gain for sample in samples))
                stream.accept_waveform(SAMPLE_RATE, samples)
                self.asr.decode_stream(stream)
                text = stream.result.text.strip()
                if text:
                    if pieces:
                        gap = segment.start - previous_end
                        pieces.append('\n\n' if gap >= PARAGRAPH_GAP else ' ')
                    pieces.append(text)
                    previous_end = segment.start + len(segment.samples)
                vad.pop()

        # Read the same media formats as TinyASR, without following references
        # in an upload or buffering the entire recording in memory.
        command = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-protocol_whitelist', 'pipe',
                   '-threads', '1', '-i', 'pipe:0', '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE),
                   '-f', 'f32le', 'pipe:1']
        with open(path, 'rb') as source, subprocess.Popen(
                command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
            try:
                while chunk := decoder.stdout.read(16 * 512 * 4):
                    samples = array('f')
                    samples.frombytes(chunk)
                    history.extend(samples)
                    # Boost quieter desktop microphones for detection only.
                    detection = array('f', (min(1.0, max(-1.0, 3.0 * x)) for x in samples))
                    vad.accept_waveform(detection)
                    drain()
                    extra = len(history) - 24 * SAMPLE_RATE
                    if extra > 0:
                        del history[:extra]
                        history_start += extra
                if decoder.wait():
                    raise ValueError('FFmpeg could not decode the audio')
            finally:
                if decoder.poll() is None:
                    decoder.kill()
                    decoder.wait()
        vad.flush()
        drain()
        return ''.join(pieces)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    if len(args.paths) not in ((0,) if args.worker else (2, 3)):
        parser.error('use AUDIO OUTPUT [CONTEXT_FILE] or --worker')

    model = Parakeet()
    # TDT greedy decoding has no compatible TinyASR context mechanism. Keep
    # the protocol, but return raw text: no replacements or profanity filter.
    if not args.worker:
        source, destination, *_ = args.paths
        destination.write_text(model.transcribe(source) + '\n', encoding='utf-8')
        return

    print(json.dumps({'ready': True, 'engine': 'parakeet'}), flush=True)
    for line in sys.stdin:
        try:
            text = model.transcribe(json.loads(line)['audio_path'])
            result = {'text': text, 'raw_text': text, 'corrections': [], 'engine': 'parakeet'}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            result = {'error': str(error)}
        print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()

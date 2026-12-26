"""Offline CPU transcription: AUDIO OUTPUT for one shot, --worker for JSON lines."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    if len(args.paths) != (0 if args.worker else 2):
        parser.error('use AUDIO OUTPUT or --worker')

    root = Path(__file__).resolve().parent.parent
    model_dir = os.environ.get('COHERE_MODEL', root / 'models/cohere-transcribe-2.0')
    processor = AutoProcessor.from_pretrained(model_dir, local_files_only=True)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        model_dir, local_files_only=True, dtype=torch.float32).eval()
    language = os.environ.get('COHERE_LANGUAGE', 'en')

    @torch.inference_mode()
    def transcribe(path):
        # Browsers also upload WebM/Opus, which soundfile alone cannot decode.
        with open(path, 'rb') as source:
            pcm = subprocess.run(
                ['ffmpeg', '-loglevel', 'error', '-protocol_whitelist', 'pipe',
                 '-i', 'pipe:0', '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1'],
                stdin=source, stdout=subprocess.PIPE, check=True).stdout
        inputs = processor.apply_transcription_request(
            np.frombuffer(pcm, dtype='<f4').copy(), language=None if language == 'auto' else language,
            transcript_mode=os.environ.get('COHERE_MODE', 'verbatim'))
        decoded = processor.decode(model.generate(**inputs), skip_special_tokens=True,
                                   audio_chunk_index=inputs.get('audio_chunk_index'))
        return (decoded[0] if isinstance(decoded, (list, tuple)) else decoded).strip()

    if not args.worker:
        source, destination = args.paths
        destination.write_text(transcribe(source) + '\n', encoding='utf-8')
        return

    print(json.dumps({'ready': True}), flush=True)
    for line in sys.stdin:
        try:
            reply = {'text': transcribe(json.loads(line)['audio_path'])}
        except Exception as exc:
            reply = {'error': str(exc)}
        print(json.dumps(reply), flush=True)


if __name__ == '__main__':
    main()

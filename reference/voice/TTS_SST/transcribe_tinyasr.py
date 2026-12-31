#!/usr/bin/env python3
"""Offline TinyASR: AUDIO OUTPUT for one shot, --worker for JSON lines."""

import argparse
import ctypes as c
import json
import os
from pathlib import Path
import subprocess
import sys

DEFAULT_ROOT = Path(__file__).resolve().parent.parent / 'models/tinyasr'
DEFAULT_PACK = 'en-ru-uk.tzf'
PARAGRAPH_GAP_SECONDS = 1.5


class TinyASR:
    def __init__(self):
        root = Path(os.environ.get('TINYASR_ROOT', DEFAULT_ROOT))
        self.language = os.environ.get('TINYASR_LANGUAGE', 'en')
        pack = os.environ.get('TINYASR_MODEL', root / DEFAULT_PACK)
        self.lib = c.CDLL(str(root / 'libtinyasr.so'))
        pointer, string, size, number = c.c_void_p, c.c_char_p, c.c_size_t, c.c_uint32
        for name, result, arguments in (
            ('load_file', pointer, [string, string, pointer, size]),
            ('set_para_file', c.c_int, [pointer, string, pointer, size]),
            ('set_threads', None, [pointer, number]),
            ('free', None, [pointer]),
            ('file_new', pointer, [pointer, string, number, pointer, size]),
            ('file_set_context', None, [pointer, string, string, string, c.c_float]),
            ('file_push', None, [pointer, c.POINTER(c.c_float), size]),
            ('file_finish', None, [pointer]),
            ('file_next', string, [pointer]),
            ('file_free', None, [pointer]),
        ):
            func = getattr(self.lib, f'tinyasr_{name}')
            func.restype = result
            func.argtypes = arguments

        threads = int(os.environ.get('TINYASR_THREADS', '4'))
        if threads < 1:
            raise ValueError('TINYASR_THREADS must be positive')
        error = c.create_string_buffer(512)
        self.model = self.lib.tinyasr_load_file(
            os.fsencode(pack), os.fsencode(root / 'silero_vad.onnx'), error, len(error))
        if not self.model:
            raise RuntimeError(error.value.decode())
        if not self.lib.tinyasr_set_para_file(
                self.model, os.fsencode(root / 'tinypar.tpar'), error, len(error)):
            self.close()
            raise RuntimeError(error.value.decode())
        self.lib.tinyasr_set_threads(self.model, threads)

    def close(self):
        self.lib.tinyasr_free(self.model)

    def _drain(self, recording, text, previous_end):
        while words := self.lib.tinyasr_file_next(recording):
            for word in json.loads(words):
                if text and not word.get('join'):
                    start = word.get('start')
                    paragraph = (isinstance(start, (int, float)) and previous_end is not None
                                 and start - previous_end >= PARAGRAPH_GAP_SECONDS)
                    text.append('\n\n' if paragraph else ' ')
                text.append(word['text'])
                end = word.get('end')
                previous_end = end if isinstance(end, (int, float)) else None
        return previous_end

    def transcribe(self, path, context=''):
        error = c.create_string_buffer(512)
        recording = self.lib.tinyasr_file_new(
            self.model, self.language.encode(), 0, error, len(error))
        if not recording:
            raise RuntimeError(error.value.decode())
        try:
            if context:
                self.lib.tinyasr_file_set_context(recording, None, None, context.encode(), 0)

            # Decode compressed browser uploads as well as WAV; do not resolve
            # other files or network URLs referenced by the uploaded media.
            text = []
            previous_end = None
            command = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-protocol_whitelist', 'pipe',
                       '-i', 'pipe:0', '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1']
            with open(path, 'rb') as source, subprocess.Popen(
                    command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
                while chunk := decoder.stdout.read(16000 * 4):
                    pcm = (c.c_float * (len(chunk) // 4)).from_buffer_copy(chunk)
                    self.lib.tinyasr_file_push(recording, pcm, len(pcm))
                    previous_end = self._drain(recording, text, previous_end)
                if decoder.wait():
                    raise ValueError('FFmpeg could not decode the audio')
            self.lib.tinyasr_file_finish(recording)
            self._drain(recording, text, previous_end)
            return ''.join(text).strip()
        finally:
            self.lib.tinyasr_file_free(recording)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    if len(args.paths) not in ((0,) if args.worker else (2, 3)):
        parser.error('use AUDIO OUTPUT [CONTEXT_FILE] or --worker')

    # The reference installation has a private, engine-independent correction
    # layer. The portable stack needs neither the module nor its configuration.
    try:
        from stt_personalisation import correct_transcript, load_config
    except ModuleNotFoundError as error:
        if error.name != 'stt_personalisation':
            raise
        correct_transcript = None
    config = load_config() if correct_transcript else None

    def recognise(path, context):
        raw = model.transcribe(path, context)
        text, corrections = correct_transcript(raw, config) if correct_transcript else (raw, [])
        return {'text': text, 'raw_text': raw, 'corrections': corrections,
                'language': model.language, 'engine': 'tinyasr'}

    model = TinyASR()
    try:
        if not args.worker:
            source, destination, *extra = args.paths
            context = extra[0].read_text(encoding='utf-8') if extra else ''
            result = recognise(source, context)
            destination.write_text(result['text'] + '\n', encoding='utf-8')
            return

        print(json.dumps({'ready': True, 'engine': 'tinyasr'}), flush=True)
        for line in sys.stdin:
            try:
                request = json.loads(line)
                reply = recognise(request['audio_path'], request.get('context', ''))
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
                reply = {'error': str(error)}
            print(json.dumps(reply), flush=True)
    finally:
        model.close()


if __name__ == '__main__':
    main()

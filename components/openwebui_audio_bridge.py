#!/usr/bin/env python3
from __future__ import annotations

import io
import json
import os
import sys
import re
import selectors
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from threading import Lock, Timer

import requests
from flask import Flask, Response, jsonify, request

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_http_security import flask_loopback_guard

app = Flask(__name__)


@app.before_request
def _enforce_local_browser_boundary():
    return flask_loopback_guard(allow_browser_origin=False)

CHATTERBOX_BASE = os.environ.get('CHATTERBOX_BASE', 'http://127.0.0.1:8020')
TTS_SST_DIR = Path(os.environ.get("VOICE_COMPONENT_DIR", str(Path.home() / ".local/share/rhizome-stack/components")))
WHISPER_PYTHON = os.environ.get(
    'WHISPER_PYTHON',
    str(Path.home() / ".local/share/rhizome-stack/venvs/voice/bin/python"),
)
WHISPER_MODEL = os.environ.get(
    'WHISPER_MODEL',
    str(Path.home() / ".local/share/rhizome-stack/models/faster-whisper-large-v3-turbo"),
)
STT_BACKEND = os.environ.get('STT_BACKEND', 'tinyasr')
# Older installed stack.env files are intentionally preserved by the installer.
if STT_BACKEND == 'cohere-transcribe-2.0':
    STT_BACKEND = 'tinyasr'
if STT_BACKEND == 'tinyasr':
    tinyasr_root = Path(os.environ.get('TINYASR_ROOT', TTS_SST_DIR.parent / 'models/tinyasr'))
    STT_MODEL = os.environ.get('TINYASR_MODEL', str(tinyasr_root / 'en-ru-uk.tzf'))
    STT_COMMAND = [sys.executable, str(TTS_SST_DIR / 'transcribe_tinyasr.py'), '--worker']
elif STT_BACKEND == 'whisper':
    STT_MODEL = WHISPER_MODEL
    STT_COMMAND = [WHISPER_PYTHON, str(TTS_SST_DIR / 'whisper_worker.py')]
else:
    raise ValueError(f'unknown STT_BACKEND: {STT_BACKEND}')
TRANSCRIBE_SH = os.environ.get('TRANSCRIBE_SH', str(TTS_SST_DIR / 'transcribe.sh'))
TRANSCRIPT_TXT = os.environ.get('TRANSCRIPT_TXT', str(TTS_SST_DIR / 'transcript.txt'))
BRIDGE_API_KEY = os.environ.get('BRIDGE_API_KEY', 'local-dev-key')
CHATTERBOX_SERVICE = os.environ.get('CHATTERBOX_SERVICE', 'chatterbox-nano.service')
# Optional GPU twin of the Chatterbox backend. It is a *separate* service on its
# own port so the CPU instance Open WebUI uses (CHATTERBOX_BASE) is never
# touched. A request only reaches it when the caller explicitly asks for the GPU
# device (JSON body "device" or X-Chatterbox-Device header). Open WebUI sends no
# such hint, so its path stays on CPU 8020 unchanged.
CHATTERBOX_GPU_BASE = os.environ.get('CHATTERBOX_GPU_BASE', 'http://127.0.0.1:8021')
CHATTERBOX_GPU_SERVICE = os.environ.get('CHATTERBOX_GPU_SERVICE', 'chatterbox-nano-gpu.service')
STARTUP_WAIT_SECONDS = float(os.environ.get('CHATTERBOX_STARTUP_WAIT_SECONDS', '45'))
HEALTH_POLL_INTERVAL = float(os.environ.get('CHATTERBOX_HEALTH_POLL_INTERVAL', '0.4'))
WHISPER_MODEL_IDLE_SECONDS = float(os.environ.get('WHISPER_MODEL_IDLE_SECONDS', '300'))
WHISPER_STARTUP_TIMEOUT_SECONDS = float(os.environ.get('WHISPER_STARTUP_TIMEOUT_SECONDS', '120'))
WHISPER_DECODE_TIMEOUT_SECONDS = float(os.environ.get('WHISPER_DECODE_TIMEOUT_SECONDS', '300'))
# Chatterbox stays warm between utterances and unloads itself after its own
# idle window (CHATTERBOX_IDLE_SECONDS in chatterbox-nano.service). The bridge
# only starts it; it never tears it down, because Voice Lab shares the service.
# Chatterbox accepts up to 4,000 characters at the HTTP layer, but Nano's
# acoustic generation becomes unreliable on prompts anywhere near that size.
# Keep synthesis segments short, then return one joined WAV to the browser.
CHATTERBOX_CHUNK_CHARS = int(os.environ.get('CHATTERBOX_CHUNK_CHARS', '500'))

_chatterbox_start_lock = Lock()
_tts_epoch_lock = Lock()
_tts_cancel_epoch = 0
_whisper_worker_lock = Lock()
_whisper_decode_lock = Lock()
_whisper_worker: subprocess.Popen[str] | None = None
_whisper_unload_timer: Timer | None = None
_whisper_idle_epoch = 0


def split_tts_text(text: str, limit: int = CHATTERBOX_CHUNK_CHARS) -> list[str]:
    """Split long text internally while keeping one browser playback job."""
    if limit <= 0:
        raise ValueError('TTS chunk size must be positive')
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        window = remaining[: limit + 1]
        boundaries = [m.end() for m in re.finditer(r'(?<=[.!?])\s+|\n+|\s+', window)]
        cut = max((pos for pos in boundaries if pos <= limit), default=limit)
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return [chunk for chunk in chunks if chunk]


def normalize_tts_chunk(text: str) -> str:
    """Remove quote wrappers that can destabilise short Nano utterances."""
    text = text.strip()
    text = re.sub(r'^["“”]+\s*', '', text)
    text = re.sub(r'\s*["“”]+$', '', text)
    return text.strip()


def join_wav_parts(parts: list[bytes]) -> bytes:
    """Join compatible PCM WAV responses into one browser-playable WAV."""
    output = io.BytesIO()
    expected = None
    frames: list[bytes] = []
    for part in parts:
        with wave.open(io.BytesIO(part), 'rb') as source:
            params = (source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getcomptype())
            if expected is None:
                expected = params
            elif params != expected:
                raise ValueError(f'incompatible WAV part: {params} != {expected}')
            frames.append(source.readframes(source.getnframes()))
    if expected is None:
        raise ValueError('no WAV parts to join')
    channels, sample_width, frame_rate, compression = expected
    with wave.open(output, 'wb') as target:
        target.setnchannels(channels)
        target.setsampwidth(sample_width)
        target.setframerate(frame_rate)
        target.setcomptype(compression, 'not compressed')
        for frame_block in frames:
            target.writeframesraw(frame_block)
    return output.getvalue()


def check_auth() -> tuple[bool, Response | None, int]:
    auth = request.headers.get('Authorization', '')
    if not auth.startswith('Bearer '):
        return False, jsonify({'error': 'missing bearer token'}), 401
    token = auth.split(' ', 1)[1].strip()
    if token != BRIDGE_API_KEY:
        return False, jsonify({'error': 'invalid api key'}), 401
    return True, None, 200


def resolve_backend(device: object) -> tuple[str, str]:
    """Map a requested device to (base_url, systemd_service).

    Anything other than an explicit GPU request routes to the CPU backend, so
    the default (and every Open WebUI request, which sends no device) is the
    unchanged CPU path.
    """
    if str(device or '').strip().lower() in ('gpu', 'cuda'):
        return CHATTERBOX_GPU_BASE, CHATTERBOX_GPU_SERVICE
    return CHATTERBOX_BASE, CHATTERBOX_SERVICE


def wait_for_chatterbox(base: str = CHATTERBOX_BASE, timeout_s: float = STARTUP_WAIT_SECONDS) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = requests.get(f'{base}/health', timeout=1.5)
            if r.ok:
                return True
        except Exception:
            pass
        time.sleep(HEALTH_POLL_INTERVAL)
    return False


def cancel_active_tts() -> int:
    """Bump the epoch so any in-flight chunk loop stops after its current chunk."""
    global _tts_cancel_epoch
    with _tts_epoch_lock:
        _tts_cancel_epoch += 1
        return _tts_cancel_epoch


def tts_cancelled(epoch: int) -> bool:
    with _tts_epoch_lock:
        return _tts_cancel_epoch != epoch


def ensure_chatterbox_running(base: str = CHATTERBOX_BASE, service: str = CHATTERBOX_SERVICE) -> bool:
    with _chatterbox_start_lock:
        if wait_for_chatterbox(base, timeout_s=1.0):
            return True

        subprocess.run(
            ['systemctl', '--user', 'start', service],
            check=False,
            capture_output=True,
            text=True,
        )

        return wait_for_chatterbox(base, timeout_s=STARTUP_WAIT_SECONDS)


def stop_whisper_worker(worker: subprocess.Popen[str]) -> None:
    """Reap only our worker and close its pipes, including after failed startup."""
    try:
        if worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)
    finally:
        for stream in (worker.stdin, worker.stdout, worker.stderr):
            if stream is not None:
                stream.close()


def whisper_reply(worker: subprocess.Popen[str], timeout_s: float) -> dict:
    """Read one bounded JSON line without hanging on EOF or a partial line."""
    if worker.stdout is None:
        raise RuntimeError('STT worker output unavailable')
    deadline = time.monotonic() + timeout_s
    raw = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(worker.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise TimeoutError('STT worker response timed out')
            chunk = os.read(worker.stdout.fileno(), 4096)
            if not chunk:
                raise RuntimeError('STT worker closed its output before replying')
            raw.extend(chunk)
            if len(raw) > 1024 * 1024:
                raise RuntimeError('STT worker response exceeds 1 MiB')
            if b'\n' in raw:
                line, trailing = raw.split(b'\n', 1)
                if trailing.strip():
                    raise RuntimeError('unexpected extra STT worker reply')
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise RuntimeError('STT worker reply must be an object')
                return value


def get_whisper_worker() -> subprocess.Popen[str]:
    global _whisper_worker
    if _whisper_worker is not None and _whisper_worker.poll() is None:
        return _whisper_worker
    if _whisper_worker is not None:
        stop_whisper_worker(_whisper_worker)
        _whisper_worker = None
    env = os.environ.copy()
    if STT_BACKEND == 'tinyasr':
        env['TINYASR_ROOT'] = str(tinyasr_root)
    env['WHISPER_MODEL'] = WHISPER_MODEL
    env.setdefault('WHISPER_COMPUTE_TYPE', 'int8')
    env.setdefault('WHISPER_CPU_THREADS', '16')
    worker = subprocess.Popen(
        STT_COMMAND,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        # Inherit the journal/terminal: an unread stderr pipe can fill during
        # model loading and block the worker before it sends its ready message.
        stderr=None,
        text=True,
        bufsize=1,
        env=env,
    )
    try:
        if not whisper_reply(worker, WHISPER_STARTUP_TIMEOUT_SECONDS).get('ready'):
            raise RuntimeError('STT worker failed to become ready; check service logs')
    except Exception:
        stop_whisper_worker(worker)
        raise
    _whisper_worker = worker
    return worker


def unload_whisper_model_if_idle(epoch: int | None = None) -> None:
    global _whisper_worker, _whisper_unload_timer
    # Use the same lock order as decoding. A stale timer may already be waiting
    # when a new request cancels it, so check its epoch after acquiring the lock.
    with _whisper_decode_lock, _whisper_worker_lock:
        if epoch is not None and epoch != _whisper_idle_epoch:
            return
        worker, _whisper_worker = _whisper_worker, None
        _whisper_unload_timer = None
        if worker is not None:
            stop_whisper_worker(worker)


def cancel_whisper_unload() -> None:
    global _whisper_unload_timer, _whisper_idle_epoch
    with _whisper_worker_lock:
        _whisper_idle_epoch += 1
        if _whisper_unload_timer is not None:
            _whisper_unload_timer.cancel()
            _whisper_unload_timer = None


def schedule_whisper_unload() -> None:
    global _whisper_unload_timer, _whisper_idle_epoch
    if WHISPER_MODEL_IDLE_SECONDS <= 0:
        return
    with _whisper_worker_lock:
        _whisper_idle_epoch += 1
        if _whisper_unload_timer is not None:
            _whisper_unload_timer.cancel()
        _whisper_unload_timer = Timer(WHISPER_MODEL_IDLE_SECONDS, unload_whisper_model_if_idle,
                                     args=(_whisper_idle_epoch,))
        _whisper_unload_timer.daemon = True
        _whisper_unload_timer.start()


def transcribe_whisper_audio(audio_path: Path, context: str = '') -> str:
    global _whisper_worker
    worker = get_whisper_worker()
    try:
        if worker.stdin is None or worker.stdout is None:
            raise RuntimeError('STT worker pipes unavailable')
        worker.stdin.write(json.dumps({'audio_path': str(audio_path), 'context': context}) + '\n')
        worker.stdin.flush()
        response = whisper_reply(worker, WHISPER_DECODE_TIMEOUT_SECONDS)
        if 'error' in response:
            raise RuntimeError(response['error'])
        text = response.get('text')
        if not isinstance(text, str):
            raise RuntimeError('STT worker reply must contain text')
        return text.strip()
    except Exception:
        _whisper_worker = None
        stop_whisper_worker(worker)
        raise


@app.get('/health')
def health():
    chatterbox_ok = False
    chatterbox_idle = None
    chatterbox_idle_limit = None
    try:
        r = requests.get(f'{CHATTERBOX_BASE}/health', timeout=3)
        chatterbox_ok = r.ok
        if r.ok:
            detail = r.json()
            chatterbox_idle = detail.get('idle_seconds')
            chatterbox_idle_limit = detail.get('idle_shutdown_seconds')
    except Exception:
        chatterbox_ok = False

    return jsonify(
        {
            'ok': True,
            'tts_backend': 'chatterbox-nano',
            'chatterbox_ok': chatterbox_ok,
            'chatterbox_loaded': chatterbox_ok,
            'chatterbox_idle_seconds': chatterbox_idle,
            'chatterbox_idle_unload_seconds': chatterbox_idle_limit,
            'default_stt_backend': STT_BACKEND,
            'stt_model': STT_MODEL,
            'whisper_model': WHISPER_MODEL if STT_BACKEND == 'whisper' else None,
            'stt_model_loaded': _whisper_worker is not None and _whisper_worker.poll() is None,
            'whisper_model_loaded': STT_BACKEND == 'whisper' and _whisper_worker is not None and _whisper_worker.poll() is None,
            'whisper_model_idle_unload_seconds': WHISPER_MODEL_IDLE_SECONDS,
        }
    )


@app.get('/models')
@app.get('/v1/models')
def list_models():
    # OpenAI-compatible model list so Open WebUI can present selectable STT backends.
    now = int(time.time())
    return jsonify(
        {
            'object': 'list',
            'data': [
                {'id': STT_BACKEND, 'object': 'model', 'created': now, 'owned_by': 'local'},
            ],
        }
    )


@app.post('/audio/speech')
@app.post('/v1/audio/speech')
def tts_speech():
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({'error': 'request body must be a JSON object'}), 400
    text = body.get('input') or body.get('text') or ''
    if not isinstance(text, str) or not text.strip():
        return jsonify({'error': "'input' text is required"}), 400
    if not normalize_tts_chunk(text):
        return jsonify({'error': "'input' must contain speakable text"}), 400
    if CHATTERBOX_CHUNK_CHARS <= 0:
        return jsonify({'error': 'TTS chunk size must be positive'}), 500

    # Device hint: JSON "device" or X-Chatterbox-Device header. Absent => CPU,
    # so Open WebUI (which never sends it) is unaffected.
    device = body.get('device') or request.headers.get('X-Chatterbox-Device')
    base, service = resolve_backend(device)

    with _tts_epoch_lock:
        epoch = _tts_cancel_epoch

    if not ensure_chatterbox_running(base, service):
        return jsonify({'error': 'chatterbox not ready after startup wait'}), 502

    audio_parts: list[bytes] = []
    for raw_chunk in split_tts_text(text):
        chunk = normalize_tts_chunk(raw_chunk)
        if not chunk:
            continue
        if tts_cancelled(epoch):
            # Stop was pressed: abandon the remaining chunks instead of burning
            # CPU on audio nobody will hear. The model stays loaded.
            return jsonify({'error': 'cancelled'}), 409
        payload = {'input': chunk, 'model': 'chatterbox-nano', 'voice': 'rhizome'}
        try:
            r = requests.post(f'{base}/v1/audio/speech', json=payload, headers={'Authorization': f'Bearer {BRIDGE_API_KEY}'}, timeout=300)
            r.raise_for_status()
        except Exception:
            # One retry handles a cold-start race, or an idle unload that landed
            # between chunks; restart it rather than only waiting on health.
            if tts_cancelled(epoch):
                return jsonify({'error': 'cancelled'}), 409
            if not ensure_chatterbox_running(base, service):
                return jsonify({'error': 'chatterbox request failed and service is still not healthy'}), 502
            if tts_cancelled(epoch):
                return jsonify({'error': 'cancelled'}), 409
            try:
                r = requests.post(f'{base}/v1/audio/speech', json=payload, headers={'Authorization': f'Bearer {BRIDGE_API_KEY}'}, timeout=300)
                r.raise_for_status()
            except Exception as exc:
                detail = r.text[:300] if 'r' in locals() else ''
                return jsonify({'error': f'chatterbox request failed: {exc}', 'detail': detail}), 502
        audio_parts.append(r.content)

    if tts_cancelled(epoch):
        return jsonify({'error': 'cancelled'}), 409
    try:
        audio = audio_parts[0] if len(audio_parts) == 1 else join_wav_parts(audio_parts)
    except Exception as exc:
        return jsonify({'error': f'failed to join chatterbox audio: {exc}'}), 502
    return Response(audio, mimetype='audio/wav')


@app.post('/audio/stop')
@app.post('/v1/audio/stop')
def tts_stop():
    """Abandon any queued synthesis but keep the model loaded and warm."""
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]
    epoch = cancel_active_tts()
    return jsonify({'ok': True, 'cancelled': True, 'epoch': epoch, 'chatterbox_stopped': False})


@app.post('/audio/transcriptions')
@app.post('/v1/audio/transcriptions')
def stt_transcribe():
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]

    f = request.files.get('file')
    if not f:
        return jsonify({'error': "multipart field 'file' is required"}), 400

    if not whisper_configured():
        return jsonify({'error': 'STT interpreter or worker is missing; install the voice profile'}), 500

    with tempfile.TemporaryDirectory(prefix='whisper_stt_') as td:
        td = Path(td)
        # Client filenames may be absolute paths or contain parent traversal.
        # The decoder probes the content, so it does not need the original name.
        src = td / 'input_audio'
        f.save(src)

        started = time.monotonic()
        try:
            with _whisper_decode_lock:
                cancel_whisper_unload()
                text = transcribe_whisper_audio(src, request.form.get('prompt', ''))
                schedule_whisper_unload()
        except Exception as e:
            return jsonify({'error': f'{STT_BACKEND} transcription failed: {e}'}), 500

    return jsonify({
        'text': text,
        'backend': STT_BACKEND,
        'duration_seconds': round(time.monotonic() - started, 3),
        'stt_model_loaded': _whisper_worker is not None and _whisper_worker.poll() is None,
        'whisper_model_loaded': STT_BACKEND == 'whisper' and _whisper_worker is not None and _whisper_worker.poll() is None,
    })


def whisper_configured() -> bool:
    return all(Path(item).is_file() for item in STT_COMMAND[:2])


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('AUDIO_BRIDGE_PORT', '8010')))

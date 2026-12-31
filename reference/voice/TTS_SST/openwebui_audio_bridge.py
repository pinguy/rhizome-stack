#!/usr/bin/env python3
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from threading import Lock, Timer, current_thread

import requests
from flask import Flask, Response, jsonify, request

from stt_runtime import FALLBACK, WORKER_ERRORS, Worker, load_profiles, selected

app = Flask(__name__)

CHATTERBOX_BASE = os.environ.get('CHATTERBOX_BASE', 'http://127.0.0.1:8020')
BRIDGE_API_KEY = os.environ.get('BRIDGE_API_KEY', 'local-dev-key')
CHATTERBOX_SERVICE = os.environ.get('CHATTERBOX_SERVICE', 'chatterbox-nano.service')
# Optional GPU twin of the Chatterbox backend. It is a *separate* service on its
# own port so the CPU instance Open WebUI uses (CHATTERBOX_BASE) is never
# touched. A request only reaches it when the caller explicitly asks for the GPU
# device (JSON body "device" or X-Chatterbox-Device header). Open WebUI sends no
# such hint, so its path stays on CPU 8020 unchanged.
CHATTERBOX_GPU_BASE = os.environ.get('CHATTERBOX_GPU_BASE', 'http://127.0.0.1:8021')
CHATTERBOX_GPU_SERVICE = os.environ.get('CHATTERBOX_GPU_SERVICE', 'chatterbox-nano-gpu.service')
SCYLLA_BASE = os.environ.get('SCYLLA_BASE', 'http://127.0.0.1:8022')
SCYLLA_SERVICE = os.environ.get('SCYLLA_SERVICE', 'scyllasband.service')
SCYLLA_ENABLED = os.environ.get('SCYLLA_ENABLED', '').strip().lower() in {'1', 'true', 'yes', 'on'}
SCYLLA_BUNDLE_DIR = Path(os.environ.get('SCYLLA_BUNDLE_DIR', '')).expanduser()
STARTUP_WAIT_SECONDS = float(os.environ.get('CHATTERBOX_STARTUP_WAIT_SECONDS', '45'))
HEALTH_POLL_INTERVAL = float(os.environ.get('CHATTERBOX_HEALTH_POLL_INTERVAL', '0.4'))
STT_MODEL_IDLE_SECONDS = float(os.environ.get('STT_MODEL_IDLE_SECONDS', '300'))
# Chatterbox stays warm between utterances and unloads itself after its own
# idle window (CHATTERBOX_IDLE_SECONDS in chatterbox-nano.service). The bridge
# only starts it; it never tears it down, because Voice Lab shares the service.

_chatterbox_start_lock = Lock()
_tts_epoch_lock = Lock()
_tts_cancel_epoch = 0
_stt_lock = Lock()
_stt_worker: Worker | None = None
_stt_unload_timer: Timer | None = None


def split_tts_text(text: str) -> list[str]:
    """Return complete non-empty newline-delimited blocks, with punctuation intact."""
    return [line.strip() for line in text.splitlines() if line.strip()]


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


def check_auth() -> tuple[bool, Response | None]:
    auth = request.headers.get('Authorization', '')
    if not auth.startswith('Bearer '):
        return False, jsonify({'error': 'missing bearer token'}), 401
    token = auth.split(' ', 1)[1].strip()
    if token != BRIDGE_API_KEY:
        return False, jsonify({'error': 'invalid api key'}), 401
    return True, None


def resolve_backend(engine: object, device: object) -> tuple[str, str, str, str]:
    """Map an explicit engine/device to base URL, service, device and engine ID.

    Anything other than an explicit GPU request routes to the CPU backend, so
    the default (and every Open WebUI request, which sends no device) is the
    unchanged CPU path.
    """
    engine_choice = str(engine or 'chatterbox').strip().lower().replace("'", '')
    if engine_choice in {'scylla', 'scyllasband', 'scyllas-band', 'scyllas band'}:
        if not SCYLLA_ENABLED:
            raise ValueError("Scylla's Band is not enabled on this installation")
        return SCYLLA_BASE, SCYLLA_SERVICE, 'cpu', 'scyllasband'
    if engine_choice not in {'chatterbox', 'chatterbox-nano', 'default'}:
        raise ValueError(f'Unknown TTS engine {engine!r}')
    if str(device or '').strip().lower() in ('gpu', 'cuda'):
        return CHATTERBOX_GPU_BASE, CHATTERBOX_GPU_SERVICE, 'gpu', 'chatterbox-nano'
    return CHATTERBOX_BASE, CHATTERBOX_SERVICE, 'cpu', 'chatterbox-nano'


def wait_for_chatterbox(base: str = CHATTERBOX_BASE, timeout_s: float = STARTUP_WAIT_SECONDS) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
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


def retire_stt_worker() -> None:
    global _stt_worker
    worker, _stt_worker = _stt_worker, None
    if worker is not None:
        worker.close()


def get_stt_worker(backend: str, profile: dict) -> Worker:
    global _stt_worker
    if (_stt_worker is not None and _stt_worker.profile_id == backend
            and _stt_worker.profile == profile and _stt_worker.running):
        return _stt_worker
    retire_stt_worker()
    _stt_worker = Worker(backend, profile)
    return _stt_worker


def unload_stt_model_if_idle() -> None:
    global _stt_unload_timer
    with _stt_lock:
        if current_thread() is _stt_unload_timer:
            _stt_unload_timer = None
            retire_stt_worker()


def schedule_stt_unload() -> None:
    global _stt_unload_timer
    if STT_MODEL_IDLE_SECONDS <= 0:
        return
    if _stt_unload_timer is not None:
        _stt_unload_timer.cancel()
    _stt_unload_timer = Timer(STT_MODEL_IDLE_SECONDS, unload_stt_model_if_idle)
    _stt_unload_timer.daemon = True
    _stt_unload_timer.start()


def stt_model_loaded(backend: str) -> bool:
    worker = _stt_worker
    return worker is not None and worker.profile_id == backend and worker.running


def transcribe_stt_audio(audio_path: Path, context: str = '') -> tuple[dict, str, str]:
    with _stt_lock:
        profiles = load_profiles()
        requested = selected()
        backend = requested
        try:
            try:
                result = get_stt_worker(backend, profiles[backend]).transcribe(audio_path, context)
            except (KeyError, *WORKER_ERRORS):
                retire_stt_worker()
                if backend == FALLBACK:
                    raise
                app.logger.warning("STT profile %s failed; retrying with %s", backend, FALLBACK)
                backend = FALLBACK
                result = get_stt_worker(backend, profiles[backend]).transcribe(audio_path, context)
            return result, backend, requested
        finally:
            schedule_stt_unload()


def scylla_health() -> dict:
    if not SCYLLA_ENABLED:
        return {'running': False, 'available': False, 'voices': []}
    try:
        response = requests.get(f'{SCYLLA_BASE}/health', timeout=1.0)
        if response.ok:
            detail = response.json()
            return {
                'running': True,
                'available': True,
                'voices': detail.get('voices', []),
                'default_voice': detail.get('default_voice', 'ink'),
                'sample_rate': detail.get('sample_rate', 24000),
                'threads': detail.get('threads'),
            }
    except Exception:
        pass
    voices = []
    try:
        manifest = json.loads((SCYLLA_BUNDLE_DIR / 'manifest.json').read_text(encoding='utf-8'))
        voices = [{'id': item['id'], 'languages': item.get('languages', []), 'default_language': item.get('default_language')}
                  for item in manifest.get('voices', [])]
    except Exception:
        pass
    return {'running': False, 'available': True, 'voices': voices, 'default_voice': 'ink', 'sample_rate': 24000}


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

    scylla = scylla_health()
    backend = selected()
    return jsonify(
        {
            'ok': True,
            'tts_backend': 'chatterbox-nano',
            'chatterbox_ok': chatterbox_ok,
            'chatterbox_loaded': chatterbox_ok,
            'chatterbox_idle_seconds': chatterbox_idle,
            'chatterbox_idle_unload_seconds': chatterbox_idle_limit,
            'synthesis_devices': [
                {'id': 'auto', 'label': 'Auto', 'available': True},
                {'id': 'cpu', 'label': 'CPU', 'available': True, 'running': chatterbox_ok},
                {'id': 'gpu', 'label': 'GPU / accelerator', 'available': False, 'running': False},
            ],
            'tts_engines': [
                {'id': 'chatterbox', 'label': 'Chatterbox-Nano', 'available': True, 'default': True},
                {'id': 'scyllasband', 'label': "Scylla's Band", **scylla},
            ],
            'default_stt_backend': backend,
            'stt_model': load_profiles()[backend]['model'],
            'stt_model_loaded': stt_model_loaded(backend),
            'stt_model_idle_unload_seconds': STT_MODEL_IDLE_SECONDS,
        }
    )


@app.get('/models')
@app.get('/v1/models')
def list_models():
    # All requests follow the active profile; legacy model fields remain accepted.
    now = int(time.time())
    return jsonify(
        {
            'object': 'list',
            'data': [
                {'id': selected(), 'object': 'model', 'created': now, 'owned_by': 'local'},
                {'id': 'local-stt', 'object': 'model', 'created': now, 'owned_by': 'local'},
            ],
        }
    )


@app.post('/audio/speech')
@app.post('/v1/audio/speech')
def tts_speech():
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]

    body = request.get_json(silent=True) or {}
    text = body.get('input') or body.get('text') or ''

    if not text.strip():
        return jsonify({'error': "'input' text is required"}), 400

    try:
        base, service, resolved_device, resolved_engine = resolve_backend(
            body.get('engine') or request.headers.get('X-TTS-Engine'),
            body.get('device') or request.headers.get('X-Chatterbox-Device'),
        )
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    if not ensure_chatterbox_running(base, service):
        return jsonify({'error': f'{resolved_engine} not ready after startup wait'}), 502

    with _tts_epoch_lock:
        epoch = _tts_cancel_epoch

    audio_parts: list[bytes] = []
    for chunk in split_tts_text(text):
        if tts_cancelled(epoch):
            # Stop was pressed: abandon the remaining chunks instead of burning
            # CPU on audio nobody will hear. The model stays loaded.
            return jsonify({'error': 'cancelled'}), 409
        if resolved_engine == 'scyllasband':
            payload = {'input': chunk, 'model': 'scyllasband', 'voice': body.get('voice') or 'ink', 'language': body.get('language')}
            for option in ('intensity', 'pace', 'pitch', 'speed', 'seed'):
                # Skip null option values: Open WebUI sends e.g. speed=null and
                # Scylla 400s on float(None), which aborted the whole message.
                if body.get(option) is not None:
                    payload[option] = body[option]
        else:
            payload = {'input': chunk, 'model': 'chatterbox-nano', 'voice': body.get('voice') or 'rhizome'}
        try:
            r = requests.post(f'{base}/v1/audio/speech', json=payload, headers={'Authorization': f'Bearer {BRIDGE_API_KEY}'}, timeout=300)
            r.raise_for_status()
        except Exception:
            if tts_cancelled(epoch) or ('r' in locals() and r.status_code == 409):
                return jsonify({'error': 'cancelled'}), 409
            # One retry handles a cold-start race, or an idle unload that landed
            # between chunks; restart it rather than only waiting on health.
            if not ensure_chatterbox_running(base, service):
                return jsonify({'error': f'{resolved_engine} request failed and service is still not healthy'}), 502
            try:
                r = requests.post(f'{base}/v1/audio/speech', json=payload, headers={'Authorization': f'Bearer {BRIDGE_API_KEY}'}, timeout=300)
                r.raise_for_status()
            except Exception as exc:
                detail = r.text[:300] if 'r' in locals() else ''
                return jsonify({'error': f'{resolved_engine} request failed: {exc}', 'detail': detail}), 502
        if tts_cancelled(epoch):
            return jsonify({'error': 'cancelled'}), 409
        audio_parts.append(r.content)

    try:
        audio = audio_parts[0] if len(audio_parts) == 1 else join_wav_parts(audio_parts)
    except Exception as exc:
        return jsonify({'error': f'failed to join TTS audio: {exc}'}), 502
    response = Response(audio, mimetype='audio/wav')
    response.headers['X-TTS-Engine'] = resolved_engine
    response.headers['X-Chatterbox-Device'] = resolved_device
    return response


@app.post('/audio/stop')
@app.post('/v1/audio/stop')
def tts_stop():
    """Abandon any queued synthesis but keep the model loaded and warm."""
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]
    epoch = cancel_active_tts()
    if SCYLLA_ENABLED:
        try:
            requests.post(f'{SCYLLA_BASE}/v1/audio/stop', headers={'Authorization': f'Bearer {BRIDGE_API_KEY}'}, timeout=0.5)
        except Exception:
            pass
    return jsonify({'ok': True, 'cancelled': True, 'epoch': epoch, 'backends_stopped': False})


@app.post('/audio/transcriptions')
@app.post('/v1/audio/transcriptions')
def stt_transcribe():
    ok, err, *status = check_auth()
    if not ok:
        return err, status[0]

    f = request.files.get('file')
    if not f:
        return jsonify({'error': "multipart field 'file' is required"}), 400

    with tempfile.TemporaryDirectory(prefix='stt_stt_') as td:
        td = Path(td)
        src = td / 'input_audio'
        f.save(src)

        started = time.monotonic()
        try:
            result, backend, requested = transcribe_stt_audio(src, request.form.get('prompt', ''))
        except Exception as e:
            return jsonify({'error': f'stt transcription failed: {e}'}), 500

    return jsonify({
        'text': result['text'],
        'backend': backend,
        'requested_backend': requested,
        'duration_seconds': round(time.monotonic() - started, 3),
        'stt_model_loaded': stt_model_loaded(backend),
        'personalisation_corrections': len(result.get('corrections', [])),
    })


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8010)

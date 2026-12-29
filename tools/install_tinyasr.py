#!/usr/bin/env python3
"""Build the pinned TinyASR CPU runtime and optionally fetch its English pack."""

import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

SOURCE = 'https://github.com/dkaraush/tinyasr.git'
SOURCE_REVISION = 'c2e03f26442ab2e4b9e14c3919a85eede2f86d84'
MODEL_URL = ('https://huggingface.co/TelegramMessenger/TinyASR/resolve/'
             '0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models')
MODEL_HASHES = {
    'en-ru-uk.tzf': '78ab8bfdf294829dcc804ec9403283bb9ce4e69483ea59812c49ea5934b7ee69',
    'silero_vad.onnx': 'f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31',
    'tinypar.tpar': '0a1d94dd4580a67ba3a38946ff66681e2640bf02e411604410a12b6103896ac9',
}


def run(*command, cwd=None):
    subprocess.run(command, cwd=cwd, check=True)


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def install(root, download_models):
    cargo = shutil.which('cargo')
    rustup_cargo = Path.home() / '.cargo/bin/cargo'
    if not cargo and rustup_cargo.is_file():
        cargo = str(rustup_cargo)
    if not cargo:
        raise SystemExit('TinyASR requires Cargo and a current Rust stable toolchain.')

    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.setup-', dir=root) as temp:
        stage = Path(temp)
        source = stage / 'src'
        run('git', 'init', '-q', str(source))
        run('git', 'remote', 'add', 'origin', SOURCE, cwd=source)
        run('git', 'sparse-checkout', 'set', 'src', 'include', cwd=source)
        run('git', 'fetch', '--depth=1', '--filter=blob:none', 'origin', SOURCE_REVISION, cwd=source)
        run('git', 'checkout', '--detach', 'FETCH_HEAD', cwd=source)
        run(cargo, 'rustc', '--offline', '--target-dir', str(stage / 'target'),
            '--release', '--features', 'c-api', '--lib', '--crate-type', 'cdylib', cwd=source)

        ready = []
        if download_models:
            for name, expected_hash in MODEL_HASHES.items():
                installed = root / name
                if installed.is_file() and checksum(installed) == expected_hash:
                    continue
                archive = stage / f'{name}.gz'
                decoded = stage / name
                run('curl', '-fLsS', '--retry', '2', '-o', str(archive), f'{MODEL_URL}/{name}.gz')
                with gzip.open(archive, 'rb') as compressed, decoded.open('wb') as output:
                    shutil.copyfileobj(compressed, output)
                if checksum(decoded) != expected_hash:
                    raise SystemExit(f'TinyASR model checksum mismatch: {name}')
                ready.append(decoded)
        ready.append(stage / 'target/release/libtinyasr.so')
        for path in ready:
            path.replace(root / path.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--download-models', action='store_true')
    args = parser.parse_args()
    install(args.root.resolve(), args.download_models)

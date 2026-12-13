#!/usr/bin/env python3
"""Materialize the verified Arkham City profile from locally installed files."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
BASE = ROOT.parents[2]
GAME_HASH = 'b63ab98f5463d5a636597f1e20e615fb33631d06e344cd507ecd9aab51f0a332'
CORE = 'PhysXCore.dll'


def checksum(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def require_image(path, expected):
    if not path.is_file() or checksum(path) != expected:
        raise ValueError(f'Unsupported version of {path.name}. Verify the game files and use the matching Deck Physics installer.')


def write_module(original, destination, entry):
    require_image(original, entry['original'])
    image = bytearray(original.read_bytes())
    for offset, raw in entry['edits']:
        block = bytes.fromhex(raw)
        if offset < 0 or offset > len(image) or offset + len(block) > entry['size']:
            raise ValueError(f'Invalid modification for {destination.name}.')
        image[offset:offset + len(block)] = block
    if len(image) != entry['size'] or hashlib.sha256(image).hexdigest() != entry['result']:
        raise ValueError(f'Could not verify the generated {destination.name}.')
    destination.write_bytes(image)


def prepare(executable):
    require_image(executable, GAME_HASH)
    modules = json.loads((ROOT / 'modules.json').read_text())
    generated = ROOT / 'generated'
    generated.mkdir()
    for name in (CORE, 'ApexFramework_x86.dll', 'APEX_Clothing_x86.dll'):
        original = (BASE.parent / 'input/physx-runtime/arkham-city' / name
                    if name == CORE else executable.parent / name)
        write_module(original, generated / name, modules[name])

    decoder = shutil.which('zstd')
    if not decoder:
        raise ValueError('Install the SteamOS zstd tool before preparing Arkham City.')
    upstream = BASE / 'valve11-legacy/files/lib/wine-cuda/zluda'
    manifest = json.loads((ROOT / 'bridge.json').read_text())
    for name in ('i386-windows/nvcuda.dll', 'x86_64-windows/nvcuda.dll', 'x86_64-unix/nvcuda.so'):
        entry = manifest[name]
        original = (upstream / name).resolve()
        require_image(original, entry['original'])
        destination = generated / 'bridge' / name
        destination.parent.mkdir(exist_ok=True, parents=True)
        subprocess.run([decoder, '-q', '-d', '--patch-from=' + str(original),
                        str(ROOT / entry['delta']), '-o', str(destination)], check=True)
        require_image(destination, entry['result'])


if __name__ == '__main__':
    try:
        prepare(Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))

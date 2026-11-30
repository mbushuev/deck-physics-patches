"""Share the active scene's authored APEX chunk budget in the isolated Batman test."""
from hashlib import file_digest
import os
from pathlib import Path
import signal
from struct import pack, unpack
import time

from elf_code import CodeObject

APEX_HASH = 'd9abb7d71064418cad44a8ee3988a820ccc1730c5ae7c3b57952a0d7c44a1db2'
RIGID_CONTEXT = 0x26b63f4


def _jump(origin, destination, size):
    return (b'\xe9' + pack('<I', (destination - origin - 5) & 0xffffffff)).ljust(size, b'\x90')


def install(process, *, enabled=None):
    if enabled is None:
        enabled = os.environ.get('DEBRIS_SHARED_BUDGET') == '1'
    if not enabled:
        return False
    env = (process / 'environ').read_bytes().split(b'\0')
    if b'RRB_PRIVATE_TEST=batman-physics-performance' not in env or b'AMD_CU_MASK=0x3f' not in env:
        raise ValueError('Expected the isolated Batman GPU test.')
    maps = (process / 'maps').read_text().splitlines()
    image, = [line.split(None, 5) for line in maps if line.endswith('/APEX_Destructible.dll')
              and line.split()[2] == '00000000']
    base = int(image[0].split('-')[0], 16)
    game, = [line.split(None, 5) for line in maps if line.endswith('/ShippingPC-BmGame.exe')
             and line.split()[2] == '00000000']
    if int(game[0].split('-')[0], 16) != 0x400000:
        raise ValueError('Unexpected Batman executable image base.')
    with (process / 'root' / game[-1].lstrip('/')).open('rb') as executable:
        if file_digest(executable, 'sha256').hexdigest() != '4dac1f5e2ac6710b7378fdce74601f616f4753e3756cb5fda63c7519cc2eb028':
            raise ValueError('Unexpected Batman executable build.')
    with (process / 'root' / image[-1].lstrip('/')).open('rb') as library:
        if file_digest(library, 'sha256').hexdigest() != APEX_HASH:
            raise ValueError('Unexpected APEX Destructible build.')
    mapping, = [line.split() for line in maps if line.endswith('[anon:rrb-cpu-calculations]')]
    start, end = (int(text, 16) for text in mapping[0].split('-'))
    if mapping[1] != 'r-xp' or end - start != 4096 or end > 1 << 32:
        raise ValueError('Expected the private x86 code allocation.')
    address = start + 0xe00
    stub = CodeObject(Path(__file__).with_name('wall-rubble-budget.local.o'))
    payload, symbols = stub.place({'.text': address}, {
        'rigid_context': RIGID_CONTEXT,
        'cpu_cull_done': base + 0x51363,
        'cpu_cull_again': base + 0x51302,
    })
    code = payload['.text']
    if address + len(code) > end:
        raise ValueError('The patch exceeds the verified allocation.')
    edits = [(address, bytes(len(code)), code)]
    for offset, expected, target in (
        (0x512fc, '3b4870577661', 'budget_first'),
        (0x51358, '8b8ea00000003b4870779f', 'budget_next'),
    ):
        original = bytes.fromhex(expected)
        branch = _jump(base + offset, symbols[target], len(original))
        edits.append((base + offset, original, branch))
    pid = int(process.name)
    with (process / 'mem').open('r+b', buffering=0) as stream:
        memory = stream.fileno()
        if unpack('<I', os.pread(memory, 4, RIGID_CONTEXT))[0] == 0:
            raise ValueError('GPU rigid bodies have not initialized.')
        changed = []
        os.kill(pid, signal.SIGSTOP)
        try:
            deadline = time.monotonic() + 1
            while any((thread / 'status').read_text().partition('State:\t')[2][0] not in 'Tt'
                      for thread in (process / 'task').iterdir()):
                if time.monotonic() >= deadline:
                    raise TimeoutError('The isolated process is still running.')
                time.sleep(.005)
            for origin, original, patch in edits:
                if os.pread(memory, len(original), origin) != original:
                    raise ValueError(f'Unexpected instructions at {origin:#x}.')
            for origin, original, patch in edits:
                changed.append((origin, original))
                if os.pwrite(memory, patch, origin) != len(patch):
                    raise OSError('Incomplete APEX budget write.')
                if os.pread(memory, len(patch), origin) != patch:
                    raise OSError('APEX budget readback differs.')
        except BaseException:
            for origin, original in reversed(changed):
                os.pwrite(memory, original, origin)
            raise
        finally:
            os.kill(pid, signal.SIGCONT)
    return True

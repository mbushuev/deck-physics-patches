from pathlib import Path
import os
import runpy
import signal
import struct
import sys
import time


def branch(source, target):
    return b'\xe9' + struct.pack('<i', target - source - 5)


from cpu_target import cpu_page, target

ui = target()
pid = int(ui['p'])
environment = ui['preserved']
assert environment[b'AMD_CU_MASK'] == b'0x3f'
assert not environment.get(b'RRB_HIP_QUEUE_TRACE')
if '--host-waits' in sys.argv[2:]:
    assert environment.get(b'RRB_HIP_PROGRESS', b'').endswith(b'/frame-host-waits.local.tsv')
else:
    assert not environment.get(b'RRB_HIP_PROGRESS')
proc = Path('/proc') / str(pid)
mappings = (proc / 'maps').read_text().splitlines()


def module_base(name):
    entries = [line for line in mappings if line.endswith('/' + name)
               and line.split()[2] == '00000000']
    if len(entries) != 1:
        raise RuntimeError(f'Expected a single {name} mapping')
    return int(entries[0].split('-')[0], 16)


site = module_base('RRB.dll') + 0x50710
crt = module_base('msvcr80.dll')
original = bytes.fromhex('568b742408')
signature = bytes.fromhex('d906578b3d')
cave = cpu_page(mappings) + 0x000
payload = Path('rrb-classify-transform.bin').read_bytes()
payload += branch(cave + len(payload), site + len(original))
jump = branch(site, cave)
assert len(payload) <= 0x200
assert 'sse2' in Path('/proc/cpuinfo').read_text().split('flags',1)[1].splitlines()[0].split()


def all_threads_stopped():
    return all((entry / 'status').read_text().split('State:\t')[1][0] in 'Tt'
               for entry in (proc / 'task').iterdir())


with (proc / 'mem').open('r+b', buffering=0) as mem:
    def read(address, count):
        result = os.pread(mem.fileno(), count, address)
        if len(result) != count:
            raise ValueError(f'Cannot read {address:#x}')
        return result

    def write(address, value):
        if os.pwrite(mem.fileno(), value, address) != len(value) or read(address, len(value)) != value:
            raise RuntimeError(f'Patch verification failed at {address:#x}')

    def validate():
        assert read(site, len(original)) in (original, jump)
        assert read(site + len(original), len(signature)) == signature
        address, = struct.unpack('<I', read(site + 10, 4))
        assert address == site - 0x50710 + 0x4ca55c
        target, = struct.unpack('<I', read(address, 4))
        assert target == crt + 0x19b70, f'Unexpected _fpclass address {target:#x}'
        assert read(cave, len(payload)) in (bytes(len(payload)), payload)

    mode = sys.argv[1]
    assert mode in ('on', 'off', 'check')
    validate()
    if mode != 'check':
        os.kill(pid, signal.SIGSTOP)
        try:
            deadline = time.monotonic() + 2
            while not all_threads_stopped():
                if time.monotonic() > deadline:
                    raise RuntimeError('Could not stop private game')
                time.sleep(0.004)
            validate()
            previous = read(cave, len(payload))
            if mode == 'on':
                try:
                    write(cave, payload)
                    write(site, jump)
                except BaseException:
                    write(site, original)
                    write(cave, previous)
                    raise
            else:
                write(site, original)
        finally:
            os.kill(pid, signal.SIGCONT)
    active = read(site, len(jump)) == jump
    assert not active or read(cave, len(payload)) == payload
    print('PRIVATE_RRB_TRANSFORM_SIMD', 'active' if active else 'inactive')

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


apex = module_base('APEX_Destructible.dll')
crt = module_base('msvcr80.dll')
thunk = apex + 0x80420
cave = cpu_page(mappings) + 0x180
payload = Path('rrb-apex-distance-sqrt.bin').read_bytes()
payload += branch(cave + len(payload), thunk)
sites = {0xaa27: 0x14, 0xabdd: 0x10, 0xac78: 0x10, 0xadf5: 0x18, 0x5f234: 0x20}
assert len(payload) <= 0x100


def call(source, target):
    return b'\xe8' + branch(source, target)[1:]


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
        assert read(thunk, 6) == b'\xff\x25' + struct.pack('<I', apex + 0x8e36c)
        assert read(apex + 0x8e36c, 4) == struct.pack('<I', crt + 0xc61c)
        assert read(crt + 0xc61c, 9) == bytes.fromhex('5589e583ec44dd1c24')
        assert read(cave, len(payload)) in (bytes(len(payload)), payload)
        for relative, offset in sites.items():
            site = apex + relative
            assert read(site - 4, 4) == bytes((0xd9, 0x44, 0x24, offset))
            assert read(site + 5, 4) == bytes((0xd9, 0x5c, 0x24, offset))
            assert read(site, 5) in (call(site, thunk), call(site, cave))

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
                    for relative in sites:
                        site = apex + relative
                        write(site, call(site, cave))
                except BaseException:
                    for relative in sites:
                        site = apex + relative
                        write(site, call(site, thunk))
                    write(cave, previous)
                    raise
            else:
                for relative in sites:
                    site = apex + relative
                    write(site, call(site, thunk))
        finally:
            os.kill(pid, signal.SIGCONT)
    active = all(read(apex + x, 5) == call(apex + x, cave) for x in sites)
    assert not active or read(cave, len(payload)) == payload
    print('PRIVATE_APEX_DISTANCE_SQRT', 'active' if active else 'inactive')

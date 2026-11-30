"""Install and verify the chunk center cache in the isolated Batman replay."""
from hashlib import file_digest
from pathlib import Path
from struct import pack, unpack
import os
import runpy
import signal
import subprocess
import sys
import time

work = Path(__file__).resolve().parent
mode, = sys.argv[1:]
assert mode in ('on', 'verify', 'check')
from cpu_target import cpu_page, target

ui = target()
env = ui['preserved']
assert env[b'AMD_CU_MASK'] == b'0x3f'
assert env[b'RRB_APEX_POSE_CACHE_MAP'] == b'1'
assert env[b'RRB_APEX_CHUNK_CENTER_MAP'] == b'1'
assert not env.get(b'RRB_HIP_PROGRESS') and not env.get(b'RRB_HIP_QUEUE_TRACE')
process = Path('/proc') / ui['p']
maps = (process / 'maps').read_text().splitlines()


def mapping(suffix, perm=None):
    row, = [r.split(None, 5) for r in maps if r.endswith(suffix) and
            r.split()[2] == '00000000' and (perm is None or r.split()[1] == perm)]
    start, end = (int(x, 16) for x in row[0].split('-'))
    return start, end, row[-1]


def exact_image(name, digest):
    base, _, filename = mapping('/' + name)
    with Path(filename).open('rb') as stream:
        assert file_digest(stream, 'sha256').hexdigest() == digest
    return base


def relative(after, target):
    return pack('<I', (target - after) & 0xffffffff)


apex = exact_image('APEX_Destructible.dll',
                   'd9abb7d71064418cad44a8ee3988a820ccc1730c5ae7c3b57952a0d7c44a1db2')
rrb = exact_image('RRB.dll',
                  '5d3c259d56dd57a7b8a41b8214db6328844dc823ec978d41471d7c3792aef631')
owner, _, _ = mapping('[anon:rrb-apex-pose-cache-data]', 'rw-p')
code, code_end, _ = mapping('[anon:rrb-apex-center-direct-code]', 'r-xp')
data, data_end, _ = mapping('[anon:rrb-apex-center-direct-data]', 'rw-p')
probe = code
state = data
table = data + 4096
extent = 2048 * 192
assert code + 4096 == data and table + extent <= data_end
blob = bytearray((work / 'rrb-apex-chunk-center-direct.local.bin').read_bytes())
assert probe + len(blob) < code_end

for index, value, count in (
        (1, state, 2), (2, table, 1), (3, owner, 2),
        (4, rrb + 0x69670, 2), (5, rrb + 0x248c, 2),
        (6, rrb + 0x370b0, 2), (7, rrb + 0x38d7, 2)):
    token = pack('<I', 0x7a460000 + index)
    assert blob.count(token) == count, index
    blob = blob.replace(token, pack('<I', value))
target = pack('<I', 0x7a460008)
assert blob.count(target) == 1
offset = blob.index(target)
assert blob[offset - 1] == 0xe9
blob[offset:offset + 4] = relative(probe + offset + 4, apex + 0xe1d6)

symbols = {}
obj = work / 'rrb-apex-chunk-center-direct.local.o'
for line in Path(str(obj)).with_suffix('.symbols').read_text().splitlines():
    name, kind, *fields = line.split()
    if kind == 'T':
        symbols[name] = int(fields[0], 16)
assert set(symbols) == {'chunk_center_enter', 'chunk_center_finish'}
patches = []
for address, original, symbol in (
        (apex + 0xe1d0, bytes.fromhex('83ec48568bf1'), 'chunk_center_enter'),
        (apex + 0xe28e, bytes.fromhex('83c448c20400'), 'chunk_center_finish')):
    patches.append((address, original, b'\xe9' + relative(address + 5, probe + symbols[symbol]) + b'\x90'))

with (process / 'mem').open('rb' if mode == 'check' else 'r+b', buffering=0) as stream:
    def verify(address, value):
        assert os.pread(stream.fileno(), len(value), address) == value, hex(address)

    def write(address, value):
        assert os.pwrite(stream.fileno(), value, address) == len(value)
        verify(address, value)

    if mode != 'check':
        pid = int(process.name)
        os.kill(pid, signal.SIGSTOP)
        try:
            end = time.monotonic() + 2
            while not all(t.joinpath('status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in process.joinpath('task').iterdir()):
                if time.monotonic() >= end:
                    raise TimeoutError('The isolated game could not be suspended')
                time.sleep(.004)
            verify(probe, bytes(len(blob)))
            verify(state, bytes(40))
            verify(table, bytes(extent))
            verify(apex + 0xe1d6, bytes.fromhex('f6460f408b4e28'))
            verify(rrb + 0x248c, b'\xe9' + relative(rrb + 0x2491, rrb + 0x69670))
            verify(rrb + 0x38d7, b'\xe9' + relative(rrb + 0x38dc, rrb + 0x370b0))
            for address, original, _ in patches:
                verify(address, original)
            try:
                write(probe, blob)
                write(state + 16, pack('<I', int(mode == 'verify')))
                for address, _, replacement in patches:
                    write(address, replacement)
            except BaseException:
                for address, original, _ in patches:
                    write(address, original)
                write(probe, bytes(len(blob)))
                write(state, bytes(40))
                raise
        finally:
            os.kill(pid, signal.SIGCONT)
    for address, _, replacement in patches:
        verify(address, replacement)
    shadow, hits, pubs, checks, wrong, rejected = unpack('<6I', os.pread(stream.fileno(), 24, state+16))
print(f'PRIVATE_APEX_DIRECT_CENTER verify={shadow} hits={hits} published={pubs} '
      f'comparisons={checks} mismatches={wrong} fp_rejects={rejected}')
if mode == 'check':
    assert hits >= 1000 and pubs > 0 and wrong == 0
    assert not shadow or checks >= 1000

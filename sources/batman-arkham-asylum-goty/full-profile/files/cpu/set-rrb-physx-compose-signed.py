"""Patch and validate identity matrix composition in an isolated game process."""
from hashlib import file_digest
from pathlib import Path
from struct import pack, unpack, unpack_from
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
assert env[b'AMD_CU_MASK'] == b'0x3f' and env[b'RRB_APEX_CHUNK_CENTER_MAP'] == b'1'
assert not env.get(b'RRB_HIP_QUEUE_TRACE') and not env.get(b'RRB_HIP_PROGRESS')
process = Path('/proc') / ui['p']
maps = (process / 'maps').read_text().splitlines()


def mapping(suffix, perm=None):
    row, = [row.split(None,5) for row in maps if row.endswith(suffix)
            and row.split()[2] == '00000000' and (not perm or row.split()[1] == perm)]
    start,last = (int(x,16) for x in row[0].split('-'))
    return start,last,row[-1]


def jump(at, to):
    return b'\xe9' + pack('<I', (to-at-5) & 0xffffffff)


core, _, name = mapping('/PhysXCore.dll')
with Path(name).open('rb') as handle:
    assert file_digest(handle,'sha256').hexdigest() == 'df8d6bf07d024b8dce846a4bfcc5fdf4c42afc5e67acd43afb66cf28bfffff88'
code, end, _ = mapping('[anon:rrb-apex-center-direct-code]', 'r-xp')
arena, _, _ = mapping('[anon:rrb-apex-center-direct-data]', 'rw-p')
owner, _, _ = mapping('[anon:rrb-apex-pose-cache-data]', 'rw-p')
state = arena+0x480
probe = code+0xc00
entry, finish = core+0x16e353, core+0x16e462
path = work / 'rrb-physx-compose-signed.local'
blob = bytearray(path.with_suffix('.local.bin').read_bytes())
assert probe+len(blob) < end and state+0x300 <= arena+4096
symbols = {}
for row in Path(str(path.with_suffix('.local.o'))).with_suffix('.symbols').read_text().splitlines():
    name,kind,*fields=row.split()
    if kind in ('T','t'):
        symbols[name]=int(fields[0],16)
assert {'compose_identity','verify_composition','absolute_words','bias_words','limit_words','zero_words'} <= set(symbols)

offsets = {0,4,8,12,16,20,24,28,32,36,40,64,0x100,0x104}
relocations = {
    0x7a541000: owner,
    0x7a542000: core+0x130f40,
    0x7a543000: probe+symbols['absolute_words'],
    0x7a543010: probe+symbols['bias_words'],
    0x7a543020: probe+symbols['limit_words'],
    0x7a543030: probe+symbols['zero_words'],
}
targets = {0x7a545000: entry+5}
seen = set()
for i in range(len(blob)-3):
    value, = unpack_from('<I',blob,i)
    if 0x7a540000 <= value < 0x7a541000:
        off = value - 0x7a540000
        assert off in offsets
        blob[i:i+4] = pack('<I',state+off)
        seen.add(value)
    elif value in relocations or value in targets:
        target = relocations.get(value)
        if target is None:
            assert i and blob[i-1]==0xe9
            target = (targets[value]-probe-i-4) & 0xffffffff
        blob[i:i+4] = pack('<I',target)
        seen.add(value)
assert seen == set(relocations) | set(targets) | {0x7a540000+off for off in offsets}

with (process/'mem').open('rb' if mode=='check' else 'r+b',buffering=0) as handle:
    def read(address,length):
        result=os.pread(handle.fileno(),length,address)
        assert len(result)==length
        return result

    def verify(address,value):
        assert read(address,len(value))==value,hex(address)

    def write(address,value):
        assert os.pwrite(handle.fileno(),value,address)==len(value)
        verify(address,value)

    shadow = int(mode=='verify') if mode!='check' else int.from_bytes(read(state,4),'little')
    patches = [(entry,bytes.fromhex('d900d945bc'),jump(entry,probe+symbols['compose_identity']))]
    final_original=bytes.fromhex('8be55dc20400')
    if shadow:
        patches.append((finish,final_original,jump(finish,probe+symbols['verify_composition'])+b'\x90'))
    if mode!='check':
        pid=int(process.name)
        os.kill(pid,signal.SIGSTOP)
        try:
            end_time=time.monotonic()+2
            while not all(t.joinpath('status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in process.joinpath('task').iterdir()):
                if time.monotonic()>=end_time:
                    raise TimeoutError("The isolated game did not suspend")
                time.sleep(.004)
            verify(core+0x130f30,bytes.fromhex('558bec568b75085683c10ce8c0d203008bc65e5dc20400'))
            verify(core+0x2f0548,pack('<I',0x40000000))
            verify(finish,final_original)
            verify(probe,bytes(len(blob)))
            verify(state,bytes(0x300))
            for address,original,_ in patches:
                verify(address,original)
            try:
                write(probe,blob)
                write(state,pack('<I',shadow))
                for address,_,replacement in patches:
                    write(address,replacement)
            except BaseException:
                for address,original,_ in patches:
                    write(address,original)
                write(probe,bytes(len(blob)))
                write(state,bytes(0x300))
                raise
        finally:
            os.kill(pid,signal.SIGCONT)
    for address,_,replacement in patches:
        verify(address,replacement)
    shadow,calls,ids,eligible,checks,wrong,pending,prior,applied,tags,nonempty = unpack('<11I',read(state,44))
print(f'PRIVATE_PHYSX_COMPOSITION shadow={shadow} calls={calls} identities={ids} '
      f'eligible={eligible} checks={checks} mismatches={wrong} tag_checks={tags} '
      f'nonempty={nonempty} applied={applied}')
if mode=='check':
    assert wrong==0 and nonempty==0 and pending==0 and calls>1000
    if shadow:
        assert applied==0 and checks==eligible
    else:
        assert applied==eligible

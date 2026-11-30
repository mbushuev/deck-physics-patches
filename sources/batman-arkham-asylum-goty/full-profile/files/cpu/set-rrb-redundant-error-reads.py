"""Avoid a repeated CUDA error read after branches that did no CUDA work."""
from hashlib import file_digest
from pathlib import Path
import os
import re
import signal
from struct import pack
import sys
import time

from cpu_target import target

ACCESSORS = (0x2ee4e, 0x2fdae, 0x3001e, 0x4195e, 0x419fe, 0x41a9e, 0x63aae, 0x6442e)
ERROR_THUNK = 0xb10ca
ERROR_LATCH = 0x4c9470
RRB_SHA = '5d3c259d56dd57a7b8a41b8214db6328844dc823ec978d41471d7c3792aef631'

mode, = sys.argv[1:]
assert mode in ('on','check')
proc = Path('/proc')/target()['p']
row, = [line.split(None,5) for line in (proc/'maps').read_text().splitlines()
        if line.endswith('/RRB.dll') and line.split()[2]=='00000000']
base = int(row[0].split('-')[0],16)
with (proc/'root'/row[-1].lstrip('/')).open('rb') as stream:
    assert file_digest(stream,'sha256').hexdigest()==RRB_SHA
latch = re.escape(pack('<I',base+ERROR_LATCH))

# These branches either found an existing buffer or saw a zero-size request.
# The allocating branch and all original error latching remain in place.
pattern=re.compile(rb'\xe8(.{4})\x85\xc0\x74\x05\xa3'+latch+
    rb'\x83\x7e\x04\x00\x75(.)\x8b\x46\x0c\x85\xc0\x74(.)'
    rb'\x50\x8b\xce\xe8.{4}\x83\x7e\x04\x00\x74\xd2\xe8(.{4})'
    rb'\x85\xc0\x74\x05\xa3'+latch+rb'\x5f\xb0\x01\x5e\xc3',re.S)
pid=int(proc.name)
with (proc/'mem').open('r+b' if mode=='on' else 'rb',buffering=0) as mem:
    def read(address,size):
        result=os.pread(mem.fileno(),size,address)
        if len(result)!=size:
            raise ValueError('Incomplete RRB code read')
        return result

    def prepare(optimized):
        prepared=[]
        for entry in ACCESSORS:
            data=read(base+entry,60)
            match=pattern.fullmatch(data)
            if not match or any(entry+offset+int.from_bytes(match[group],'little',signed=True)!=ERROR_THUNK
                                for offset,group in ((5,1),(46,4))):
                raise ValueError(f'The RRB accessor at {entry:#x} differs from the tested sequence.')
            expected=(0x23,0x1c) if optimized else (0x15,0x0e)
            assert tuple(data[offset] for offset in (19,26))==expected,hex(entry)
            assert entry+20+0x23==entry+27+0x1c==entry+55
            prepared.extend(((base+entry+19,0x15,0x23),(base+entry+26,0x0e,0x1c)))
        return prepared

    if mode=='on':
        os.kill(pid,signal.SIGSTOP)
        try:
            end=time.monotonic()+2
            while not all(t.joinpath('status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in (proc/'task').iterdir()):
                if time.monotonic()>=end:
                    raise RuntimeError('The isolated game did not stop')
                time.sleep(.004)
            changes=prepare(False)
            complete=[]
            try:
                for address,old,new in changes:
                    assert os.pwrite(mem.fileno(),bytes([new]),address)==1
                    complete.append((address,old))
                prepare(True)
            except BaseException:
                for address,old in reversed(complete):
                    os.pwrite(mem.fileno(),bytes([old]),address)
                raise
        finally:
            os.kill(pid,signal.SIGCONT)
    prepare(True)
print(f'PRIVATE_RRB_CUDA_ERROR_READS accessors={len(ACCESSORS)} preserved=allocation-path')

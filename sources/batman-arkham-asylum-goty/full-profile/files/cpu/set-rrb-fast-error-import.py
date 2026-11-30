"""Select the original CUDA error call's checked PE32 TLS fast path."""
from hashlib import file_digest
import os
from pathlib import Path
import signal
from struct import pack
import sys
import time
from cpu_target import cpu_page, target

RRB_SHA = '5d3c259d56dd57a7b8a41b8214db6328844dc823ec978d41471d7c3792aef631'
CUDA_SHAS = {
    'b35f4df507041d38984c796627a93ed378bd7be5631ac9a7046fdeb84ab689d6',
    '08c137f66758b6c342c0dd32fa45e8fc8c9f0c287997e46e515610c2aa84d0ed',
}
THUNK = 0xb10ca
RRB_IMPORT = 0x4ca758
ORIGINAL = 0x13480
TLS_IMPORT = 0x2e014
TLS_INDEX = 0x3b654
TLS_ENTRY = bytes.fromhex('8bff558bec648b15180000008b4508c742340000000083f83f7625')
TLS_SLOT_LOAD = bytes.fromhex('8b8482100e00005dc20400')

mode, = sys.argv[1:]
assert mode in ('on','check')
info=target()
assert info['preserved'][b'DECK_PHYSICS_RRB_FAST_ERROR']==b'1'
proc=Path('/proc')/info['p']
maps=(proc/'maps').read_text().splitlines()

def image(name, digests=None):
    row, = [line.split(None,5) for line in maps if line.lower().endswith('/'+name.lower())
            and line.split()[2]=='00000000']
    if digests:
        with (proc/'root'/row[-1].lstrip('/')).open('rb') as stream:
            assert file_digest(stream,'sha256').hexdigest() in digests
    return int(row[0].split('-')[0],16)

rrb=image('RRB.dll',{RRB_SHA})
cuda=image('cudart32_30_9.dll',CUDA_SHAS)
kernelbase=image('kernelbase.dll')
kernel32=image('kernel32.dll')
cave=cpu_page(maps)+0x400
old=cuda+ORIGINAL
import_cell=rrb+RRB_IMPORT
pid=int(proc.name)
text=Path('rrb-fast-error-import.bin').read_bytes()
assert len(text)<128
for key, value in ((0x741bc301,cuda+TLS_INDEX),(0x741bc302,old)):
    tag=pack('<I',key)
    assert text.count(tag)==1
    position=text.index(tag)
    if key==0x741bc302:
        assert text[position-1]==0xe9
        value=(value-cave-position-4)&0xffffffff
    text=text.replace(tag,pack('<I',value))

with (proc/'mem').open('r+b' if mode=='on' else 'rb',buffering=0) as mem:
    def read(addr,n):
        result=os.pread(mem.fileno(),n,addr)
        assert len(result)==n
        return result

    def word(addr):
        return int.from_bytes(read(addr,4),'little')

    def validate(active):
        assert read(rrb+THUNK,6)==b'\xff\x25'+pack('<I',import_cell)
        assert word(import_cell)==(cave if active else old)
        assert read(old,12)==b'\xa1'+pack('<I',cuda+TLS_INDEX)+b'\x50\xff\x15'+pack('<I',cuda+TLS_IMPORT)
        tls=word(cuda+TLS_IMPORT)
        if kernel32<=tls<kernel32+0x100000 and read(tls,8)==bytes.fromhex('8bff558bec5dff25'):
            target_cell=word(tls+8)
            assert kernel32<=target_cell<kernel32+0x100000
            tls=word(target_cell)
        assert kernelbase<=tls<kernelbase+0x100000
        assert read(tls,len(TLS_ENTRY))==TLS_ENTRY
        assert read(tls+0x40,len(TLS_SLOT_LOAD))==TLS_SLOT_LOAD
        assert read(cave,len(text))==(text if active else bytes(len(text)))
        assert word(cuda+TLS_INDEX)<=63

    if mode=='on':
        os.kill(pid,signal.SIGSTOP)
        try:
            end=time.monotonic()+2
            while not all(t.joinpath('status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in (proc/'task').iterdir()):
                if time.monotonic()>=end:
                    raise TimeoutError('The isolated game did not stop')
                time.sleep(.004)
            validate(False)
            try:
                assert os.pwrite(mem.fileno(),text,cave)==len(text)
                assert read(cave,len(text))==text
                assert os.pwrite(mem.fileno(),pack('<I',cave),import_cell)==4
                validate(True)
            except BaseException:
                os.pwrite(mem.fileno(),pack('<I',old),import_cell)
                os.pwrite(mem.fileno(),bytes(len(text)),cave)
                raise
        finally:
            os.kill(pid,signal.SIGCONT)
    validate(True)
    print(f'PRIVATE_RRB_CUDA_TLS slot={word(cuda+TLS_INDEX)} verified_fallback=1')

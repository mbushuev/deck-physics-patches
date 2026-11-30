from hashlib import file_digest
import os
from pathlib import Path
import runpy
import signal
from struct import pack
import sys
import time

work = Path(__file__).resolve().parent
from cpu_target import cpu_page, target

ui = target()
profile = ui['preserved']
assert profile.get(b'DECK_PHYSICS_RRB_CPU') == b'1' and profile[b'AMD_CU_MASK'] == b'0x3f'
assert not profile.get(b'RRB_HIP_PROGRESS') and not profile.get(b'RRB_HIP_QUEUE_TRACE')
pid = int(ui['p'])
process = Path('/proc') / str(pid)
maps = (process/'maps').read_text().splitlines()
row, = [row.split(None, 5) for row in maps if row.endswith('/PhysXCore.dll')
        and row.split()[2]=='00000000']
base = int(row[0].split('-')[0], 16)
with Path(row[5]).open('rb') as image:
    assert file_digest(image, 'sha256').hexdigest() == 'df8d6bf07d024b8dce846a4bfcc5fdf4c42afc5e67acd43afb66cf28bfffff88'
site, cave, getter = base+0x142fd2, cpu_page(maps) + 0x300, base+0x37110
prefix = bytes.fromhex('8b45f88b0488a801743b83e0fe8bf0')
stock = bytes.fromhex('8b0e8b118b4224ffd08b138b52248bcb8945f4ffd2')
suffix = bytes.fromhex('3945f48b5d080f94c0391e7446')
receipt = bytes.fromhex('8b81f0000000c3')
tail = site+len(stock)
jump = b'\xe9'+pack('<i',cave-site-5)
variant = jump+stock[len(jump):]
code = bytearray((work/'rrb-pair-filter.bin').read_bytes())
assert len(code)<0xa0
for i,address in ((1,getter),(2,getter),(3,tail),(4,tail)):
    token = pack('<I',0x7a310000+i)
    assert code.count(token)==1
    pos = code.index(token)
    code[pos:pos+4] = pack('<I',(address if i<3 else address-cave-pos-4) & 0xffffffff)
code = bytes(code)

mode, = sys.argv[1:]
assert mode in ('on','check')
with (process/'mem').open('r+b' if mode=='on' else 'rb',buffering=0) as mem:
    def read(address,length):
        data=os.pread(mem.fileno(),length,address)
        assert len(data)==length
        return data

    def write(address,data):
        assert os.pwrite(mem.fileno(),data,address)==len(data)
        assert read(address,len(data))==data

    def validate():
        assert read(site-len(prefix),len(prefix))==prefix
        assert read(tail,len(suffix))==suffix
        assert read(getter,len(receipt))==receipt
        assert read(site,len(stock)) in (stock,variant)
        assert read(cave,len(code)) in (bytes(len(code)),code)

    validate()
    if mode=='on':
        os.kill(pid,signal.SIGSTOP)
        try:
            end=time.monotonic()+2
            while not all((t/'status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in (process/'task').iterdir()):
                if time.monotonic()>end:
                    raise RuntimeError('The private target did not suspend')
                time.sleep(.004)
            validate()
            old=read(cave,len(code))
            try:
                write(cave,code)
                write(site,jump)
            except BaseException:
                write(site,stock[:len(jump)])
                write(cave,old)
                raise
        finally:
            os.kill(pid,signal.SIGCONT)
    assert read(cave,len(code))==code and read(site,len(stock))==variant
    print('PRIVATE_PHYSX_PAIR_FILTER_ACTIVE')

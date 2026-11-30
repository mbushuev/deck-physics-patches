"""Install a per-producer cache for a checked private APEX caller."""
from hashlib import file_digest, sha256
from pathlib import Path
from struct import pack, unpack
import os
import runpy
import signal
import subprocess
import sys
import time

work=Path(__file__).resolve().parent
from cpu_target import cpu_page, target

ui = target()
env=ui['preserved']
assert env[b'AMD_CU_MASK']==b'0x3f' and env[b'DECK_PHYSICS_RRB_CPU']==b'1'
assert env[b'RRB_APEX_POSE_CACHE_MAP']==b'1'
assert not env.get(b'RRB_HIP_PROGRESS') and not env.get(b'RRB_HIP_QUEUE_TRACE')
assert 'sse4_1' in Path('/proc/cpuinfo').read_text().split('flags',1)[1].splitlines()[0].split()
mode,=sys.argv[1:]
assert mode in ('on','check')
pid=int(ui['p'])
process=Path('/proc')/str(pid)
maps=(process/'maps').read_text().splitlines()

def image(name,digest):
    header,=[m.split(None,5) for m in maps if m.endswith('/'+name) and m.split()[2]=='00000000']
    with Path(header[5]).open('rb') as f:
        assert file_digest(f,'sha256').hexdigest()==digest
    return int(header[0].split('-')[0],16)

def arena(name,permissions):
    row,=[m for m in maps if m.endswith(f'[anon:rrb-apex-pose-cache-{name}]')
          and m.split()[1]==permissions]
    low,high=(int(x,16) for x in row.split()[0].split('-'))
    return low,high-low

rrb=image('RRB.dll','5d3c259d56dd57a7b8a41b8214db6328844dc823ec978d41471d7c3792aef631')
apex=image('APEX_Destructible.dll','d9abb7d71064418cad44a8ee3988a820ccc1730c5ae7c3b57952a0d7c44a1db2')
cave,code_size=arena('code','r-xp')
ctx,data_size=arena('data','rw-p')
assert ctx==cave+4096 and data_size>=64+2048*320
assert cave%64==0 and ctx%64==0
payload=bytearray((work/'rrb-apex-pose-cache-early.bin').read_bytes())
assert len(payload)<=code_size

def branch(op,at,to):
    return bytes([op])+pack('<I',(to-at-5)&0xffffffff)

symbols={}
constants=('absolute_words','normal_bias','normal_limit','zero_words')
wanted=(*constants,'pose_cache','pose_cache_publish','pose_cache_before_actor')
for line in Path(str(work/'rrb-apex-pose-cache-early.o')).with_suffix('.symbols').read_text().splitlines():
    name,kind,value,*_=line.split()
    if name in wanted:
        assert kind in ('t','T')
        symbols[name]=int(value,16)
assert len(symbols)==len(wanted) and symbols['pose_cache']==0

for i,address,uses in ((1,ctx,2),(2,apex+0xe1ed,3),
                       *((i,cave+symbols[name],6) for i,name in enumerate(constants,3)),
                       (7,rrb+0x697e4,1),(8,rrb+0x69691,1),(9,rrb+0x43a4,1),
                       (10,rrb+0x370b0,1),(11,rrb+0x69689,1),(12,rrb+0x38d7,1)):
    token=pack('<I',0x7a4a0000+i)
    assert payload.count(token)==uses,hex(i)
    if i<7 or i in (10,12):
        payload=payload.replace(token,pack('<I',address))
    else:
        off=payload.index(token)
        payload[off:off+4]=pack('<I',(address-cave-off-4)&0xffffffff)
start=rrb+0x6968b
end=rrb+0x697dc
before=rrb+0x69683
patches=[
    (before,bytes.fromhex('528d54240c52'),
     branch(0xe9,before,cave+symbols['pose_cache_before_actor'])+b'\x90'),
    (start,bytes.fromhex('d94008d84e38'),branch(0xe9,start,cave)+b'\x90'),
    (end,bytes.fromhex('e8c3abf9ff'),branch(0xe8,end,cave+symbols['pose_cache_publish'])),
]

validator=cpu_page(maps) + 0x000
old=(work/'rrb-classify-transform.bin').read_bytes()
old+=branch(0xe9,validator+len(old),rrb+0x50715)

with (process/'mem').open('r+b' if mode=='on' else 'rb',buffering=0) as m:
    def read(address,size):
        value=os.pread(m.fileno(),size,address)
        assert len(value)==size
        return value
    def write(address,value):
        assert os.pwrite(m.fileno(),value,address)==len(value) and read(address,len(value))==value
    def validate(active):
        assert read(apex+0xe1e4,11)==bytes.fromhex('6a008d54242052ffd0eb0c')
        assert read(rrb+0x69689,2)==bytes.fromhex('ffd0')
        assert read(rrb+0x38d7,5)==branch(0xe9,rrb+0x38d7,rrb+0x370b0)
        assert sha256(read(rrb+0x370b0,0x4b)).hexdigest()=='33c2b4ed8edacc5ac7190f2fe8f60c64fd34016c3857f056a76778329755079c'
        assert read(rrb+0x69691,4)==bytes.fromhex('8b7c243c')
        assert read(rrb+0x697e1,5)==bytes.fromhex('83c4048bc7')
        assert read(rrb+0x50710,5)==branch(0xe9,rrb+0x50710,validator)
        assert read(validator,len(old))==old
        assert read(cave,len(payload))==(payload if active else bytes(len(payload)))
        for address,original,replacement in patches:
            assert read(address,len(original))==(replacement if active else original),hex(address-rrb)
    if mode=='on':
        validate(False)
        assert read(ctx,64)==bytes(64)
        os.kill(pid,signal.SIGSTOP)
        try:
            deadline=time.monotonic()+2
            while not all((t/'status').read_text().split('State:\t')[1][0] in 'Tt'
                          for t in (process/'task').iterdir()):
                if time.monotonic()>deadline:
                    raise RuntimeError('The private replay did not suspend')
                time.sleep(.004)
            validate(False)
            try:
                write(cave,payload)
                for address,_,replacement in patches:
                    write(address,replacement)
                validate(True)
            except BaseException:
                for address,original,_ in patches:
                    write(address,original)
                write(cave,bytes(len(payload)))
                raise
        finally:
            os.kill(pid,signal.SIGCONT)
    validate(True)
    state=unpack('<16I',read(ctx,64))
    counters={'hits':state[1],'misses':state[2],'published':state[3],'guard':state[4],
              'fp':state[7],'changed':state[8],'special':state[9],'pose_pointer':state[10],
              'early_hits':state[13],'early_tried':state[14],'early_certified':state[15]}
print('PRIVATE_RRB_APEX_POSE_CACHE_EARLY_ACTIVE',*(f'{name}={value}' for name,value in counters.items()))

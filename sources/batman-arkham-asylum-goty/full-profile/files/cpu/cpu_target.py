"""Locate a verified private Batman target and its executable allocation."""
from pathlib import Path
import os


def target():
    pid = int(os.environ['DECK_PHYSICS_RRB_PID'])
    process = Path('/proc')/str(pid)
    env = dict(item.split(b'=',1) for item in (process/'environ').read_bytes().split(b'\0') if b'=' in item)
    token = os.environ['DECK_PHYSICS_RRB_TOKEN'].encode()
    if not token or env.get(b'DECK_PHYSICS_RRB_TOKEN') != token:
        raise ValueError('The process was launched outside this Batman profile.')
    if env.get(b'DECK_PHYSICS_RRB_CPU') != b'1' or env.get(b'RRB_PRIVATE_TEST') != b'batman-physics-performance':
        raise ValueError('The process is outside the isolated CPU test.')
    prefix = Path(os.fsdecode(env[b'WINEPREFIX'])).resolve()
    if prefix != Path(os.environ['DECK_PHYSICS_RRB_PREFIX']).resolve():
        raise ValueError('The running game uses a different Proton prefix.')
    return dict(p=str(pid), preserved=env)


def cpu_page(maps):
    row, = [row.split() for row in maps if row.endswith('[anon:rrb-cpu-calculations]')]
    start,end = (int(value,16) for value in row[0].split('-'))
    if row[1] != 'r-xp' or end - start != 4096 or end > 1 << 32:
        raise ValueError('Expected the isolated CPU code page.')
    return start

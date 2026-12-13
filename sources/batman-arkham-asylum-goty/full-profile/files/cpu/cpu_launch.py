"""Select checked CPU in-memory changes before opening the isolated checkpoint."""
from contextlib import redirect_stdout
import os
from pathlib import Path
import runpy
import secrets
import signal
import subprocess
import sys
import time

STAGES = (
    ('set-rrb-classify-transform.py', 'on'),
    ('set-rrb-apex-distance-sqrt.py', 'on'),
    ('set-rrb-pair-filter.py', 'on'),
    ('set-rrb-apex-pose-cache-early.py', 'on'),
    ('set-rrb-apex-chunk-center-direct.py', 'on'),
    ('set-rrb-physx-identity-rotation.py', 'on'),
    ('set-rrb-physx-compose-signed.py', 'on'),
    ('set-rrb-apex-zero-impulse-flags.py', 'on', 'active'),
    ('set-rrb-redundant-error-reads.py', 'on'),
)
MODULES={'ShippingPC-BmGame.exe','PhysXCore.dll','APEX_Destructible.dll','APEX_release.dll','RRB.dll','msvcr80.dll','libcuda.so.1'}
MAPPINGS=('rrb-cpu-calculations','rrb-apex-pose-cache-data','rrb-apex-center-direct-data')


def select_process(child, token, prefix):
    deadline=time.monotonic()+50
    while child.poll() is None and time.monotonic()<deadline:
        pids=subprocess.run(['pgrep','-x','ShippingPC-BmGa'],capture_output=True,text=True).stdout.split()
        for pid in pids:
            process=Path('/proc')/pid
            try:
                env=dict(item.split(b'=',1) for item in (process/'environ').read_bytes().split(b'\0') if b'=' in item)
                if env.get(b'DECK_PHYSICS_RRB_TOKEN') != token.encode():
                    continue
                if Path(os.fsdecode(env[b'WINEPREFIX'])).resolve() != prefix:
                    continue
                maps=(process/'maps').read_text()
                names={Path(fields[5]).name for row in maps.splitlines() if len(fields:=row.split(None,5))==6
                       and fields[2]=='00000000'}
                if MODULES <= names and all(f'[anon:{entry}]' in maps for entry in MAPPINGS):
                    return pid
            except (FileNotFoundError, ProcessLookupError, PermissionError, KeyError):
                continue
        time.sleep(.15)
    raise RuntimeError('The isolated game did not map the CPU profile inputs.')


def run_stages(pid, token, prefix, program_dir, log, verify=False, check=False):
    previous=Path.cwd()
    argv=sys.argv
    keys={'DECK_PHYSICS_RRB_PID':pid,'DECK_PHYSICS_RRB_TOKEN':token,'DECK_PHYSICS_RRB_PREFIX':str(prefix)}
    previous_environment={key:os.environ.get(key) for key in keys}
    os.environ.update(keys)
    sys.path.insert(0,str(program_dir))
    try:
        os.chdir(program_dir)
        with redirect_stdout(log):
            process_env=(Path('/proc')/pid/'environ').read_bytes().split(b'\0')
            fast=b'DECK_PHYSICS_RRB_FAST_ERROR=1' in process_env
            steps=STAGES+(('set-rrb-fast-error-import.py','on'),) if fast else STAGES
            for stage,*args in steps:
                if verify and stage in ('set-rrb-apex-chunk-center-direct.py','set-rrb-physx-identity-rotation.py',
                                        'set-rrb-physx-compose-signed.py'):
                    args=['verify']
                if verify and stage=='set-rrb-apex-zero-impulse-flags.py':
                    args=['on','verify']
                if check:
                    args=['read',args[-1]] if stage=='set-rrb-apex-zero-impulse-flags.py' else ['check']
                sys.argv=[stage,*args]
                print(f'CPU_PROFILE_STEP {stage}',flush=True)
                runpy.run_path(str(program_dir/stage),run_name='__main__')
    finally:
        sys.argv=argv
        sys.path.pop(0)
        os.chdir(previous)
        for key,value in previous_environment.items():
            if value is None:
                os.environ.pop(key,None)
            else:
                os.environ[key]=value


def launch_cpu_variant(program, environment, log, prefix, program_dir):
    if environment.get('DECK_PHYSICS_RRB_CPU') != '1':
        return subprocess.call(program,env=environment,stdout=log,stderr=subprocess.STDOUT)
    if sys.flags.optimize:
        raise ValueError('The CPU profile requires Python runtime checks.')
    token=secrets.token_hex(16)
    environment['DECK_PHYSICS_RRB_TOKEN']=token
    prefix=(prefix/'pfx').resolve()
    with subprocess.Popen(program,env=environment,stdout=log,stderr=subprocess.STDOUT) as child:
        pid=None
        try:
            pid=select_process(child,token,prefix)
            run_stages(pid,token,prefix,program_dir,log,verify=environment.get('DECK_PHYSICS_RRB_CPU_VERIFY')=='1')
            sys.path.insert(0, str(program_dir))
            try:
                from paper_runtime import install
                process = Path('/proc') / pid
                shared_digest = environment.get('DECK_PHYSICS_RRB_BACKEND_SHA256')
                if shared_digest and (environment.get('DECK_PHYSICS_PROFILE') != 'arkham-asylum'
                                      or environment.get('ZLUDA_RRB_TEXTURE_CACHE') != '64'):
                    raise ValueError('The shared driver requires the Asylum texture cache profile.')
                install(process, log, shared_digest)
                if environment.get('DECK_PHYSICS_BATMAN_SHARED_RUBBLE') == '1':
                    from wall_rubble_budget import install as install_rubble
                    with (process / 'mem').open('rb', buffering=0) as memory:
                        deadline = time.monotonic() + 5
                        while os.pread(memory.fileno(), 4, 0x26b63f4) == bytes(4):
                            if time.monotonic() >= deadline or child.poll() is not None:
                                raise RuntimeError('The isolated GPU rigid-body context did not initialize.')
                            time.sleep(.02)
                    if not install_rubble(process, enabled=True):
                        raise RuntimeError('The shared APEX budget was not enabled.')
                    print('BATMAN_RUBBLE_READY', flush=True, file=log)
            finally:
                sys.path.pop(0)
            print('CPU_PROFILE_READY',flush=True,file=log)
        except Exception as error:
            print(f'CPU_PROFILE_ERROR {type(error).__name__}: {error}',flush=True,file=log)
            if pid is not None:
                process=Path('/proc')/pid
                if process.exists() and b'DECK_PHYSICS_RRB_TOKEN='+token.encode() in (process/'environ').read_bytes().split(b'\0'):
                    os.kill(int(pid),signal.SIGTERM)
            child.terminate()
            child.wait()
            return 1
        return child.wait()

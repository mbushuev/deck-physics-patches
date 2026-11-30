"""Verify or select the guarded zero-magnitude SIMD path in the private replay."""
from hashlib import file_digest
import os
from pathlib import Path
import runpy
import signal
from struct import pack, unpack
import subprocess
import sys
import time

mode, variant = sys.argv[1:]
assert mode in ("on", "read") and variant in ("verify", "active")
from cpu_target import cpu_page, target

ui = target()
env = ui["preserved"]
assert env[b"AMD_CU_MASK"] == b"0x3f"
assert env[b"RRB_APEX_POSE_CACHE_MAP"] == b"1" and env[b"RRB_MESH_TRIANGLE_BOXES"] == b"1"
pid = int(ui["p"])
process = Path("/proc") / str(pid)
maps = (process / "maps").read_text().splitlines()


def mapping(suffix, perm=None):
    row, = [r.split(None, 5) for r in maps if r.endswith(suffix) and r.split()[2] == "00000000"
            and (not perm or r.split()[1] == perm)]
    first, last = (int(s, 16) for s in row[0].split("-"))
    return first, last, row[-1]


apex, _, image = mapping("/APEX_Destructible.dll")
with open(image, "rb") as f:
    assert file_digest(f, "sha256").hexdigest() == "d9abb7d71064418cad44a8ee3988a820ccc1730c5ae7c3b57952a0d7c44a1db2"
cave, code_end, _ = mapping("[anon:rrb-apex-pose-cache-code]", "r-xp")
data, data_end, _ = mapping("[anon:rrb-apex-pose-cache-data]", "rw-p")
probe, state = cave + 0xa00, data + 0xb2000
assert state + 128 <= data_end
symbols = {}
for line in Path("rrb-apex-zero-impulse-flags.local.o").with_suffix('.symbols').read_text().splitlines():
    name, kind, offset, *_ = line.split()
    if kind == "T":
        symbols[name] = int(offset, 16)
code = bytearray(Path("rrb-apex-zero-impulse-flags.local.bin").read_bytes())
assert probe + len(code) < code_end


def relative(after, to):
    return pack("<I", (to - after) & 0xffffffff)


token = pack("<I", 0x7a4a1590)
assert code.count(token) == 2
code = code.replace(token, pack("<I", state))
for marker, target in ((0x7a4a1591, 0xab8f), (0x7a4a1592, 0xacd0), (0x7a4a1593, 0xacda)):
    token = pack("<I", marker)
    assert code.count(token) == 1
    offset = code.index(token)
    code[offset:offset + 4] = relative(probe + offset + 4, apex + target)
patches = {}
for site, original, routine in (
    (0xab8a, "d900d8630c", "zero_impulse"),
    (0xacd0, "8b4424448b8fa0010000", "check_zero_impulse"),
):
    addr, stock = apex + site, bytes.fromhex(original)
    jump = bytes([0xe9]) + relative(addr + 5, probe + symbols[routine])
    assert len(jump) == 5 <= len(stock)
    if site == 0xab8a or variant == "verify":
        patches[addr] = stock, jump + bytes([0x90]) * (len(stock) - len(jump))

with (process / "mem").open("r+b" if mode == "on" else "rb", buffering=0) as mem:
    def check(addr, expect):
        assert os.pread(mem.fileno(), len(expect), addr) == expect, hex(addr)

    def write(addr, blob):
        assert os.pwrite(mem.fileno(), blob, addr) == len(blob)
        check(addr, blob)

    if mode == "on":
        os.kill(pid, signal.SIGSTOP)
        try:
            deadline = time.monotonic() + 2
            while not all(t.joinpath("status").read_text().split("State:\t")[1][0] in "Tt"
                          for t in (process / "task").iterdir()):
                if time.monotonic() > deadline:
                    raise TimeoutError("The private process did not stop")
                time.sleep(.004)
            check(probe, bytes(len(code)))
            check(state, bytes(128))
            for addr, (stock, _) in patches.items():
                check(addr, stock)
            try:
                write(probe, code)
                write(state, pack("<I", int(variant == "verify")) + bytes(60)
                      + b"".join(pack("<4I", *[value]*4) for value in
                                 (0x7fffffff, 0x30800000, 0x4a800000, 0x80000000)))
                for addr, (_, patch) in patches.items():
                    write(addr, patch)
            except BaseException:
                for addr, (stock, _) in patches.items():
                    write(addr, stock)
                write(probe, bytes(len(code)))
                write(state, bytes(128))
                raise
        finally:
            os.kill(pid, signal.SIGCONT)
    for addr, (_, patch) in patches.items():
        check(addr, patch)
    enabled, pending, hits, checks, bad = unpack("<5I", os.pread(mem.fileno(), 20, state))
assert enabled == int(variant == "verify")
print(f"PRIVATE_APEX_ZERO_IMPULSE mode={variant} hits={hits} checks={checks} mismatches={bad}")
if mode == "read":
    assert hits > 0 and bad == 0 and pending == 0
    if variant == "verify":
        assert checks == hits

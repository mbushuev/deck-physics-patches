"""Validate the occupied-cell interval before entering either contact loop."""
from pathlib import Path
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('source', type=Path)
parser.add_argument('output', type=Path)
args = parser.parse_args()
source = args.source.read_text()
if args.source.resolve() == args.output.resolve():
    raise ValueError('Keep the control module intact')

def guard(text, entry, parameters, first, last, valid, empty):
    offset = text.index('.visible .entry ' + entry)
    stop = text.index('\n}', offset)
    body = text[offset:stop]
    old = f'    setp.eq.u32 %p0, {first}, {last};\n    @!%p0 bra {valid};\n    bra {empty};'
    # A valid half-open span visits exactly the same particle indices in the
    # same order. The increment-to-equality loop cannot wrap on certified input.
    new = (f'    ld.param.u32 %t0, [{parameters}+4];\n'
           f'    setp.lt.u32 %p0, {first}, {last};\n'
           f'    setp.le.and.u32 %p0, {last}, %t0, %p0;\n'
           f'    @%p0 bra {valid};\n    bra {empty};')
    if body.count(old) != 1 or body.count(f'    ld.param.u32 %t0, [{parameters}+4];') != 1:
        raise ValueError(f'Unexpected sphere contact ABI for {entry}')
    return text[:offset] + body.replace(old, new) + text[stop:]

source = guard(source, '_Z29grbCountSphereSphereContactsD', 'arg8', '%r12', '%r13', 'S0248', 'L02d0')
source = guard(source, '_Z28grbMakeSphereSphereContactsD', 'arg30', '%r4', '%r16', 'S0288', 'L06b8')
args.output.write_text(source)

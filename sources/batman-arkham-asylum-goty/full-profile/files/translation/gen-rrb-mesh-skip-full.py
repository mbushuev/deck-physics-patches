from pathlib import Path
import argparse

ENTRY = '.visible .entry _Z31KernelRBMakeSphereMeshContactsD'
COUNT_LOAD = '    ld.global.u32 %r7, [%r19];\n'
COUNT_ADD = 'L1270:\n    add.u32 %r7, %r8, %r7;\n'
COUNT_STORE = 'L12d8:\n    st.global.u32 [%r19], %r7;\n    ret;'
FULL = '    setp.gt.u32 %p1, %r7, 0x00000003;\n    @%p1 bra L12d8;\n'

def skip_full_contacts(ptx):
    before, entry, kernel = ptx.partition(ENTRY)
    if not entry or ENTRY in kernel:
        raise ValueError('Expected exactly one sphere–mesh contact entry')
    body, rest = kernel.split('\n}', 1)
    if any(body.count(s) != 1 for s in (COUNT_LOAD, COUNT_ADD, COUNT_STORE)):
        raise ValueError('The contact count flow differs from the reference')
    if any(body.count(s) != 1 for s in (
        '    @!%p1 bra S0578;\n    bra L1298;\n',
        'L12a0:\n    setp.gt.u32 %p0, %r7, 0x00000003;\n',
    )):
        raise ValueError('The original limit check must remain')
    # The cap is an existing unsigned cutoff. A saturated thread's remaining
    # iterations can only read triangles or store the unchanged count.
    body = body.replace(COUNT_LOAD, COUNT_LOAD + FULL).replace(COUNT_ADD, COUNT_ADD + FULL)
    return before + entry + body + '\n}' + rest

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(skip_full_contacts(args.input.read_text()))

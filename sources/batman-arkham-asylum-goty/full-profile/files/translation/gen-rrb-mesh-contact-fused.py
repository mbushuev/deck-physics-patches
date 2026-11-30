from pathlib import Path
import argparse
import re

NEIGHBOR_PREFIX = '''    mov.b32 %cell_x, %r2;
    mov.b32 %cell_y, %r0;
    mov.b32 %cell_z, %r1;
'''
NEIGHBOR_LOOP = '''L03c8:
    and.b32 %t0, %r26, 1;
    add.u32 %r0, %cell_y, %t0;
    bfe.u32 %t0, %r26, 1, 1;
    add.u32 %r1, %cell_z, %t0;
    shr.u32 %t0, %r26, 2;
    add.u32 %r2, %cell_x, %t0;
    and.b32 %t0, %r2, 63;
    and.b32 %t1, %r1, 63;
    shl.b32 %t0, %t0, 12;
    shl.b32 %t1, %t1, 6;
    or.b32 %t0, %t0, %t1;
    and.b32 %r3, %r0, 63;
    or.b32 %r3, %r3, %t0;
    tex.1d.v4.u32.s32 {%tex_unsigned0, %tex_unsigned1, %tex_unsigned2, %tex_unsigned3}, [cellBeginTriangleTex,{%r3}];
    mov.b32 %r27, %tex_unsigned0;
    setp.eq.u32 %p0, %r27, 0xffffffff;
    @%p0 bra NEXT_MESH_CELL;
'''

def fuse(ptx):
    parts = ptx.split('.visible .entry ')
    target = [i for i, text in enumerate(parts) if text.startswith('_Z31KernelRBMakeSphereMeshContactsD')]
    if len(target)!=1:
        raise ValueError('Expected one mesh contact solver')
    index, = target
    entry = parts[index]
    prefix = '    add.u32 %r8, %r2, 0x00000002;\nL0148:'
    start = entry.index(prefix)
    prelude = entry.index('S0380:\n', start)+len('S0380:\n')
    read_cell = entry.index('L03c8:\n', prelude)
    read_count = next(m.start() for m in re.finditer(r'^    tex\..*cellNumTrianglesTex',entry,re.MULTILINE)
                      if m.start()>read_cell)
    tail = entry[read_count:]
    old_tail = ('S12a8:\n    add.u32 %r26, %r26, 0x00000001;\n'
                '    setp.ne.s32 %p0, %r26, %r16;\n')
    new_tail = old_tail.replace('    add.u32','NEXT_MESH_CELL:\n    add.u32').replace('%r16;', '8;')
    if tail.count(old_tail)!=1 or tail.count('%r16')!=1:
        raise ValueError('The old cell count must only control traversal')
    entry = entry[:start] + NEIGHBOR_PREFIX + entry[prelude:read_cell] + NEIGHBOR_LOOP + tail.replace(old_tail,new_tail)
    storage = '''    .local .align 16 .b8 local_storage[448];
    .reg .u32 %local_base;
    mov.u32 %local_base, local_storage;
'''
    if entry.count(storage)!=1:
        raise ValueError('Unexpected local storage in contact solver')
    entry = entry.replace(storage, '    .reg .u32 %cell_x, %cell_y, %cell_z;\n')
    if 'ld.local.' in entry or 'st.local.' in entry or entry.count('cellBeginTriangleTex')!=1:
        raise ValueError('The retained mesh pass contains an unexpected local access')
    parts[index] = entry
    return '.visible .entry '.join(parts)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.write_text(fuse(args.input.read_text()))

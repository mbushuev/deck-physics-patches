"""Remove redundant cell checks without changing triangle or contact order."""
from argparse import ArgumentParser
from pathlib import Path

ENTRY = '.visible .entry _Z31KernelRBMakeSphereMeshContactsD'
NEXT_CELL = '''    add.u32 %r26, %r26, 0x00000001;
    setp.ne.s32 %p0, %r26, 8;
    @%p0 bra S12c0;
    bra L12d0;
S12c0:
    bra L03c8;
'''

def prepare_axis(axis, original_base, hi, lo):
    operations = []
    for offset in (0, 1):
        cell = original_base
        if offset:
            operations.append(f'    add.s32 %t0, {original_base}, 1;')
            cell = '%t0'
        operations.extend((
            f'    cvt.rn.f32.s32 %t1, {cell};',
            f'    mul.ftz.f32 %{axis}_start{offset}, %t1, %cell_width;',
            f'    add.ftz.f32 %t2, %{axis}_start{offset}, %cell_width;',
            f'    setp.lt.ftz.f32 %reject_cell, %{hi}, %{axis}_start{offset};',
            f'    setp.gt.or.ftz.f32 %reject_cell, %{lo}, %t2, %reject_cell;',
            f'    selp.u32 %t{3 + offset}, 0, {1 << offset}, %reject_cell;',
        ))
    operations.append(f'    or.b32 %{axis}_mask, %t3, %t4;')
    return '\n'.join(operations) + '\n'

def optimize(text):
    before, target = text.split(ENTRY, 1)
    target, after = target.split('.visible .entry ', 1)
    declarations = '''    .reg .b32 %cell_width;
    .reg .u32 %cells_left, %x_mask, %y_mask, %z_mask;
    .reg .b32 %x_start0, %x_start1, %y_start0, %y_start1, %z_start0, %z_start1;
    .reg .pred %reject_cell;
'''
    target = target.replace('    .reg .u32 %cell_x, %cell_y, %cell_z;\n',
                            '    .reg .u32 %cell_x, %cell_y, %cell_z;\n' + declarations, 1)
    start = target.index('    mov.b32 %r26, 0;\nL03c8:')
    loop = target.index('    and.b32 %t0, %r26, 1;\n', start)
    bounds = target.index('    setp.eq.u32 %p0, %r31, %r27;\n', loop)
    narrow = target.index('L0460:\n', bounds)
    prepare = '    ld.param.u32 %cell_width, [arg9c];\n' + ''.join((
        prepare_axis('x', '%cell_y', 'r20', 'r21'),
        prepare_axis('y', '%cell_z', 'r22', 'r23'),
        prepare_axis('z', '%cell_x', 'r24', 'r25'),
    ))
    prepare += '''    shl.b32 %t0, %x_mask, 2;
    or.b32 %t0, %t0, %x_mask;
    and.b32 %t1, %y_mask, 1;
    and.b32 %t2, %y_mask, 2;
    mul.lo.u32 %t1, %t1, 3;
    mad.lo.u32 %t1, %t2, 6, %t1;
    and.b32 %t0, %t0, %t1;
    shl.b32 %t1, %t0, 4;
    or.b32 %t0, %t0, %t1;
    and.b32 %t1, %z_mask, 1;
    and.b32 %t2, %z_mask, 2;
    mul.lo.u32 %t1, %t1, 15;
    mad.lo.u32 %t1, %t2, 120, %t1;
    and.b32 %cells_left, %t0, %t1;
L03c8:
    setp.eq.u32 %p0, %cells_left, 0;
    @%p0 bra L12d0;
    brev.b32 %t0, %cells_left;
    clz.b32 %r26, %t0;
    add.u32 %t0, %cells_left, 0xffffffff;
    and.b32 %cells_left, %cells_left, %t0;
'''
    bounds_code = '''    setp.eq.u32 %p0, %r31, %r27;
    @%p0 bra NEXT_MESH_CELL;
    and.b32 %t0, %r26, 1;
    setp.ne.u32 %p0, %t0, 0;
    selp.b32 %r32, %x_start1, %x_start0, %p0;
    and.b32 %t0, %r26, 2;
    setp.ne.u32 %p0, %t0, 0;
    selp.b32 %r33, %y_start1, %y_start0, %p0;
    and.b32 %t0, %r26, 4;
    setp.ne.u32 %p0, %t0, 0;
    selp.b32 %r34, %z_start1, %z_start0, %p0;
    add.ftz.f32 %r3, %r32, %cell_width;
    add.ftz.f32 %r29, %r33, %cell_width;
    add.ftz.f32 %r30, %r34, %cell_width;
'''
    target = target[:start] + prepare + target[loop:bounds] + bounds_code + target[narrow:]
    if target.count(NEXT_CELL) != 1:
        raise ValueError('Unexpected neighbor loop')
    return before + ENTRY + target.replace(NEXT_CELL, '    bra L03c8;\n') + '.visible .entry ' + after

if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(optimize(args.input.read_text()))

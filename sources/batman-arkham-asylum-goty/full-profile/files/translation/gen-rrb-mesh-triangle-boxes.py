"""Stage conservative triangle boxes for a private sphere–mesh experiment."""
from argparse import ArgumentParser
from pathlib import Path

ENTRY = '.visible .entry _Z31KernelRBMakeSphereMeshContactsD'
BOXES = 'deck_mesh_triangle_boxes'

def replace_one(text,old,new):
    if text.count(old)!=1:
        raise ValueError(f'Unexpected mesh block at {old!r}')
    return text.replace(old,new)

def optimize(text):
    before, entry, tail = text.partition(ENTRY)
    if not entry or ENTRY in tail:
        raise ValueError('Expected one sphere–mesh entry')
    body, after = tail.split('\n}',1)
    declared='    .reg .pred %reject_cell;\n'
    body=replace_one(body,declared,declared+'''    .reg .pred %box_mode, %box_valid, %box_test;
    .reg .u32 %box_address, %triangle_count, %triangle_id, %box_flags, %unsigned_max;
    .reg .b32 %box_radius, %sphere_x0, %sphere_x1, %sphere_y0, %sphere_y1, %sphere_z0, %sphere_z1;
    .reg .b32 %box_x0, %box_x1, %box_y0, %box_y1, %box_z0, %box_z1;
''')
    start='    ld.param.u32 %t0, [arga0];\n'
    body=replace_one(body,start,start+'''    ld.param.u32 %triangle_count, [arg60+4];
    setp.le.u32 %box_mode, %triangle_count, 32768;
    setp.ge.and.u32 %box_valid, %t0, 0x80000000, %box_mode;
    @%box_valid bra BOX_BUILD;
    setp.ge.and.u32 %box_mode, %t0, 0x40000000, %box_mode;
    and.b32 %t0, %t0, 0x3fffffff;
''')
    prepare='    ld.param.u32 %cell_width, [arg9c];\n'
    body=replace_one(body,prepare,'''    @!%box_mode bra BOX_SPHERE_DONE;
    ld.param.u32 %box_radius, [arg98];
    setp.ge.ftz.f32 %box_mode, %box_radius, 0f3e000000;
    setp.le.and.ftz.f32 %box_mode, %box_radius, 0f3f800000, %box_mode;
    abs.ftz.f32 %t0, %r4;
    abs.ftz.f32 %t1, %r5;
    abs.ftz.f32 %t2, %r6;
    setp.le.and.ftz.f32 %box_mode, %t0, 0f44800000, %box_mode;
    setp.le.and.ftz.f32 %box_mode, %t1, 0f44800000, %box_mode;
    setp.le.and.ftz.f32 %box_mode, %t2, 0f44800000, %box_mode;
    add.ftz.f32 %box_radius, %box_radius, %box_radius;
    neg.ftz.f32 %t0, %box_radius;
    add.ftz.f32 %sphere_x0, %r4, %t0;
    add.ftz.f32 %sphere_y0, %r5, %t0;
    add.ftz.f32 %sphere_z0, %r6, %t0;
    add.ftz.f32 %sphere_x1, %r4, %box_radius;
    add.ftz.f32 %sphere_y1, %r5, %box_radius;
    add.ftz.f32 %sphere_z1, %r6, %box_radius;
BOX_SPHERE_DONE:
'''+prepare)
    selected='    mov.b32 %r11, %tex_unsigned0;\n    setp.gt.u32 %p1, %r7, 0x00000003;\n'
    body=replace_one(body,selected,selected.splitlines(keepends=True)[0]+f'''    setp.lt.and.u32 %box_valid, %r11, %triangle_count, %box_mode;
    @!%box_valid bra BOX_TRIANGLE_ORIGINAL;
    mov.u32 %box_address, {BOXES};
    mad.lo.u32 %box_address, %r11, 32, %box_address;
    ld.global.v4.b32 {{%box_x0,%box_y0,%box_z0,%box_flags}}, [%box_address];
    setp.ne.u32 %box_valid, %box_flags, 0;
    @!%box_valid bra BOX_TRIANGLE_ORIGINAL;
    setp.gt.ftz.f32 %box_test, %box_x0, %sphere_x1;
    setp.gt.or.ftz.f32 %box_test, %box_y0, %sphere_y1, %box_test;
    setp.gt.or.ftz.f32 %box_test, %box_z0, %sphere_z1, %box_test;
    @%box_test bra L0fd0;
    ld.global.v4.b32 {{%box_x1,%box_y1,%box_z1,%box_flags}}, [%box_address+16];
    setp.lt.ftz.f32 %box_test, %box_x1, %sphere_x0;
    setp.lt.or.ftz.f32 %box_test, %box_y1, %sphere_y0, %box_test;
    setp.lt.or.ftz.f32 %box_test, %box_z1, %sphere_z0, %box_test;
    @%box_test bra L0fd0;
BOX_TRIANGLE_ORIGINAL:
'''+selected.splitlines(keepends=True)[1])
    build=f'''BOX_BUILD:
    setp.ge.u32 %box_valid, %r0, %triangle_count;
    @%box_valid ret;
    mov.u32 %triangle_id, %r0;
    ld.param.u32 %t0, [arg60];
    mad.lo.u32 %r0, %r0, 16, %t0;
    ld.global.u32 %r10, [%r0];
    ld.global.u32 %r9, [%r0+4];
    ld.global.u32 %r8, [%r0+8];
'''
    vertex_first='    ld.param.u32 %t0, [arg58];\n    shl.b32 %t1, %r10, 0x4;\n'
    build+=body[body.index(vertex_first):body.index('    neg.ftz.f32 %t0, %r35;\n',body.index(vertex_first))]
    build+='    mov.u32 %unsigned_max, 0;\n'
    for i in (36,37,35,41,40,43,44,45,42):
        build+=f'    and.b32 %t0, %r{i}, 0x7fffffff;\n    max.u32 %unsigned_max, %unsigned_max, %t0;\n'
    build+='    setp.le.u32 %box_valid, %unsigned_max, 0x44800000;\n'
    for axis, x, y, z in (('x',36,41,44),('y',37,40,45),('z',35,43,42)):
        build+=f'''    min.ftz.f32 %box_{axis}0, %r{x}, %r{y};
    min.ftz.f32 %box_{axis}0, %box_{axis}0, %r{z};
    max.ftz.f32 %box_{axis}1, %r{x}, %r{y};
    max.ftz.f32 %box_{axis}1, %box_{axis}1, %r{z};
    sub.ftz.f32 %t0, %box_{axis}1, %box_{axis}0;
    setp.le.and.ftz.f32 %box_valid, %t0, 0f42800000, %box_valid;
'''
    build+=f'''    selp.u32 %box_flags, 1, 0, %box_valid;
    mov.u32 %box_address, {BOXES};
    mad.lo.u32 %box_address, %triangle_id, 32, %box_address;
    st.global.v4.b32 [%box_address], {{%box_x0,%box_y0,%box_z0,%box_flags}};
    st.global.v4.b32 [%box_address+16], {{%box_x1,%box_y1,%box_z1,%box_flags}};
    ret;
'''
    return before+f'.global .align 16 .b8 {BOXES}[1048576];\n'+entry+body+'\n'+build+'}'+after

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.write_text(optimize(args.input.read_text()))

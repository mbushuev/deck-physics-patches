from argparse import ArgumentParser
from pathlib import Path

ENTRY = '.visible .entry _Z34KernelRBMakeSphereConvexContacts2D'
FIXTURE = '.visible .entry deck_rrb_sphere_convex_indexed'
REG = '    .reg .u32 %const_base;\n'
START = '    mov.u32 %r0, %ctaid.x;\n'
LOOP = 'L00e8:\n'

GLOBALS = '''.global .align 16 .b8 deck_rrb_fine_bounds[16384];
.global .align 4 .b8 deck_rrb_coarse_x[256];
'''

PREPARE = '''RRB_BUILD_GROUPS:
    mov.u32 %g_i, %ctaid.x;
    mov.u32 %g_end, %ntid.x;
    mov.u32 %g_element, %tid.x;
    mad.lo.u32 %g_i, %g_i, %g_end, %g_element;
    ld.param.u32 %g_total, [arg80];
    shr.u32 %g_limit, %g_total, 4;
    setp.ge.u32 %g_test, %g_i, %g_limit;
    @%g_test bra RRB_BUILD_COARSE;
    shl.b32 %g_element, %g_i, 4;
    add.u32 %g_end, %g_element, 16;
    mov.b32 %g_min_y, 0x7f800000;
    mov.b32 %g_min_z, 0x7f800000;
    mov.b32 %g_max_y, 0xff800000;
    mov.b32 %g_max_z, 0xff800000;
    mov.b32 %g_max_x, 0xff800000;
    mov.b32 %g_max_min_x, 0xff800000;
    setp.ne.u32 %g_invalid, 0, 0;
RRB_FINE_REDUCE:
    tex.1d.v4.f32.s32 {%tex0, %tex1, %tex2, %tex3}, [convexAabbMinTex,{%g_element}];
    max.ftz.f32 %g_max_min_x, %g_max_min_x, %tex0;
    min.ftz.f32 %g_min_y, %g_min_y, %tex1;
    min.ftz.f32 %g_min_z, %g_min_z, %tex2;
    setp.nan.f32 %g_test, %tex0, %tex1;
    or.pred %g_invalid, %g_invalid, %g_test;
    setp.nan.f32 %g_test, %tex2, %tex2;
    or.pred %g_invalid, %g_invalid, %g_test;
    tex.1d.v4.f32.s32 {%tex0, %tex1, %tex2, %tex3}, [convexAabbMaxTex,{%g_element}];
    max.ftz.f32 %g_max_x, %g_max_x, %tex0;
    max.ftz.f32 %g_max_y, %g_max_y, %tex1;
    max.ftz.f32 %g_max_z, %g_max_z, %tex2;
    setp.nan.f32 %g_test, %tex0, %tex1;
    or.pred %g_invalid, %g_invalid, %g_test;
    setp.nan.f32 %g_test, %tex2, %tex2;
    or.pred %g_invalid, %g_invalid, %g_test;
    add.u32 %g_element, %g_element, 1;
    setp.lt.u32 %g_test, %g_element, %g_end;
    @%g_test bra RRB_FINE_REDUCE;
    mov.u32 %g_ptr, deck_rrb_fine_bounds;
    shl.b32 %g_i, %g_i, 5;
    add.u32 %g_ptr, %g_ptr, %g_i;
    selp.b32 %g_element, 1, 0, %g_invalid;
    st.global.v4.b32 [%g_ptr], {%g_min_y, %g_min_z, %g_max_min_x, %g_element};
    st.global.v4.b32 [%g_ptr+16], {%g_max_y, %g_max_z, %g_max_x, %g_element};
    ret;
RRB_BUILD_COARSE:
    sub.u32 %g_i, %g_i, %g_limit;
    shr.u32 %g_limit, %g_total, 7;
    setp.ge.u32 %g_test, %g_i, %g_limit;
    @%g_test ret;
    shl.b32 %g_element, %g_i, 7;
    add.u32 %g_end, %g_element, 128;
    mov.b32 %g_max_x, 0xff800000;
RRB_COARSE_REDUCE:
    tex.1d.v4.f32.s32 {%tex0, %tex1, %tex2, %tex3}, [convexAabbMaxTex,{%g_element}];
    setp.nan.f32 %g_test, %tex0, %tex0;
    @%g_test mov.b32 %tex0, 0x7f800000;
    max.ftz.f32 %g_max_x, %g_max_x, %tex0;
    add.u32 %g_element, %g_element, 1;
    setp.lt.u32 %g_test, %g_element, %g_end;
    @%g_test bra RRB_COARSE_REDUCE;
    mov.u32 %g_ptr, deck_rrb_coarse_x;
    shl.b32 %g_i, %g_i, 2;
    add.u32 %g_ptr, %g_ptr, %g_i;
    st.global.f32 [%g_ptr], %g_max_x;
    ret;
'''

QUERY = '''    @!%g_requested bra RRB_LOAD_SHAPE;
    and.b32 %g_i, %r7, 15;
    setp.ne.u32 %g_test, %g_i, 0;
    @%g_test bra RRB_LOAD_SHAPE;
    ld.param.u32 %g_total, [arg80];
    and.b32 %g_i, %r7, 127;
    setp.ne.u32 %g_test, %g_i, 0;
    @%g_test bra RRB_FINE_QUERY;
    add.u32 %g_i, %r7, 128;
    setp.gt.u32 %g_test, %g_i, %g_total;
    @%g_test bra RRB_FINE_QUERY;
    shr.u32 %g_i, %r7, 7;
    shl.b32 %g_i, %g_i, 2;
    mov.u32 %g_ptr, deck_rrb_coarse_x;
    add.u32 %g_ptr, %g_ptr, %g_i;
    ld.global.f32 %g_max_x, [%g_ptr];
    setp.gt.ftz.f32 %g_test, %r27, %g_max_x;
    @!%g_test bra RRB_FINE_QUERY;
    add.u32 %r7, %r7, 127;
    bra L0fa8;
RRB_FINE_QUERY:
    add.u32 %g_i, %r7, 16;
    setp.gt.u32 %g_test, %g_i, %g_total;
    @%g_test bra RRB_LOAD_SHAPE;
    shr.u32 %g_i, %r7, 4;
    shl.b32 %g_i, %g_i, 5;
    mov.u32 %g_ptr, deck_rrb_fine_bounds;
    add.u32 %g_ptr, %g_ptr, %g_i;
    ld.global.v4.b32 {%g_max_y, %g_max_z, %g_max_x, %g_element}, [%g_ptr+16];
    setp.ne.u32 %g_test, %g_element, 0;
    @%g_test bra RRB_LOAD_SHAPE;
    setp.gt.ftz.f32 %g_test, %r27, %g_max_x;
    @%g_test bra RRB_SKIP_FINE;
    ld.global.v4.b32 {%g_min_y, %g_min_z, %g_max_min_x, %g_element}, [%g_ptr];
    setp.ge.ftz.f32 %g_test, %r26, %g_max_min_x;
    @!%g_test bra RRB_LOAD_SHAPE;
    setp.lt.ftz.f32 %g_test, %r28, %g_min_y;
    setp.gt.or.ftz.f32 %g_test, %r29, %g_max_y, %g_test;
    setp.lt.or.ftz.f32 %g_test, %r30, %g_min_z, %g_test;
    setp.gt.or.ftz.f32 %g_test, %r31, %g_max_z, %g_test;
    @!%g_test bra RRB_LOAD_SHAPE;
RRB_SKIP_FINE:
    add.u32 %r7, %r7, 15;
    bra L0fa8;
RRB_LOAD_SHAPE:
'''


def add_hierarchy(text, game):
    prefix, entry, tail = text.partition(ENTRY)
    if not entry or ENTRY in tail:
        raise ValueError('Expected one 2D sphere-convex kernel')
    exported, body = tail.split('(',1)
    body, suffix = body.split('\n}',1)
    for point in (REG, START, LOOP, '    ld.param.u32 %t0, [arg7c];'):
        if body.count(point)!=1:
            raise ValueError(f'Unexpected kernel site {point!r}')
    registers = ('    .reg .u32 %g_i, %g_end, %g_element, %g_total, %g_limit, %g_ptr, %g_mode;\n'
                 '    .reg .f32 %g_min_y, %g_min_z, %g_max_y, %g_max_z, %g_max_x, %g_max_min_x;\n'
                 '    .reg .pred %g_test, %g_invalid, %g_requested;\n')
    mode = ('    ld.param.u32 %g_mode, [arg7c];\n'
            '    setp.eq.u32 %g_test, %g_mode, 0x80000000;\n'
            '    @%g_test bra RRB_BUILD_GROUPS;\n'
            '    and.b32 %g_i, %g_mode, 0x40000000;\n'
            '    setp.ne.u32 %g_requested, %g_i, 0;\n')
    body = body.replace(REG, REG+registers).replace(START,mode+START)
    body = body.replace('    ld.param.u32 %t0, [arg7c];','    and.b32 %t0, %g_mode, 0x3fffffff;')
    body = body.replace(LOOP, LOOP+QUERY)
    extra = '(' + body + '\n' + PREPARE + '\n}' + suffix
    return prefix + GLOBALS + entry + exported + extra if game else text + '\n' + GLOBALS + FIXTURE + extra


if __name__ == '__main__':
    p=ArgumentParser()
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--game',action='store_true')
    a=p.parse_args()
    a.output.write_text(add_hierarchy(a.input.read_text(),a.game))

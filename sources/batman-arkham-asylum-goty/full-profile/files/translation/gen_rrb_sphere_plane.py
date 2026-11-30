from pathlib import Path

root = Path(__file__).resolve().parent
count_symbols = {
    32: '_Z28grbCountSpherePlaneContactsD11PxgGpuArrayIjES_IK12PrbVectorPadEfjS3_',
    64: 'rrb_sphere_plane_counts',
}
make_symbols = {
    32: '_Z27grbMakeSpherePlaneContactsD16GrbContactGpuSOA11PxgGpuArrayIK12PrbVectorPadES0_IjES0_IKjEfjS3_',
    64: 'rrb_make_sphere_plane_contacts',
}

def build_make(width):
    addr = f'u{width}'
    add = f'add.{addr}'
    def offset(dst, src, shift):
        return (f'shl.b32 {dst}, {src}, {shift}' if width == 32
                else f'mul.wide.u32 {dst}, {src}, {1 << shift}')
    def array(name):
        return (f'.param .align 4 .b8 {name}[8]' if width == 32
                else f'.param .u64 {name}')
    load = f'ld.param.{addr}'
    if width == 32:
        output = '.param .align 4 .b8 output[48]'
        fields = [f'output+{i*8}' for i in range(6)]
    else:
        out_names = ('normals', 'points', 'separations', 'ids', 'plane_ids', 'next_ids')
        output = ',\n    '.join(array(name) for name in out_names)
        fields = out_names
    plane_arg = array('planes') + (', .param .u32 plane_count' if width == 64 else '')
    load_plane_count = f'{load} %plane_ptr, [planes];\n    ld.param.u32 %nplanes, ' + ('[planes+4];' if width == 32 else '[plane_count];')
    return f"""
.visible .entry {make_symbols[width]}(
    {output},
    {array('positions')}, {array('scan_counts')}, {array('sphere_ids')},
    .param .f32 radius, .param .u32 sphere_count, {plane_arg}
) {{
    .reg .pred %done, %contact;
    .reg .u32 %block, %threads, %thread, %i, %n, %plane, %nplanes, %count, %slot, %id;
    .reg .b{width} %pos_ptr, %count_ptr, %id_ptr, %plane_ptr, %offset, %address, %dst;
    .reg .f32 %x,%y,%z,%sx,%sy,%sz,%sw,%radius,%neg_radius,%dist,%px,%py,%pz;

    mov.u32 %block, %ctaid.x;
    mov.u32 %threads, %ntid.x;
    mov.u32 %thread, %tid.x;
    and.b32 %block, %block, 65535;
    and.b32 %threads, %threads, 65535;
    and.b32 %thread, %thread, 65535;
    mad.lo.u32 %i, %block, %threads, %thread;
    ld.param.u32 %n, [sphere_count];
    setp.ge.u32 %done, %i, %n;
    @%done ret;

    {load} %pos_ptr, [positions];
    {offset('%offset', '%i', 4)};
    {add} %address, %pos_ptr, %offset;
    ld.global.f32 %x, [%address];
    ld.global.f32 %y, [%address+4];
    ld.global.f32 %z, [%address+8];
    {load} %count_ptr, [scan_counts];
    {load} %id_ptr, [sphere_ids];
    {offset('%offset', '%i', 2)};
    {add} %count_ptr, %count_ptr, %offset;
    {add} %id_ptr, %id_ptr, %offset;
    ld.global.u32 %count, [%count_ptr];
    ld.global.u32 %id, [%id_ptr];

    {load_plane_count}
    ld.param.f32 %radius, [radius];
    neg.f32 %neg_radius, %radius;
    mov.u32 %plane, 0;
LOOP:
    setp.ge.u32 %done, %plane, %nplanes;
    @%done bra WRITE_COUNT;
    setp.gt.u32 %done, %count, 3;
    @%done bra WRITE_COUNT;

    ld.global.v4.f32 {{%sx,%sy,%sz,%sw}}, [%plane_ptr];
    mul.ftz.f32 %dist, %y, %sy;
    fma.rn.ftz.f32 %dist, %x, %sx, %dist;
    fma.rn.ftz.f32 %dist, %z, %sz, %dist;
    sub.ftz.f32 %dist, %dist, %sw;
    sub.ftz.f32 %dist, %dist, %radius;
    setp.le.ftz.f32 %contact, %dist, 0f00000000;
    @!%contact bra NEXT_PLANE;

    mad.lo.u32 %slot, %i, 4, %count;
    {offset('%offset', '%slot', 4)};
    {load} %dst, [{fields[0]}];
    {add} %address, %dst, %offset;
    st.global.v4.f32 [%address], {{%sx,%sy,%sz,0f00000000}};
    fma.rn.ftz.f32 %px, %sx, %neg_radius, %x;
    fma.rn.ftz.f32 %py, %sy, %neg_radius, %y;
    fma.rn.ftz.f32 %pz, %sz, %neg_radius, %z;
    {load} %dst, [{fields[1]}];
    {add} %address, %dst, %offset;
    st.global.v4.f32 [%address], {{%px,%py,%pz,0f00000000}};

    {offset('%offset', '%slot', 2)};
    {load} %dst, [{fields[2]}];
    {add} %address, %dst, %offset;
    st.global.f32 [%address], %dist;
    {load} %dst, [{fields[3]}];
    {add} %address, %dst, %offset;
    st.global.u32 [%address], %id;
    {load} %dst, [{fields[4]}];
    {add} %address, %dst, %offset;
    st.global.u32 [%address], %plane;
    {load} %dst, [{fields[5]}];
    {add} %address, %dst, %offset;
    st.global.u32 [%address], 0xffffffff;
    add.u32 %count, %count, 1;

NEXT_PLANE:
    {add} %plane_ptr, %plane_ptr, 16;
    add.u32 %plane, %plane, 1;
    bra LOOP;
WRITE_COUNT:
    st.global.u32 [%count_ptr], %count;
    ret;
}}
"""

if __name__ == '__main__':
    for width in (32,64):
        source = root / ('rrb-sphere-plane-counts32.ptx' if width == 32 else 'rrb-sphere-plane-counts.ptx')
        model = source.read_text()
        if count_symbols[width] not in model:
            raise ValueError(f'Unexpected count kernel name in {source.name}')
        name = f'rrb-sphere-plane{width}.ptx'
        (root / name).write_text(model + build_make(width))

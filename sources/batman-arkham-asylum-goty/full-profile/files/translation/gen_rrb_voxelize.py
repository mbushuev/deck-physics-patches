from pathlib import Path

ROOT=Path(__file__).resolve().parent
NAME='_Z21KernelVoxelizeConvexD11PxgGpuArrayIfEjf5uint3jj6float3S2_f'

def generate(bits):
    t=f'u{bits}'
    output=f'.param .{t} output' if bits==64 else '.param .align 4 .b8 output[8]'
    scale='shl.b32 %offset, %slot, 2;' if bits==32 else 'mul.wide.u32 %offset, %slot, 4;'
    return f'''.version 6.4
.target sm_50
.address_size {bits}
.visible .const .align 16 .b8 cPlanes[4096];

.visible .entry {NAME}(
    {output},
    .param .u32 blocks_y,
    .param .f32 inv_blocks_y,
    .param .align 4 .b8 dims[12],
    .param .u32 reserved,
    .param .u32 plane_count,
    .param .align 4 .b8 minimum[12],
    .param .align 4 .b8 maximum[12],
    .param .f32 width
) {{
    .reg .pred %out,%inside,%front,%closer;
    .reg .u32 %gx,%gy,%gz,%xx,%yy,%zz,%tx,%ty,%tz,%by,%nx,%ny,%nz,%count,%i,%slot;
    .reg .{t} %base,%offset,%address,%planes;
    .reg .f32 %x,%y,%z,%side,%fx,%fy,%fz,%a,%b,%c,%d,%dist,%best,%value;

    mov.u32 %gx, %ctaid.x;
    mov.u32 %gy, %ctaid.y;
    and.b32 %gx, %gx, 65535;
    and.b32 %gy, %gy, 65535;
    ld.param.f32 %side, [inv_blocks_y];
    cvt.rn.f32.u32 %y, %gy;
    mul.ftz.f32 %y, %y, %side;
    cvt.rmi.ftz.u32.f32 %gz, %y;
    and.b32 %gz, %gz, 16777215;
    ld.param.u32 %by, [blocks_y];
    and.b32 %by, %by, 16777215;
    mul.lo.u32 %by, %gz, %by;
    sub.u32 %gy, %gy, %by;
    and.b32 %gy, %gy, 16777215;

    mov.u32 %xx, %ntid.x;
    mov.u32 %yy, %ntid.y;
    mov.u32 %zz, %ntid.z;
    mov.u32 %tx, %tid.x;
    mov.u32 %ty, %tid.y;
    mov.u32 %tz, %tid.z;
    and.b32 %xx, %xx, 65535;
    and.b32 %yy, %yy, 65535;
    and.b32 %zz, %zz, 65535;
    and.b32 %tx, %tx, 65535;
    and.b32 %ty, %ty, 65535;
    and.b32 %tz, %tz, 65535;
    mad.lo.u32 %tx, %gx, %xx, %tx;
    mad.lo.u32 %ty, %gy, %yy, %ty;
    mad.lo.u32 %tz, %gz, %zz, %tz;

    ld.param.u32 %nx, [dims];
    ld.param.u32 %ny, [dims+4];
    ld.param.u32 %nz, [dims+8];
    setp.ge.u32 %out, %tx, %nx;
    @%out ret;
    setp.ge.u32 %out, %ty, %ny;
    @%out ret;
    setp.ge.u32 %out, %tz, %nz;
    @%out ret;
    mad.lo.u32 %slot, %tz, %ny, %ty;
    mad.lo.u32 %slot, %slot, %nx, %tx;

    ld.param.u32 %count, [plane_count];
    mov.f32 %best, 0fd01502f9;
    setp.eq.u32 %out, %count, 0;
    setp.eq.u32 %inside, 0, 0;
    @%out bra OUTPUT;
    cvt.rn.f32.u32 %x, %tx;
    cvt.rn.f32.u32 %y, %ty;
    cvt.rn.f32.u32 %z, %tz;
    add.ftz.f32 %x, %x, 0f3f000000;
    add.ftz.f32 %y, %y, 0f3f000000;
    add.ftz.f32 %z, %z, 0f3f000000;
    ld.param.f32 %fx, [minimum];
    ld.param.f32 %fy, [minimum+4];
    ld.param.f32 %fz, [minimum+8];
    ld.param.f32 %side, [width];
    fma.rn.ftz.f32 %x, %side, %x, %fx;
    fma.rn.ftz.f32 %y, %side, %y, %fy;
    fma.rn.ftz.f32 %z, %side, %z, %fz;
    mov.{t} %planes, cPlanes;
    mov.u32 %i, 0;
LOOP:
    ld.const.v4.f32 {{%a,%b,%c,%d}}, [%planes];
    mul.ftz.f32 %dist, %b, %y;
    fma.rn.ftz.f32 %dist, %x, %a, %dist;
    fma.rn.ftz.f32 %dist, %z, %c, %dist;
    add.ftz.f32 %dist, %d, %dist;
    setp.lt.ftz.f32 %front, %dist, 0f00000000;
    setp.gt.ftz.f32 %closer, %dist, %best;
    and.pred %closer, %closer, %front;
    @%closer mov.f32 %best, %dist;
    and.pred %inside, %inside, %front;
    add.{t} %planes, %planes, 16;
    add.u32 %i, %i, 1;
    setp.lt.u32 %out, %i, %count;
    @%out bra LOOP;

OUTPUT:
    selp.f32 %value, %best, 0f00000000, %inside;
    ld.param.{t} %base, [output];
    {scale}
    add.{t} %address, %base, %offset;
    st.global.f32 [%address], %value;
    ret;
}}
'''

if __name__=='__main__':
    for bits in (32,64):
        (ROOT/f'rrb-voxelize{bits}.ptx').write_text(generate(bits))

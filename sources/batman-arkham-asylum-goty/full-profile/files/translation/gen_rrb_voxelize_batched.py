from pathlib import Path

WORK=Path(__file__).resolve().parent
NAME='_Z28KernelVoxelizeConvexBatchedD11PxgGpuArrayIfES_IK4int3ES3_S_IK12PrbVectorPadES6_f'

def kernel(bits):
    t=f'u{bits}'
    ptrs=('output','ranges','dimensions','minima','planes')
    params=[]
    for name in ptrs:
        params.append(f'.param .align 4 .b8 {name}[8]' if bits==32 else f'.param .u64 {name}')
        if bits==64 and name=='ranges':
            params.append('.param .u32 shape_count')
    params.append('.param .f32 width')
    declaration=',\n    '.join(params)
    count='ranges+4' if bits==32 else 'shape_count'
    step=lambda offset,index,stride:f'{"mul.lo" if bits==32 else "mul.wide"}.u32 {offset}, {index}, {stride};'
    def address(in_param,index,stride):
        return f'''ld.param.{t} %base, [{in_param}];
    {step('%offset',index,stride)}
    add.{t} %address, %base, %offset;'''
    return f'''.version 6.4
.target sm_50
.address_size {bits}

.visible .entry {NAME}(
    {declaration}
) {{
    .reg .pred %done,%active,%inside,%front,%closer;
    .reg .b32 %block,%threads,%lane,%grid,%stride,%base_thread,%start,%prefix,%num,%shape;
    .reg .b32 %nx,%ny,%nz,%slice,%cells,%local_idx,%p,%first,%last,%nplanes,%out_start,%index,%a,%b,%cx,%cy,%cz,%rem;
    .reg .b32 %shared_base,%shared_ptr,%shared_off;
    .reg .{t} %base,%offset,%address;
    .reg .f32 %minx,%miny,%minz,%width,%x,%y,%z,%ax,%ay,%az,%d,%distance,%best,%result;
    .shared .align 16 .b8 shared_planes[2048];

    mov.u32 %block, %ctaid.x;
    mov.u32 %threads, %ntid.x;
    mov.u32 %lane, %tid.x;
    mov.u32 %grid, %nctaid.x;
    and.b32 %block, %block, 65535;
    and.b32 %threads, %threads, 65535;
    and.b32 %lane, %lane, 65535;
    and.b32 %grid, %grid, 65535;
    mul.lo.u32 %stride, %threads, %grid;
    mul.lo.u32 %base_thread, %block, %threads;
    ld.param.u32 %num, [{count}];
    ld.param.f32 %width, [width];
    mov.u32 %prefix, 0;
    mov.u32 %shape, 0;
    mov.u32 %shared_base, shared_planes;

SHAPE:
    setp.ge.u32 %done, %shape, %num;
    @%done ret;
    {address('dimensions','%shape',12)}
    ld.global.u32 %nx, [%address];
    ld.global.u32 %ny, [%address+4];
    ld.global.u32 %nz, [%address+8];
    mul.lo.u32 %slice, %nx, %ny;
    mul.lo.u32 %cells, %slice, %nz;
    mov.u32 %start, %base_thread;
    setp.ge.u32 %active, %start, %prefix;
    @%active bra HAVE_START;
    sub.u32 %a, %prefix, %start;
    add.u32 %a, %a, %stride;
    sub.u32 %a, %a, 1;
    div.u32 %a, %a, %stride;
    mad.lo.u32 %start, %a, %stride, %start;
HAVE_START:
    sub.u32 %local_idx, %start, %prefix;
    setp.ge.u32 %done, %local_idx, %cells;
    @%done bra NEXT_SHAPE;

    {address('ranges','%shape',12)}
    ld.global.u32 %first, [%address];
    ld.global.u32 %last, [%address+4];
    ld.global.u32 %out_start, [%address+8];
    sub.u32 %nplanes, %last, %first;
    min.u32 %nplanes, %nplanes, 128;
    {address('minima','%shape',16)}
    ld.global.f32 %minx, [%address];
    ld.global.f32 %miny, [%address+4];
    ld.global.f32 %minz, [%address+8];

    mov.u32 %p, %lane;
LOAD_PLANE:
    setp.ge.u32 %done, %p, %nplanes;
    @%done bra PLANES_READY;
    add.u32 %index, %first, %p;
    {address('planes','%index',16)}
    ld.global.v4.f32 {{%ax,%ay,%az,%d}}, [%address];
    shl.b32 %shared_off, %p, 4;
    add.u32 %shared_ptr, %shared_base, %shared_off;
    st.shared.v4.f32 [%shared_ptr], {{%ax,%ay,%az,%d}};
    add.u32 %p, %p, %threads;
    bra LOAD_PLANE;
PLANES_READY:
    bar.sync 0;

    add.u32 %local_idx, %local_idx, %lane;
VOXEL:
    setp.ge.u32 %done, %local_idx, %cells;
    @%done bra SHAPE_DONE;
    div.u32 %cz, %local_idx, %slice;
    rem.u32 %rem, %local_idx, %slice;
    div.u32 %cy, %rem, %nx;
    rem.u32 %cx, %rem, %nx;
    cvt.rn.f32.u32 %x, %cx;
    cvt.rn.f32.u32 %y, %cy;
    cvt.rn.f32.u32 %z, %cz;
    add.ftz.f32 %x, %x, 0f3f000000;
    add.ftz.f32 %y, %y, 0f3f000000;
    add.ftz.f32 %z, %z, 0f3f000000;
    fma.rn.ftz.f32 %x, %width, %x, %minx;
    fma.rn.ftz.f32 %y, %width, %y, %miny;
    fma.rn.ftz.f32 %z, %width, %z, %minz;
    setp.eq.u32 %inside, 0, 0;
    mov.u32 %p, 0;
    mov.f32 %best, 0fd01502f9;
TEST_PLANE:
    setp.ge.u32 %done, %p, %nplanes;
    @%done bra STORE;
    shl.b32 %shared_off, %p, 4;
    add.u32 %shared_ptr, %shared_base, %shared_off;
    ld.shared.v4.f32 {{%ax,%ay,%az,%d}}, [%shared_ptr];
    mul.ftz.f32 %distance, %ay, %y;
    fma.rn.ftz.f32 %distance, %x, %ax, %distance;
    fma.rn.ftz.f32 %distance, %z, %az, %distance;
    add.ftz.f32 %distance, %d, %distance;
    setp.lt.ftz.f32 %front, %distance, 0f00000000;
    setp.gt.ftz.f32 %closer, %distance, %best;
    and.pred %closer, %closer, %front;
    @%closer mov.f32 %best, %distance;
    and.pred %inside, %inside, %front;
    add.u32 %p, %p, 1;
    bra TEST_PLANE;
STORE:
    selp.f32 %result, %best, 0f00000000, %inside;
    add.u32 %index, %local_idx, %out_start;
    {address('output','%index',4)}
    st.global.f32 [%address], %result;
    add.u32 %local_idx, %local_idx, %stride;
    bra VOXEL;
SHAPE_DONE:
    bar.sync 0;
NEXT_SHAPE:
    add.u32 %a, %cells, 127;
    and.b32 %a, %a, 0x000fff80;
    add.u32 %prefix, %prefix, %a;
    add.u32 %shape, %shape, 1;
    bra SHAPE;
}}
'''

if __name__=='__main__':
    for bits in (32,64):
        (WORK/f'rrb-voxelize-batched{bits}.ptx').write_text(kernel(bits))

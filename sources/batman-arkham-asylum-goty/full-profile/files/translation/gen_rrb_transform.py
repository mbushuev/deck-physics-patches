from pathlib import Path

ROOT=Path(__file__).resolve().parent
NAME='_Z25KernelTransformParticlesD11PxgGpuArrayI12PrbVectorPadES_IjES2_S_IKS0_ES4_S_IKjES6_S6_S_IK12PxcTransformEj'
ARRAYS=('positions','actors','mapping','local_a','local_b','actors_a','actors_b','local_map','pose')

def generate(bits):
    pointer=f'u{bits}'
    params=[f'.param .align 4 .b8 {name}[8]' if bits==32 else f'.param .u64 {name}' for name in ARRAYS]
    if bits==64:
        params.insert(4,'.param .u32 first_count')
    params.append('.param .u32 count')
    declarations=',\n    '.join(params)
    limit='local_a+4' if bits==32 else 'first_count'

    def address(name,index,stride):
        offset=(f'mul.lo.u32 %step, %{index}, {stride};' if bits==32
                else f'mul.wide.u32 %step, %{index}, {stride};')
        return f'''ld.param.{pointer} %base, [{name}];
    {offset}
    add.{pointer} %address, %base, %step;'''
    def read(name,index,out):
        return f'{address(name,index,4)}\n    ld.global.u32 %{out}, [%address];'
    def write(name,index,value):
        return f'{address(name,index,4)}\n    st.global.u32 [%address], %{value};'

    return f'''.version 6.4
.target sm_50
.address_size {bits}

.visible .entry {NAME}(
    {declarations}
) {{
    .reg .pred %stop;
    .reg .b32 %block,%threads,%lane,%i,%first,%n,%local,%body,%link;
    .reg .{pointer} %base,%step,%address;
    .reg .f32 %px,%py,%pz,%unused,%tx,%ty,%tz,%qx,%qy,%qz,%qw;
    .reg .f32 %nx,%ny,%nz,%cvx,%cvy,%cvz,%dot,%w2,%x,%y,%z,%zero;

    mov.u32 %block, %ctaid.x;
    mov.u32 %threads, %ntid.x;
    mov.u32 %lane, %tid.x;
    and.b32 %block, %block, 65535;
    and.b32 %threads, %threads, 65535;
    and.b32 %lane, %lane, 65535;
    mad.lo.u32 %i, %block, %threads, %lane;
    ld.param.u32 %n, [count];
    setp.ge.u32 %stop, %i, %n;
    @%stop ret;
    ld.param.u32 %first, [{limit}];
    setp.ge.u32 %stop, %i, %first;
    @%stop bra GROUP_B;

    {read('actors_a','i','body')}
    {read('local_map','i','link')}
    {address('local_a','i',16)}
    bra APPLY;

GROUP_B:
    sub.u32 %local, %i, %first;
    mov.u32 %link, 0xffffffff;
    {read('actors_b','local','body')}
    {address('local_b','local',16)}

APPLY:
    ld.global.v4.f32 {{%px,%py,%pz,%unused}}, [%address];
    {address('pose','body',28)}
    ld.global.f32 %tx, [%address];
    ld.global.f32 %ty, [%address+4];
    ld.global.f32 %tz, [%address+8];
    ld.global.f32 %qx, [%address+12];
    ld.global.f32 %qy, [%address+16];
    ld.global.f32 %qz, [%address+20];
    ld.global.f32 %qw, [%address+24];

    neg.f32 %nx, %qx;
    neg.f32 %ny, %qy;
    neg.f32 %nz, %qz;
    mul.ftz.f32 %cvx, %pz, %qy;
    fma.rn.ftz.f32 %cvx, %py, %nz, %cvx;
    mul.ftz.f32 %cvx, %cvx, %qw;
    add.ftz.f32 %cvx, %cvx, %cvx;
    mul.ftz.f32 %cvy, %px, %qz;
    fma.rn.ftz.f32 %cvy, %pz, %nx, %cvy;
    mul.ftz.f32 %cvy, %cvy, %qw;
    add.ftz.f32 %cvy, %cvy, %cvy;
    mul.ftz.f32 %cvz, %py, %qx;
    fma.rn.ftz.f32 %cvz, %px, %ny, %cvz;
    mul.ftz.f32 %cvz, %cvz, %qw;
    add.ftz.f32 %cvz, %cvz, %cvz;
    mul.ftz.f32 %dot, %py, %qy;
    fma.rn.ftz.f32 %dot, %px, %qx, %dot;
    fma.rn.ftz.f32 %dot, %pz, %qz, %dot;
    add.ftz.f32 %w2, %qw, %qw;
    fma.rn.ftz.f32 %w2, %qw, %w2, 0fbf800000;

    fma.rn.ftz.f32 %cvx, %px, %w2, %cvx;
    fma.rn.ftz.f32 %cvy, %py, %w2, %cvy;
    fma.rn.ftz.f32 %cvz, %pz, %w2, %cvz;
    mul.ftz.f32 %x, %dot, %qx;
    mul.ftz.f32 %y, %dot, %qy;
    mul.ftz.f32 %z, %dot, %qz;
    add.ftz.f32 %x, %x, %x;
    add.ftz.f32 %y, %y, %y;
    add.ftz.f32 %z, %z, %z;
    add.ftz.f32 %x, %x, %cvx;
    add.ftz.f32 %y, %y, %cvy;
    add.ftz.f32 %z, %z, %cvz;
    add.ftz.f32 %x, %tx, %x;
    add.ftz.f32 %y, %ty, %y;
    add.ftz.f32 %z, %tz, %z;
    mov.f32 %zero, 0f00000000;

    {address('positions','i',16)}
    st.global.v4.f32 [%address], {{%x,%y,%z,%zero}};
    {write('actors','i','body')}
    {write('mapping','i','link')}
    ret;
}}
'''

if __name__=='__main__':
    for bits in (32,64):
        (ROOT/f'rrb-transform{bits}.ptx').write_text(generate(bits))

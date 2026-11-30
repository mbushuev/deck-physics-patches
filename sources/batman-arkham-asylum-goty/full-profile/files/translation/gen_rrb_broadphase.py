from pathlib import Path

root = Path(__file__).resolve().parent
textures = ('particlePositionsTex','aabbMinTex','aabbMaxTex','sortedAabbMinTex','sortedAabbMaxTex')
symbols = (
    '_Z25KernelCalculateBodyAABBsD11PxgGpuArrayI12PrbVectorPadES1_S1_S_IjES2_jf',
    '_Z20KernelReorderArraysD11PxgGpuArrayI12PrbVectorPadES1_S_IjE6float3j',
    '_Z26KernelCountCollidingPairsD11PxgGpuArrayIjEj',
    '_Z26KernelWriteCollidingPairsD11PxgGpuArrayI5uint2ES_IjES2_S2_j',
)

def build(width, kind):
    ptr=f'u{width}'
    types = {
        'aabb': ['mins','maxs','unused','first','last'],
        'reorder': ['mins','maxs','ids'],
        'count': ['counts'],
        'write': ['pairs','counts','offsets','ids'],
    }
    params = [f'.param .align 4 .b8 {name}[8]' if width == 32 else f'.param .u64 {name}'
              for name in types[kind]]
    if kind=='reorder': params.append('.param .align 4 .b8 axis[12]')
    params.append('.param .u32 count')
    if kind=='aabb': params.append('.param .f32 padding')

    def indexed(base,index,shift):
        offset=(f'shl.b32 %offset, %{index}, {shift};' if width==32 else
                f'mul.wide.u32 %offset, %{index}, {1 << shift};')
        return f'ld.param.{ptr} %address, [{base}];\n    {offset}\n    add.{ptr} %address, %address, %offset;'
    def read_u32(base,index,out):
        return f'{indexed(base,index,2)}\n    ld.global.u32 %{out}, [%address];'
    def bind(name,out,index):
        return f'tex.1d.v4.f32.s32 {{{", ".join(out)}}}, [{name},{{%{index}}}];'
    def store4(name,values):
        return f'{indexed(name,"i",4)}\n    st.global.v4.f32 [%address], {{{", ".join(values)}}};'
    lower=['%l0','%l1','%l2','%l3']
    upper=['%h0','%h1','%h2','%h3']
    if kind=='aabb':
        code=f"""
    {read_u32('first','i','j')}
    {read_u32('last','i','end')}
    mov.f32 %l3, 0f00000000;
    mov.f32 %h3, 0f00000000;
"""
        for low,high in zip(lower[:3],upper[:3]):
            code+=f'    mov.f32 {low}, 0f7f7fffff;\n    mov.f32 {high}, 0fff7fffff;\n'
        code+=f"""
LOOP:
    setp.ge.u32 %done, %j, %end;
    @%done bra OUTPUT;
    {bind(textures[0],['%x','%y','%z','%w'],'j')}
"""
        for xyz,lo,hi in zip(('%x','%y','%z'),lower[:3],upper[:3]):
            code+=f'    min.ftz.f32 {lo}, {xyz}, {lo};\n    max.ftz.f32 {hi}, {xyz}, {hi};\n'
        code+="""
    add.u32 %j, %j, 1;
    bra LOOP;
OUTPUT:
    ld.param.f32 %x, [padding];
"""
        for lo,hi in zip(lower[:3],upper[:3]):
            code+=f'    sub.ftz.f32 {lo}, {lo}, %x;\n    add.ftz.f32 {hi}, {hi}, %x;\n'
        code+=f'    {store4("mins",lower)}\n    {store4("maxs",upper)}\n'
    elif kind=='reorder':
        code=f"""
    {read_u32('ids','i','j')}
    {bind(textures[1],lower,'j')}
    {bind(textures[2],upper,'j')}
    ld.param.f32 %x, [axis];
    ld.param.f32 %y, [axis+4];
    ld.param.f32 %z, [axis+8];
"""
        for x0,x1,x2,x3 in (lower,upper):
            code+=f'''    mul.ftz.f32 {x3}, {x1}, %y;
    fma.rn.ftz.f32 {x3}, {x0}, %x, {x3};
    fma.rn.ftz.f32 {x3}, {x2}, %z, {x3};
'''
        code+=f'    {store4("mins",lower)}\n    {store4("maxs",upper)}\n'
    else:
        code=''
        if kind=='write':
            code+=f'''
    {read_u32('counts','i','hits')}
    setp.eq.u32 %done, %hits, 0;
    @%done ret;
    {read_u32('offsets','i','slot')}
    {read_u32('ids','i','id0')}
'''
        code+=f'''
    {bind(textures[3],lower,'i')}
    {bind(textures[4],upper,'i')}
'''
        if kind=='count':
            code+='''    mov.u32 %slot, 0;
    setp.eq.ftz.f32 %done, %l0, 0f7f7fffff;
    @%done bra OUTPUT;
'''
        code+=f'''
    add.u32 %j, %i, 1;
LOOP:
    setp.ge.u32 %done, %j, %n;
    @%done bra OUTPUT;
    {bind(textures[3],['%x','%y','%z','%w'],'j')}
    setp.lt.ftz.f32 %done, %h3, %w;
    @%done bra OUTPUT;
    {bind(textures[4],['%u','%v','%q','%w'],'j')}
'''
        for lo,hi,rmin,rmax in zip(lower[:3],upper[:3],('%x','%y','%z'),('%u','%v','%q')):
            code+=f'''    setp.lt.ftz.f32 %done, {hi}, {rmin};
    @%done bra NEXT;
    setp.gt.ftz.f32 %done, {lo}, {rmax};
    @%done bra NEXT;
'''
        if kind=='write':
            code+=f'''    {read_u32('ids','j','id1')}
    {indexed('pairs','slot',3)}
    st.global.v2.u32 [%address], {{%id0,%id1}};
'''
        code+='''    add.u32 %slot, %slot, 1;
NEXT:
    add.u32 %j, %j, 1;
    bra LOOP;
OUTPUT:
'''
        if kind=='count':
            code+=f'    {indexed("counts","i",2)}\n    st.global.u32 [%address], %slot;\n'

    param_text=',\n    '.join(params)
    symbol=symbols[list(types).index(kind)]
    return f'''
.visible .entry {symbol}(
    {param_text}
) {{
    .reg .pred %done;
    .reg .u32 %block,%threads,%thread,%i,%j,%n,%end,%slot,%hits,%id0,%id1;
    .reg .{ptr} %offset,%address;
    .reg .f32 %l0,%l1,%l2,%l3,%h0,%h1,%h2,%h3,%x,%y,%z,%w,%u,%v,%q;
    mov.u32 %block, %ctaid.x;
    mov.u32 %threads, %ntid.x;
    mov.u32 %thread, %tid.x;
    and.b32 %block, %block, 65535;
    and.b32 %threads, %threads, 65535;
    and.b32 %thread, %thread, 65535;
    mad.lo.u32 %i, %block, %threads, %thread;
    ld.param.u32 %n, [count];
    setp.ge.u32 %done, %i, %n;
    @%done ret;
{code}
    ret;
}}
'''

if __name__=='__main__':
    for width in (32,64):
        name='rrb-axis-pe32/rrb-axis-projection32.ptx' if width==32 else 'rrb-axis-projection.ptx'
        text=(root/name).read_text()
        decl='\n'.join(f'.global .texref {name};' for name in textures)
        kernels=''.join(build(width,stage) for stage in ('aabb','reorder','count','write'))
        (root/f'rrb-broadphase{width}.ptx').write_text(text+'\n'+decl+'\n'+kernels)

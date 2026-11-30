from pathlib import Path
import json
import runpy
import struct
import sys

common = runpy.run_path(str(Path(__file__).with_name('lift-fermi-sm10-solver.py')))
register = common['register']
BoundsInstruction = runpy.run_path(str(Path(__file__).with_name('lift-fermi-rrb-aabb.py')))['BoundsInstruction']


class HashInstruction(BoundsInstruction):
    def translate(self, op, args):
        if op == 'IMNMX':
            out, a, b, condition = args
            if condition not in ('pt', '!pt'):
                raise ValueError('Unexpected min/max predicate')
            self.emit(f'{"min" if condition == "pt" else "max"}.s32 {register(out)}, {self.operands((a, b))}')
        elif op in ('F2F.FTZ.FLOOR', 'F2I.FTZ.TRUNC'):
            out, value = args
            convert = {'F2F.FTZ.FLOOR': 'cvt.rmi.ftz.f32.f32',
                       'F2I.FTZ.TRUNC': 'cvt.rzi.ftz.s32.f32'}[op]
            self.emit(f'{convert} {register(out)}, {self.read(value, floating=True)}')
        else:
            super().translate(op, args)


def abi(sections, name):
    attrs = common['parameter_metadata'](sections['.nv.info.' + name])
    args = tuple(item[0] for item in struct.iter_unpack('<I', attrs[12][0]))
    _, base, span = struct.unpack('<IHH', attrs[10][0])
    instructions = len(sections['.text.' + name]) // 8
    return dict(kernel=name, args=args, base=base, span=span, count=instructions,
                textures={}, sm11=False, constant_declaration='')


def reorder(kernel, textures):
    return f'''
.global .texref {textures[0]};
.global .texref {textures[1]};

.visible .entry {kernel}(
    .param .align 4 .b8 arg0[8], .param .align 4 .b8 arg8[8],
    .param .align 4 .b8 arg10[8], .param .align 4 .b8 arg18[8],
    .param .align 4 .b8 arg20[8], .param .align 4 .b8 arg28[8],
    .param .align 4 .b8 arg30[8]
) {{
    .reg .b32 %i, %block, %width, %lane, %n, %last, %next;
    .reg .b32 %hashes, %indices, %positions, %starts, %ends;
    .reg .b32 %current, %previous, %address, %source_index, %actor_id;
    .reg .b32 %discard<3>;
    .reg .f32 %x, %y, %z, %w, %unused;
    .reg .pred %test;

    mov.u32 %block, %ctaid.x;
    mov.u32 %width, %ntid.x;
    mov.u32 %lane, %tid.x;
    and.b32 %block, %block, 65535;
    and.b32 %width, %width, 65535;
    and.b32 %lane, %lane, 65535;
    mad.lo.u32 %i, %block, %width, %lane;
    ld.param.u32 %n, [arg18+4];
    setp.ge.u32 %test, %i, %n;
    @%test ret;

    ld.param.u32 %hashes, [arg18];
    ld.param.u32 %positions, [arg0];
    ld.param.u32 %starts, [arg8];
    ld.param.u32 %ends, [arg10];
    ld.param.u32 %indices, [arg20];
    mad.lo.u32 %address, %i, 4, %hashes;
    ld.global.u32 %current, [%address];
    setp.eq.u32 %test, %i, 0;
    @%test bra FIRST;
    add.u32 %address, %address, -4;
    ld.global.u32 %previous, [%address];
    setp.eq.u32 %test, %previous, %current;
    @%test bra LAST;
    mad.lo.u32 %address, %previous, 4, %ends;
    st.global.u32 [%address], %i;
FIRST:
    mad.lo.u32 %address, %current, 4, %starts;
    st.global.u32 [%address], %i;
LAST:
    add.u32 %last, %n, -1;
    setp.ne.u32 %test, %i, %last;
    @%test bra GATHER;
    mad.lo.u32 %address, %current, 4, %ends;
    add.u32 %next, %i, 1;
    st.global.u32 [%address], %next;
GATHER:
    mad.lo.u32 %address, %i, 4, %indices;
    ld.global.u32 %source_index, [%address];
    tex.1d.v4.f32.s32 {{%x, %y, %z, %unused}}, [{textures[0]},{{%source_index}}];
    tex.1d.v4.u32.s32 {{%actor_id, %discard0, %discard1, %discard2}}, [{textures[1]},{{%source_index}}];
    cvt.rn.f32.u32 %w, %actor_id;
    mad.lo.u32 %address, %i, 16, %positions;
    st.global.v4.f32 [%address], {{%x, %y, %z, %w}};
    ret;
}}
'''


def main():
    cubin, disassembly, target = map(Path, sys.argv[1:])
    sections = common['elf_sections'](cubin)
    kernel_names = [name[6:] for name in sections if name.startswith('.text.')]
    hash_name, = (name for name in kernel_names if name.startswith('_Z17KernelRBCalcHash'))
    reorder_name, = (name for name in kernel_names if name.startswith('_Z35KernelRBReorderPosAndFindCellStart'))
    hash_abi, reorder_abi = [abi(sections, name) for name in (hash_name, reorder_name)]
    if (hash_abi['base'], hash_abi['span'], hash_abi['args'], hash_abi['count']) != (32, 40, (0, 8, 16, 24, 32, 36), 57):
        raise ValueError('Unexpected legacy hash signature')
    if (reorder_abi['base'], reorder_abi['span'], reorder_abi['args'], reorder_abi['count']) != (32, 56, tuple(range(0, 56, 8)), 53):
        raise ValueError('Unexpected legacy reorder signature')
    symbols = list(struct.iter_unpack('<IIIBBH', sections['.symtab']))
    bindings = sections['.nv.images.' + reorder_name]
    textures = {binding: common['string_at'](sections['.strtab'], symbols[symbol][0])
                for symbol, binding in struct.iter_unpack('<II', bindings)}
    if textures != {0: 'inputPositionsTex', 1: 'inputParticleBodyIndicesTex'}:
        raise ValueError('Unexpected particle textures')
    sass = disassembly.read_text().split('Function : ' + reorder_name, 1)[0]
    instructions = common['parse'](sass, hash_name, hash_abi['count'])
    hash_source = common['lift'](hash_abi, instructions, instruction_class=HashInstruction)
    target.write_text(hash_source + reorder(reorder_name, textures))
    print(json.dumps({'hash': hash_abi, 'reorder': reorder_abi, 'textures': textures,
                      'reorder_barrier': 'read preceding immutable hash from global memory'}))


if __name__ == '__main__':
    main()

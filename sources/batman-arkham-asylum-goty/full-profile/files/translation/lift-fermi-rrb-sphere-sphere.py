from pathlib import Path
import json
import re
import runpy
import struct
import sys

root = Path(__file__).resolve().parent
common = runpy.run_path(str(root / 'lift-fermi-sm10-solver.py'))
hash_lifter = runpy.run_path(str(root / 'gen-rrb-sort.py'))
HashInstruction = hash_lifter['HashInstruction']
register = common['register']


class SphereContactInstruction(HashInstruction):
    def translate(self, op, args):
        if op in ('SHL.W', 'SHR.U32.W'):
            out, source, count = args
            if int(count, 16) >= 32:
                raise ValueError('Unexpected shift width')
            kind = 'shl.b32' if op == 'SHL.W' else 'shr.u32'
            self.emit(f'{kind} {register(out)}, {self.operands((source, count))}')
        elif op == 'F2I.FTZ.U32.F32.TRUNC':
            out, source = args
            self.emit(f'cvt.rzi.ftz.u32.f32 {register(out)}, {self.read(source, floating=True)}')
        elif op == 'I2I.S32.S32':
            out, source = args
            if not (source.startswith('|') and source.endswith('|')):
                raise ValueError('Unexpected signed conversion')
            self.emit(f'abs.s32 {register(out)}, {register(source[1:-1])}')
        elif op == 'MUFU.RSQ':
            out, source = args
            self.emit(f'rsqrt.approx.ftz.f32 {register(out)}, {self.read(source, floating=True)}')
        elif op in ('LDL', 'STL'):
            addr, reg = args if op == 'STL' else reversed(args)
            match = common['MEM'].fullmatch(addr)
            if not match:
                raise ValueError(f'Unexpected thread-local operand {addr}')
            base, offset = match.groups()
            index = self.temporary()
            self.emit(f'add.u32 {index}, %cell_base, {register(base)}')
            addr = f'[{index}{("+" + offset) if offset else ""}]'
            if op == 'STL':
                self.emit(f'st.local.u32 {addr}, {register(reg)}')
            else:
                self.emit(f'ld.local.u32 {register(reg)}, {addr}')
        elif op == 'TLD.LZ.T':
            out, index, binding, dimension, mask = args
            if dimension != '1D' or mask not in ('0x1', '0x7', '0xf'):
                raise ValueError(f'Unexpected texture operand {args}')
            binding = self.abi['textures'][int(binding, 16)]
            ty = 'f32' if 'Positions' in binding else 'u32'
            scratch = [f'%{"tex" if ty == "f32" else "utex"}{i}' for i in range(4)]
            components = ', '.join(scratch)
            self.emit(f'tex.1d.v4.{ty}.s32 {{{components}}}, [{binding},{{{register(index)}}}]')
            target = int(out[1:])
            for i in range(int(mask, 16).bit_count()):
                self.emit(f'mov.b32 %r{target+i}, {scratch[i]}')
        else:
            super().translate(op, args)


def translate_function(abi, sass):
    instructions = common['parse'](sass, abi['kernel'], abi['count'])
    break_targets = [args[0] for _, _, op, args in instructions if op == 'PBK']
    for pc, pred, op, args in instructions:
        if op == 'PBK':
            yield pc, pred, 'NOP', ['CC.T']
        elif op == 'BRK':
            if len(break_targets) != 1:
                raise ValueError('Unexpected number of active break targets')
            yield pc, pred, 'BRA', break_targets
        else:
            yield pc, pred, op, args


def main():
    cubin, asm, pt = map(Path, sys.argv[1:])
    sections = common['elf_sections'](cubin)
    symbols = list(struct.iter_unpack('<IIIBBH', sections['.symtab']))
    targets = (('_Z29grbCountSphereSphereContacts', 97, 68),
               ('_Z28grbMakeSphereSphereContacts', 224, 208))
    tex_names = {
        common['string_at'](sections['.strtab'], offset)
        for offset, _, _, info, _, index in symbols
        if info == 0x1a and index == 0
    }
    entries = []
    reports = []
    for prefix, count, span in targets:
        sass, = (part for part in asm.read_text().split('Function : ')[1:] if part.startswith(prefix))
        function = sass.splitlines()[0]
        abi = hash_lifter['abi'](sections, function)
        if (abi['count'], abi['span'], abi['base']) != (count, span, 32):
            raise ValueError('Unexpected legacy sphere contact signature')
        bindings = sections['.nv.images.' + function]
        abi['textures'] = {binding: common['string_at'](sections['.strtab'], symbols[symbol][0])
                           for symbol, binding in struct.iter_unpack('<II', bindings)}
        # PTX private storage replaces Fermi local scratch for 27 occupied cells.
        abi['local_registers'] = (
            '    .local .align 4 .b8 occupied_cells[112];',
            '    .reg .u32 %cell_base;',
            '    .reg .u32 %utex<4>;',
        )
        c16 = sections.get('.nv.constant16.' + function)
        if c16:
            abi['fixed_constant_16'], = struct.unpack('<I', c16)
        instructions = list(translate_function(abi, 'Function : ' + sass))
        source = common['lift'](abi, instructions, instruction_class=SphereContactInstruction)
        source = source.replace('    setp.eq.u32 %always', '    mov.u32 %cell_base, occupied_cells;\n    setp.eq.u32 %always', 1)
        entries.append(source[source.index('.visible .entry'):])
        tex_names.update(abi['textures'].values())
        reports.append(abi)
    prefix = '.version 6.4\n.target sm_50\n.address_size 32\n'
    texture_defs = '\n'.join(f'.global .texref {name};' for name in sorted(tex_names))
    initial = sections['.nv.constant2']
    if len(initial) != 48:
        raise ValueError('Unexpected collision filter layout')
    data = ', '.join(str(value) for value in initial)
    global_def = f'.visible .const .align 4 .b8 cCollisionFilterState[48] = {{{data}}};\n'
    pt.write_text(prefix + global_def + texture_defs + '\n\n' + '\n'.join(entries))
    print(json.dumps(reports, indent=2))


if __name__ == '__main__':
    main()

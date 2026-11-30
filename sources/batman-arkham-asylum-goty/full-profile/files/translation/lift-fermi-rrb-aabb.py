from collections import Counter
from pathlib import Path
import json
import runpy
import struct
import sys

solver = runpy.run_path(str(Path(__file__).with_name('lift-fermi-sm10-solver.py')))
Instruction = solver['Instruction']
register = solver['register']
as_mem = solver['as_mem']


class BoundsInstruction(Instruction):
    def translate(self, op, args):
        if op == 'BFE.U32':
            out, source, field = args
            width, shift = divmod(int(field, 16), 256)
            self.emit(f'bfe.u32 {register(out)}, {self.read(source)}, {shift}, {width}')
            return
        if op in ('STL', 'STL.64'):
            location, source = args
            if (op, location) == ('STL', '[0x4]'):
                self.emit(f'mov.b32 %triangle0, {register(source)}')
            elif (op, location) == ('STL.64', '[0x8]'):
                base = int(source[1:])
                self.emit(f'mov.b32 %triangle1, {register(source)}')
                self.emit(f'mov.b32 %triangle2, %r{base+1}')
            else:
                raise ValueError(f'Unexpected local store {args}')
            return
        if op == 'LDL':
            out, location = args
            if location != '[R8]':
                raise ValueError(f'Unexpected triangle offset {location}')
            self.emit('setp.eq.u32 %triangle_first, %r8, 4')
            self.emit('setp.eq.u32 %triangle_second, %r8, 8')
            self.emit(f'selp.b32 {register(out)}, %triangle1, %triangle2, %triangle_second')
            self.emit(f'selp.b32 {register(out)}, %triangle0, {register(out)}, %triangle_first')
            return
        if op == 'ST.128':
            addr, source = args
            first = int(source[1:])
            words = ', '.join(f'%r{index}' for index in range(first, first + 4))
            self.emit(f'st.global.v4.u32 {as_mem(addr)}, {{{words}}}')
            return
        super().translate(op, args)


def read_abi(path):
    sections = solver['elf_sections'](path)
    name, = (key[6:] for key in sections if key.startswith('.text.'))
    if not name.startswith('_Z20calculateConvexAABB'):
        raise ValueError('Unexpected entry name')
    info = sections['.nv.info.' + name]
    fields = solver['parameter_metadata'](info)
    positions = tuple(item[0] for item in struct.iter_unpack('<I', fields[12][0]))
    _, base, span = struct.unpack('<IHH', fields[10][0])
    constant, = struct.unpack('<I', sections['.nv.constant16.' + name])
    if (base, span, positions, constant) != (0x20, 104, tuple(range(0, 104, 8)), 0xbf800000):
        raise ValueError('Unexpected convex-AABB ABI')
    count = len(sections['.text.' + name]) // 8
    if count != 186:
        raise ValueError('Unexpected convex-AABB program size')
    return dict(kernel=name, base=base, span=span, args=positions, count=count,
                textures={}, sm11=False, fixed_constant_16=constant,
                constant_declaration='', local_registers=(
                    '    .reg .b32 %triangle<3>;',
                    '    .reg .pred %triangle_first, %triangle_second;'))


def main():
    cubin, sass, ptx = map(Path, sys.argv[1:])
    abi = read_abi(cubin)
    instructions = solver['parse'](sass.read_text(), abi['kernel'], abi['count'])
    source = solver['lift'](abi, instructions, instruction_class=BoundsInstruction)
    ptx.write_text(source)
    print(json.dumps(abi | {'instruction_variants': len(Counter(row[2] for row in instructions))}))


if __name__ == '__main__':
    main()

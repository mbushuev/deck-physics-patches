from pathlib import Path
from collections import deque
import argparse
import json
import re
import runpy
import struct

ROOT = Path(__file__).resolve().parent
OLD = runpy.run_path(str(ROOT / 'lift-fermi-sm10-solver.py'))
Instruction = OLD['Instruction']
register = OLD['register']
REG = OLD['REG']
CONSTANT = re.compile(r'c\s*\[(0x[0-9a-f]+)\]\s*\[(.+)\]')
ADDRESS = re.compile(r'\[((?:R[0-9]+|RZ)?)(?:\+)?(-?0x[0-9a-f]+)?\]')
SOURCE_FN = re.compile(r'Function : (\w+)\n')


def read_elf(path):
    data = path.read_bytes()
    if data[:6] != b'\x7fELF\x01\x01':
        raise ValueError('Expected a Fermi ELF32 image')
    start, = struct.unpack_from('<I', data, 32)
    stride, count, strings = struct.unpack_from('<HHH', data, 46)
    rows = [struct.unpack_from('<10I', data, start + i * stride) for i in range(count)]
    string_table = data[rows[strings][4]:rows[strings][4] + rows[strings][5]]
    sections = {}
    for row in rows:
        name = OLD['string_at'](string_table, row[0])
        sections[name] = bytes(row[5]) if row[1] == 8 else data[row[4]:row[4] + row[5]]
    return sections


def named_constants(sections):
    visible = {}
    bank = list(sections).index('.nv.constant2') if '.nv.constant2' in sections else -1
    for name, offset, size, info, _, index in struct.iter_unpack('<IIIBBH', sections['.symtab']):
        if bank == index and info == 0x11:
            visible[offset] = (OLD['string_at'](sections['.strtab'], name), size)
    return visible


def load_function(name, sections, asm):
    output = dict(kernel=name, textures={}, sm11=False, const16=b'')
    meta = OLD['parameter_metadata'](sections['.nv.info.' + name])
    _, start, span = struct.unpack('<IHH', meta[10][0])
    args = tuple(value[0] for value in struct.iter_unpack('<I', meta[12][0]))
    if start != 0x20 or args[0] != 0 or tuple(sorted(set(args))) != args or args[-1] >= span:
        raise ValueError('Unexpected kernel argument metadata')
    data = sections['.text.' + name]
    instructions = OLD['parse'](asm, name, len(data) // 8)
    output.update(base=start, args=args, span=span, count=len(instructions),
                  local_bytes=len(sections.get('.nv.local.' + name, b'')),
                  shared_bytes=len(sections.get('.nv.shared.' + name, b'')),
                  const16=sections.get('.nv.constant16.' + name, b''),
                  const2=sections.get('.nv.constant2', b''))
    output['named_constants'] = named_constants(sections)
    output['generic_local'] = any(
        CONSTANT.fullmatch(value)
        and int(CONSTANT.fullmatch(value)[1], 16) == 0
        and CONSTANT.fullmatch(value)[2] == '0x4'
        for _, _, _, args in instructions for value in args
    )
    output['dynamic_shared'] = any(op.startswith(('LDS', 'STS'))
                                   for _, _, op, _ in instructions) and not output['shared_bytes']
    if bindings := sections.get('.nv.images.' + name):
        symbols = list(struct.iter_unpack('<IIIBBH', sections['.symtab']))
        output['textures'] = {
            binding: OLD['string_at'](sections['.strtab'], symbols[symbol][0])
            for symbol, binding in struct.iter_unpack('<II', bindings)
        }
    return output, instructions


class FermiInstruction(Instruction):
    """Translate one instruction without changing the remaining register state."""

    def read(self, operand, floating=False, full_immediate=False):
        if operand.startswith('~'):
            if floating:
                raise ValueError(operand)
            source = self.read(operand[1:], full_immediate=full_immediate)
            result = self.temporary()
            self.emit(f'not.b32 {result}, {source}')
            return result
        signed = operand.startswith('-')
        plain = operand[1:] if signed else operand
        if floating and full_immediate and plain.startswith('0x'):
            bits = int(plain, 16) ^ (0x80000000 if signed else 0)
            return f'0f{bits:08x}'
        if plain.startswith('c'):
            found = CONSTANT.fullmatch(plain)
            if not found:
                raise ValueError(operand)
            section = int(found[1], 16)
            offset = found[2]
            if section == 0 and offset == '0x4' and self.abi['generic_local']:
                if signed or floating:
                    raise ValueError('Arithmetic on the Fermi local-window base')
                return '0'
            if section in (2, 16):
                if section == 2:
                    value = self.constant2(offset, 'u32')
                else:
                    offset = int(offset, 16)
                    bits, = struct.unpack_from('<I', self.abi['const16'], offset)
                    value = f'0f{bits:08x}' if floating else str(bits)
                if signed:
                    result = self.temporary()
                    self.emit(f'{"neg.ftz.f32" if floating else "neg.s32"} {result}, {value}')
                    return result
                return value
        return super().read(operand, floating, full_immediate)

    def constant2(self, offset, kind):
        if not self.abi['const2']:
            raise ValueError('Missing constant bank 2')
        value = self.temporary()
        if offset.startswith('0x'):
            index = int(offset, 16)
            symbol, relative = 'constant_bank_2', index
            for start, (name, size) in self.abi['named_constants'].items():
                if start <= index < start + size:
                    symbol, relative = name, index - start
                    break
            addr = f'[{symbol}+{relative}]'
        else:
            addr = self.address(f'[{offset}]', 'constant')
        self.emit(f'ld.const.{kind} {value}, {addr}')
        return value

    def predicate(self, operand):
        negative = operand.startswith('!')
        name = operand.lstrip('!')
        value = OLD['as_pred'](name)
        if not negative:
            return value
        result = '%negate_pred'
        self.emit(f'not.pred {result}, {value}')
        return result

    def address(self, operand, space):
        match = ADDRESS.fullmatch(operand)
        if not match:
            raise ValueError(f'Unhandled {space} address {operand}')
        base, displacement = match.groups()
        delta = int(displacement, 16) if displacement else 0
        symbol = {
            'global': '', 'local': '%local_base', 'shared': '%shared_base',
            'constant': '%const_base',
        }[space]
        if base and base != 'RZ':
            reg = register(base)
            if symbol:
                addr = self.temporary()
                self.emit(f'add.u32 {addr}, {reg}, {symbol}')
            else:
                addr = reg
        elif symbol:
            addr = symbol
        else:
            return f'[{delta}]'
        if delta < 0:
            result = self.temporary()
            self.emit(f'add.u32 {result}, {addr}, {delta}')
            return f'[{result}]'
        return f'[{addr}+{delta}]' if delta else f'[{addr}]'

    def memory(self, op, args):
        kind = op.split('.', 1)[0]
        mode = op.partition('.')[2]
        load = kind.startswith('LD')
        space = {'LDL': 'local', 'STL': 'local',
                 'LDS': 'shared', 'STS': 'shared'}.get(kind, 'global')
        value, address = args if load else reversed(args)
        loc = self.address(address, space)
        n = {'64': 2, '128': 4}.get(mode, 1)
        suffix = {
            '': 'u32', '64': 'u32', '128': 'u32', 'LU': 'u32', 'CV': 'u32',
            'U8': 'u8', 'U16': 'u16', 'S8': 's8' if load else 'b8',
        }.get(mode)
        if suffix is None:
            raise ValueError(op)
        if n > 1:
            index = int(REG.fullmatch(value)[1])
            regs = ', '.join(f'%r{i}' for i in range(index, index + n))
            value = '{' + regs + '}'
            suffix = f'v{n}.{suffix}'
        else:
            value = register(value) if load else self.read(value)
        access = 'ld' if load else 'st'
        volatile = '.volatile' if (space == 'shared' or mode == 'CV') else ''
        first, second = (value, loc) if load else (loc, value)
        self.emit(f'{access}{volatile}.{space}.{suffix} {first}, {second}')

    def logic(self, op, args):
        out, a, b = args
        full = op.startswith('LOP32I')
        action = op.partition('.')[2]
        dst = register(out)
        if action in ('PASS', 'PASS_B'):
            self.emit(f'mov.b32 {dst}, {self.read(b, full_immediate=full)}')
        else:
            src = self.operands((a, b), wide=full)
            action = {'AND': 'and', 'OR': 'or', 'XOR': 'xor'}[action]
            self.emit(f'{action}.b32 {dst}, {src}')

    def compare(self, op, args):
        kind, cond, *flags = op.split('.')
        predicate = kind.endswith('P')
        if predicate:
            dest, complement, lhs, rhs, other = args
            if complement != 'pt':
                raise ValueError(f'Complement output {op} {args}')
            out = self.predicate(dest)
        else:
            dest, lhs, rhs, other = args
            out = '%numeric_pred'
        fp = kind == 'FSETP'
        inputs = self.operands((lhs, rhs), fp)
        suffix = 'ftz.f32' if fp else ('u32' if 'U32' in flags else 's32')
        combine = flags[-1].lower()
        if combine not in ('and', 'or'):
            raise ValueError(op)
        if other == 'pt' and combine == 'and':
            self.emit(f'setp.{cond.lower()}.{suffix} {out}, {inputs}')
        else:
            self.emit(f'setp.{cond.lower()}.{suffix} %comparison, {inputs}')
            gate = self.predicate(other)
            self.emit(f'{combine}.pred {out}, %comparison, {gate}')
        if not predicate:
            self.emit(f'selp.b32 {register(dest)}, 0xffffffff, 0, {out}')

    def translate(self, op, args):
        if op.startswith(('FSETP.', 'ISETP.', 'ISET.')):
            self.compare(op, args)
            return
        if op.split('.')[0] in ('LD', 'LDU', 'LDL', 'LDS', 'ST', 'STL', 'STS'):
            self.memory(op, args)
            return
        if op.startswith(('LOP.', 'LOP32I.')):
            self.logic(op, args)
            return
        if op in ('LDC', 'LDC.S8'):
            out, operand = args
            m = CONSTANT.fullmatch(operand)
            if not m or m[1] != '0x2':
                raise ValueError(f'Unexpected LDC operand {operand}')
            value = self.constant2(m[2], 's8' if op.endswith('.S8') else 'u32')
            self.emit(f'mov.b32 {register(out)}, {value}')
            return
        if op.startswith(('ICMP.', 'FCMP.')):
            out, a, b, test = args
            fp = op.startswith('FCMP')
            cond = op.split('.')[1].lower()
            kind = 'ftz.f32' if fp else ('u32' if '.U32' in op else 's32')
            value = self.read(test, fp)
            zero = '0f00000000' if fp else '0'
            self.emit(f'setp.{cond}.{kind} %numeric_pred, {value}, {zero}')
            data = self.operands((a, b))
            self.emit(f'selp.b32 {register(out)}, {data}, %numeric_pred')
            return
        if op == 'NOP' and args in ([], ['CC.T']):
            return
        if op == 'SEL':
            out, a, b, pred = args
            self.emit(f'selp.b32 {register(out)}, {self.operands((a, b))}, {self.predicate(pred)}')
            return
        if op == 'S2R':
            out, name = args
            special = {'SR_LaneId': '%laneid', 'SR_CTAid_Y': '%ctaid.y'}
            self.emit(f'mov.u32 {register(out)}, {(special | OLD["SPECIAL"])[name]}')
            return
        if op.startswith(('SHARED.EQ', 'SHARED.NE')):
            out, complement, pointer, other = args
            if complement != 'pt':
                raise ValueError(op)
            equal = op.startswith('SHARED.EQ')
            if op.endswith('.GLOBAL'):
                # The original function takes this buffer from its host ABI.
                # A caller cannot pass a CTA-private address in that slot.
                test = '%never' if equal else '%always'
            else:
                self.emit(f'isspacep.shared %comparison, {self.read(pointer)}')
                if not equal:
                    self.emit('not.pred %comparison, %comparison')
                test = '%comparison'
            self.emit(f'and.pred {self.predicate(out)}, {test}, {self.predicate(other)}')
            return
        if op == 'UNEXPECTED.SHARED':
            self.emit('trap')
            return
        if op.startswith('SHARED.ATOMIC.'):
            old, addr, value, new, flag = args
            action = op.rsplit('.', 1)[1].lower()
            kind = 'u32' if action == 'add' else 'b32'
            location = self.address(addr, 'global')
            pointer = self.temporary()
            self.emit(f'cvta.to.shared.u32 {pointer}, {location[1:-1]}')
            value = self.read(value)
            self.emit(f'atom.shared.{action}.{kind} {register(old)}, [{pointer}], {value}')
            self.emit(f'{action}.{kind} {register(new)}, {register(old)}, {value}')
            self.emit(f'or.pred {self.predicate(flag)}, %always, %always')
            return
        if op == 'TLD.LZ.T':
            self.texture_load(args)
            return
        if op == 'TEX.T':
            self.texture_rect(args)
            return
        if op == 'F2F.FTZ.PASS':
            out, source = args
            self.emit(f'mul.ftz.f32 {register(out)}, {self.read(source, True)}, 0f3f800000')
            return
        if op in ('IMNMX', 'IMNMX.U32'):
            out, left, right, select = args
            if select not in ('pt', '!pt'):
                raise ValueError(op)
            arithmetic = 'min' if select == 'pt' else 'max'
            kind = 'u32' if op.endswith('.U32') else 's32'
            self.emit(f'{arithmetic}.{kind} {register(out)}, {self.operands((left, right))}')
            return
        if op == 'BFE.U32':
            out, value, spec = args
            width, shift = divmod(int(spec, 16), 256)
            self.emit(f'bfe.u32 {register(out)}, {self.read(value)}, {shift}, {width}')
            return
        if op in ('SHL.W', 'SHR.U32.W', 'SHR.W'):
            out, value, shift = args
            word = self.read(value)
            amount = self.read(shift)
            masked = self.temporary()
            self.emit(f'and.b32 {masked}, {amount}, 31')
            instr = {'SHL.W': 'shl.b32', 'SHR.U32.W': 'shr.u32', 'SHR.W': 'shr.s32'}[op]
            self.emit(f'{instr} {register(out)}, {word}, {masked}')
            return
        if op in ('I2I.S32.S8', 'I2I.S32.S16', 'I2I.S32.U16', 'I2I.S32.S32'):
            out, value = args
            if op.endswith('.U16'):
                self.emit(f'and.b32 {register(out)}, {self.read(value)}, 0xffff')
            elif op.endswith('.S32'):
                if value.startswith('|') and value.endswith('|'):
                    self.emit(f'abs.s32 {register(out)}, {register(value[1:-1])}')
                else:
                    self.emit(f'mov.b32 {register(out)}, {self.read(value)}')
            else:
                width = int(op.rsplit('S', 1)[1])
                self.emit(f'bfe.s32 {register(out)}, {self.read(value)}, 0, {width}')
            return
        conversions = {
            'F2I.FTZ': 'cvt.rni.ftz.s32.f32',
            'F2I.FTZ.TRUNC': 'cvt.rzi.ftz.s32.f32',
            'F2I.FTZ.U32.F32.TRUNC': 'cvt.rzi.ftz.u32.f32',
            'F2I.U32.F32.TRUNC': 'cvt.rzi.u32.f32',
            'F2F.FTZ.FLOOR': 'cvt.rmi.ftz.f32.f32',
            'F2F.FTZ.CEIL': 'cvt.rpi.ftz.f32.f32',
            'MUFU.RSQ': 'rsqrt.approx.ftz.f32',
            'I2F.F32.S32': 'cvt.rn.f32.s32',
            'I2F.F32.U32': 'cvt.rn.f32.u32',
            'I2F.F32.U32.RZ': 'cvt.rz.f32.u32',
        }
        if op in conversions:
            out, value = args
            src = self.read(value, floating=not op.startswith('I2F'))
            self.emit(f'{conversions[op]} {register(out)}, {src}')
            return
        if op in ('FMUL32I.FTZ', 'FADD32I.FTZ', 'FMUL.RZ'):
            out, first, second = args
            if op == 'FMUL.RZ':
                lhs, rhs = self.read(first, True), self.read(second, True)
                operation = 'mul.rz.f32'
            else:
                lhs, rhs = self.read(first, True), self.read(second, True, True)
                operation = 'add.ftz.f32' if op.startswith('FADD') else 'mul.ftz.f32'
            self.emit(f'{operation} {register(out)}, {lhs}, {rhs}')
            return
        mul_ops = {
            'IMUL': 'mul.lo.u32', 'IMUL32I.U32.U32': 'mul.lo.u32',
            'IMUL.U32.U32.HI': 'mul.hi.u32', 'IMAD.U32.U32.HI': 'mad.hi.u32',
        }
        if op in mul_ops:
            out, *values = args
            inputs = self.operands(values, wide='32I' in op)
            self.emit(f'{mul_ops[op]} {register(out)}, {inputs}')
            return
        if op in ('ATOM.ADD', 'ATOM.OR', 'RED.ADD', 'RED.AND'):
            atom = op.startswith('ATOM')
            out, addr, data = args if atom else ('RZ', *args)
            loc = self.address(addr, 'global')
            action = op.partition('.')[2].lower()
            suffix = 'u32' if action == 'add' else 'b32'
            address = self.read(data)
            if atom:
                self.emit(f'atom.global.{action}.{suffix} {register(out)}, {loc}, {address}')
            else:
                self.emit(f'atom.global.{action}.{suffix} {self.temporary()}, {loc}, {address}')
            return
        if op == 'BFI':
            # Fermi encodes the field descriptor before the base register.
            out, source, descriptor, base = args
            field = self.read(descriptor)
            lo, hi = self.temporary(), self.temporary()
            self.emit(f'and.b32 {lo}, {field}, 255')
            self.emit(f'shr.u32 {hi}, {field}, 8')
            self.emit(f'and.b32 {hi}, {hi}, 255')
            self.emit(f'bfi.b32 {register(out)}, {self.read(source)}, {self.read(base)}, {lo}, {hi}')
            return
        super().translate(op, args)

    def texture_load(self, args):
        out, index, binding, dimension, count = args
        if dimension != '1D' or count not in ('0x1', '0x3', '0x7', '0xf'):
            raise ValueError(f'Unknown texture arguments {args}')
        name = self.abi['textures'][int(binding, 16)]
        unsigned = any(key in name.lower() for key in ('indices', 'starts', 'ends', 'triangles', 'mask', 'begintriangle', 'endtriangle', 'celldata', 'cellcoords', 'nodedata', 'convexities', 'index', 'numtriangles'))
        kind = 'u32' if unsigned else 'f32'
        array = '%tex_unsigned' if unsigned else '%tex'
        temps = ', '.join(f'{array}{i}' for i in range(4))
        coord = register(index)
        self.emit(f'tex.1d.v4.{kind}.s32 {{{temps}}}, [{name},{{{coord}}}]')
        target = int(out[1:])
        for i in range(int(count, 16).bit_count()):
            self.emit(f'mov.b32 %r{target+i}, {array}{i}')


    def texture_rect(self, args):
        out, index, texture, sampler, dimension, mask = args
        if texture != sampler or dimension != 'RECT' or mask != '0x1':
            raise ValueError(f'Unsupported rectangle texture operands {args}')
        name = self.abi['textures'][int(texture, 16)]
        coord = int(REG.fullmatch(index)[1])
        kind = 's32' if name == 'heightFieldHeightsTex' else 'u32'
        scratch = ', '.join(f'%tex_unsigned{i}' for i in range(4))
        self.emit(f'tex.2d.v4.{kind}.f32 {{{scratch}}}, [{name},{{%r{coord},%r{coord+1}}}]')
        self.emit(f'mov.b32 {register(out)}, %tex_unsigned0')


def branch_cases(address, operands, const16, addresses):
    if len(operands) != 1:
        raise ValueError('Unexpected branch table operands')
    constant = CONSTANT.fullmatch(operands[0])
    if not constant or constant[1] != '0x10':
        raise ValueError('Branch table outside the Fermi constant bank')
    address_expr = ADDRESS.fullmatch('[' + constant[2] + ']')
    name, offset = address_expr.groups()
    cases = tuple(address + 8 + distance
                  for distance in struct.unpack_from('<8i', const16, int(offset, 16)))
    if not set(cases).issubset(addresses):
        raise ValueError('Invalid Fermi branch table destinations')
    return register(name), cases


def lower_shared_atomics(abi, instructions):
    """Recognize Fermi's shared-address tests and one-word locked updates."""

    verified_global_at = {
        '_Z22decideConstraintOrder': {0x13d0, 0x1490, 0x1550, 0x1638, 0x16a0},
        '_Z22countTrianglesPerCell': {0xaa8, 0x1c58},
        '_Z25insertTrianglesIntoCells': {0xaa8, 0x1c90},
    }
    global_sites = next((sites for name, sites in verified_global_at.items()
                         if abi['kernel'].startswith(name)), set())
    rewritten = {}
    for i, row in enumerate(instructions):
        pc, pred, op, args = row
        if op == 'S2R' and args[1] == 'SR_SWinLo':
            window = args[0]
            uses = 0
            # Identify an explicit high-byte mask and its equality test.
            # The incoming pointer is preserved in the preceding slice.
            high_pointers = {}
            for candidate in instructions[i+1:]:
                offset, guard, instruction, operands = candidate
                if instruction in ('LD', 'LD.64', 'LD.128'):
                    address = ADDRESS.fullmatch(operands[1])
                    if address and address[1] == window:
                        rewritten[offset] = ('LDS' + instruction[2:],
                                             (operands[0], '[' + (address[2] or '0x0') + ']'))
                        uses += 1
                if operands and operands[0] == window and not guard:
                    break
                if instruction == 'LOP32I.AND' and operands[2] == '-0x1000000':
                    if operands[0] == operands[1]:
                        raise ValueError('Lost unmasked shared-window operand')
                    high_pointers[operands[0]] = operands[1]
                if (instruction.startswith(('ISETP.EQ.U32.AND', 'ISETP.NE.U32.AND'))
                        and window in operands[2:4]):
                    masked = operands[2] if operands[3] == window else operands[3]
                    if masked not in high_pointers:
                        continue
                    preserve_join = '.S' if instruction.endswith('.S') else ''
                    compare = 'SHARED.EQ' if instruction.startswith('ISETP.EQ') else 'SHARED.NE'
                    if offset in global_sites:
                        compare += '.GLOBAL'
                    rewritten[offset] = (compare+preserve_join, (*operands[:2], high_pointers[masked], operands[4]))
                    uses += 1
                    break
            if not uses:
                raise ValueError(f'Unrecognized shared window compare at {pc:#x}')
            rewritten[pc] = ('NOP', [])
        if op != 'LDLK':
            continue
        result_flag, old_value, load_addr = args
        if pred:
            raise ValueError('Predicated load-lock preamble')
        after = instructions[i+1:i+5]
        pos = next(j for j, candidate in enumerate(after) if candidate[2] == 'STUL')
        update = after[pos-1]
        store = after[pos]
        retry = after[pos+1]
        if (update[1] != store[1] or retry[1] != '!'+store[1] or retry[2] != 'BRA'
                or int(retry[3][0], 16) != pc or update[3][1] != old_value
                or store[3][1] != update[3][0]):
            raise ValueError(f'Unknown locked-update structure at {pc:#x}')
        first_base = ADDRESS.fullmatch(load_addr)[1]
        store_base = ADDRESS.fullmatch(store[3][0])[1]
        if first_base != store_base:
            raise ValueError('Different addresses for load-lock and store-unlock')
        action = {'IADD': 'ADD', 'LOP.OR': 'OR', 'LOP.AND': 'AND'}[update[2]]
        # Move the atomic after setup of its operand. Recompute the Fermi
        # arithmetic result if the original later uses that data register.
        rewritten[pc] = ('NOP', [])
        if global_sites:
            # All lock operands for this entry point derive from global arguments.
            # Retain a diagnostic for an unexpected control-flow edge into this block.
            rewritten[update[0]] = ('UNEXPECTED.SHARED', [])
        else:
            rewritten[update[0]] = (f'SHARED.ATOMIC.{action}',
                                    (old_value, store[3][0], update[3][2],
                                     update[3][0], result_flag))
        rewritten[store[0]] = ('NOP', [])
        rewritten[retry[0]] = ('NOP', [])
    return [(pc, ('' if pc in rewritten and (op in ('LDLK','STUL','BRA') or
                                             rewritten[pc][0].startswith(('SHARED.ATOMIC','UNEXPECTED.SHARED'))) else pred),
             *rewritten.get(pc, (op, args)))
            for pc, pred, op, args in instructions]


def resolve_local_memory(instructions):
    """Resolve the Fermi generic local window to PTX thread-local addressing."""
    instructions = list(instructions)
    info = {pc: (predicate, op, args) for pc, predicate, op, args in instructions}
    successors = {}
    reconverge = []
    for pc, predicate, op, args in instructions:
        while reconverge and reconverge[-1] == pc:
            reconverge.pop()
        if op == 'SSY':
            reconverge.append(int(args[0], 16))
        if op in ('CAL', 'RET', 'BRX', 'BRK', 'CONT'):
            raise ValueError('Unverified control flow in the local-window analysis')
        if op in ('BRA', 'BRA.U') and len(args) == 1:
            executed = int(args[0], 16)
        elif op == 'EXIT':
            executed = None
        elif op.endswith('.S'):
            executed = reconverge[-1]
        else:
            executed = pc + 8
        successors[pc] = (executed, pc + 8 if predicate else None)

    # Two bits per register. At a join a register can be proved local, proved
    # ordinary, or ambiguous. Reaching definitions distinguish reused registers.
    local, ordinary = 1, 2
    pointer_ops = ('MOV', 'IADD', 'ISCADD')
    vector_count = {'64': 2, '128': 4}

    def tag(argument, state):
        if argument == 'c [0x0] [0x4]':
            return local
        match = REG.fullmatch(argument)
        return state[int(match[1])] if match else ordinary

    def update(state, op, args):
        if not args or not REG.fullmatch(args[0]):
            return state
        # Store and control instructions cannot define a general register.
        if op.startswith(('ST', 'RED.', 'BRA')) or op == 'NOP':
            return state
        start = int(args[0][1:])
        result = ordinary
        if op in pointer_ops:
            sources = args[1:] if op != 'ISCADD' else args[1:3]
            tags = [tag(value, state) for value in sources]
            if any(t & local for t in tags):
                result = local if any(t == local for t in tags) else local | ordinary
        n = 1
        if op.startswith('LD'):
            n = vector_count.get(op.partition('.')[2], 1)
        if op == 'TLD.LZ.T':
            n = int(args[-1], 16).bit_count()
        return state[:start] + (result,)*n + state[start+n:]

    start = instructions[0][0]
    states = {start: (ordinary,)*64}
    pending = deque((start,))
    while pending:
        pc = pending.popleft()
        pred, op, args = info[pc]
        state = states[pc]
        paths = zip(successors[pc], (update(state, op.removesuffix('.S'), args), state))
        for target, incoming in paths:
            if target is None or target not in info:
                continue
            previous = states.get(target)
            merged = incoming if previous is None else tuple(a | b for a,b in zip(previous,incoming))
            if previous != merged:
                states[target] = merged
                pending.append(target)

    resolved = []
    local_sites = []
    for pc, pred, op, args in instructions:
        if pc in states and op.split('.')[0] in ('LD','ST'):
            expression = args[1 if op.startswith('LD') else 0]
            base = ADDRESS.fullmatch(expression)[1]
            kind = tag(base, states[pc])
            if kind == local | ordinary:
                raise ValueError(f'Ambiguous Fermi local address {expression} at {pc:#x}')
            if kind == local:
                op = op[:2] + 'L' + op[2:]
                local_sites.append(pc)
        resolved.append((pc, pred, op, args))
    if not local_sites:
        raise ValueError('Fermi local-window base has no resolved memory accesses')
    return resolved, local_sites


def emit_function(abi, instructions):
    instructions = lower_shared_atomics(abi, instructions)
    if abi['generic_local']:
        instructions, abi['local_window_accesses'] = resolve_local_memory(instructions)
    ends = (*abi['args'][1:], abi['span'])
    args = ',\n    '.join(f'.param .align 4 .b8 arg{start:x}[{end-start}]'
                          for start, end in zip(abi['args'], ends))
    labels = {int(parts[-1], 16) for _, _, op, parts in instructions
              if op in ('SSY', 'BRA', 'BRA.U', 'PBK', 'PCNT', 'CAL')}
    addresses = {pc for pc, _, _, _ in instructions}
    tables = {pc: branch_cases(pc, args, abi['const16'], addresses)
              for pc, _, op, args in instructions if op == 'BRX'}
    for _, cases in tables.values():
        labels.update(cases)
    returns = {}
    if any(op == 'CAL' for _, _, op, _ in instructions):
        for address, pred, op, parts in instructions:
            if op == 'CAL':
                target = int(parts[0], 16)
                returns.setdefault(target, []).append(address+8)
                labels.add(address+8)
        if len(returns) != 2 and len(returns) != 1:
            raise ValueError('Unverified nested device calls')
    stack, loops = [], {'PBK': [], 'PCNT': []}
    lines = [f'.visible .entry {abi["kernel"]}(\n    {args}\n) {{',
             '    .reg .b32 %r<64>;', '    .reg .b32 %t<8>;',
             '    .reg .f32 %tex<4>;', '    .reg .u32 %tex_unsigned<4>;',
             '    .reg .pred %p<7>;',
             '    .reg .pred %always, %never, %pred_tmp, %numeric_pred, %comparison, %negate_pred;']
    setup = []
    if abi['dynamic_shared']:
        lines.append('    .reg .u32 %shared_base;')
        setup.append('    mov.u32 %shared_base, rrb_dynamic_shared;')
    for field, segment in (('local', 'local'), ('shared', 'shared')):
        span = abi[field+'_bytes']
        if span:
            lines.extend((f'    .{segment} .align 16 .b8 {field}_storage[{span}];',
                          f'    .reg .u32 %{field}_base;'))
            setup.append(f'    mov.u32 %{field}_base, {field}_storage;')
    if abi['const2']:
        lines.append('    .reg .u32 %const_base;')
        setup.append('    mov.u32 %const_base, constant_bank_2;')
    if returns:
        lines.append('    .reg .u32 %return_pc;')
    lines.extend(setup + ['    setp.eq.u32 %always, 0, 0;', '    not.pred %never, %always;'])
    cal_fn = None
    for addr, pred, op, params in instructions:
        while stack and stack[-1] == addr:
            stack.pop()
        while loops['PBK'] and loops['PBK'][-1] == addr:
            loops['PBK'].pop()
        if addr in labels:
            lines.append(f'L{addr:04x}:')
        if addr in returns:
            cal_fn = addr
        if op in ('SSY', 'PBK', 'PCNT'):
            if pred:
                raise ValueError(f'Predicated control setup at {addr:x}')
            destination = int(params[-1], 16)
            if op == 'SSY':
                stack.append(destination)
            else:
                loops[op].append(destination)
            continue
        if pred:
            condition = OLD['as_pred'](pred.lstrip('!'))
            skip = '@' if pred.startswith('!') else '@!'
            lines.append(f'    {skip}{condition} bra S{addr:04x};')
        try:
            if op in ('BRA', 'BRA.U', 'BRK', 'CONT'):
                if op == 'BRK':
                    target = loops['PBK'][-1]
                elif op == 'CONT':
                    target = loops['PCNT'][-1]
                else:
                    target = int(params[-1], 16)
                    if len(params) != 1 and params[0] != 'CC.F':
                        raise ValueError(f'Unsupported branch flags {params}')
                if len(params) == 1 or op in ('BRK', 'CONT'):
                    lines.append(f'    bra L{target:04x};')
            elif op == 'BRX':
                value, cases = tables[addr]
                for i, target in enumerate(cases[:-1]):
                    lines.extend((f'    setp.eq.u32 %numeric_pred, {value}, {4*i};',
                                  f'    @%numeric_pred bra L{target:04x};'))
                lines.append(f'    bra L{cases[-1]:04x};')
            elif op == 'CAL':
                target = int(params[0], 16)
                lines.extend((f'    mov.u32 %return_pc, {addr+8};', f'    bra L{target:04x};'))
            elif op == 'RET':
                if cal_fn is None:
                    raise ValueError('Return outside designated device call')
                for target in returns[cal_fn][:-1]:
                    lines.extend((f'    setp.eq.u32 %numeric_pred, %return_pc, {target};',
                                  f'    @%numeric_pred bra L{target:04x};'))
                lines.append(f'    bra L{returns[cal_fn][-1]:04x};')
            else:
                body = FermiInstruction(abi)
                body.translate(op.removesuffix('.S'), params)
                lines.extend(body.lines)
                if op.endswith('.S'):
                    lines.append(f'    bra L{stack[-1]:04x};')
        except (ValueError, IndexError, KeyError, TypeError, AttributeError) as problem:
            raise ValueError(f'{abi["kernel"]}+0x{addr:x}: {op} {", ".join(params)}: {problem}') from problem
        if pred:
            lines.append(f'S{addr:04x}:')
    if stack:
        raise ValueError(f'Unbalanced Fermi reconvergence {stack}')
    lines.extend(('    ret;', '}'))
    return '\n'.join(lines)


def translate(cubin, sass, entry_filter=None):
    sections = read_elf(cubin)
    symbols = [name[6:] for name in sections if name.startswith('.text.')]
    names = [name for name in symbols if not entry_filter or entry_filter.search(name)]
    if not names:
        raise ValueError('No matching Fermi entries')
    chunks = SOURCE_FN.split(sass.read_text())
    asm = dict(zip(chunks[1::2], chunks[2::2]))
    header = ['.version 6.4', '.target sm_50', '.address_size 32', '']
    if constant := sections.get('.nv.constant2', b''):
        image = ', '.join(str(value) for value in constant)
        header.append(f'.const .align 16 .b8 constant_bank_2[{len(constant)}] = {{{image}}};')
        for start, (name, span) in named_constants(sections).items():
            value = ', '.join(str(byte) for byte in constant[start:start+span])
            header.append(f'.visible .const .align 4 .b8 {name}[{span}] = {{{value}}};')
    suffix = []
    used_textures = {
        OLD['string_at'](sections['.strtab'], offset)
        for offset, _, _, info, _, index in struct.iter_unpack('<IIIBBH', sections['.symtab'])
        if info == 0x1a and index == 0
    }
    stats = []
    for name in names:
        abi, instructions = load_function(name, sections, f'Function : {name}\n' + asm[name])
        suffix.append(emit_function(abi, instructions))
        used_textures.update(abi['textures'].values())
        stats.append({key: abi[key] for key in
                      ('kernel', 'args', 'span', 'count', 'local_bytes', 'shared_bytes', 'textures')})
        if access := abi.get('local_window_accesses'):
            stats[-1]['local_window_accesses'] = access
    header.append('.extern .shared .align 16 .b8 rrb_dynamic_shared[];')
    header.extend(f'.global .texref {name};' for name in sorted(used_textures))
    return '\n'.join(header + [''] + suffix) + '\n', stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('cubin', type=Path)
    parser.add_argument('sass', type=Path)
    parser.add_argument('ptx', type=Path)
    parser.add_argument('--entry', type=re.compile)
    args = parser.parse_args()
    text, stats = translate(args.cubin, args.sass, args.entry)
    args.ptx.write_text(text)
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()

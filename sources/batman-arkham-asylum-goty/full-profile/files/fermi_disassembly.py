"""Adapt envydis GF100 output to the syntax accepted by the RRB translators."""

import json
import re
import struct
import subprocess


LINE = re.compile(r'^([0-9a-f]{8}): ([0-9a-f]{8}) ([0-9a-f]{8})\s+(.+)$')
NUMBER = re.compile(r'(\$(?:r|p))([0-9]+)\b|(0x)([0-9a-f]+)\b|\b([0-9]+)\b')
OPERAND = re.compile(r'\{(R|P|hex)\}')


def decode_operand(field, word, values):
    kind, index, *width = field
    if kind == 'literal':
        return index
    if kind == 'env':
        return values[index]
    if kind == 'negative_env':
        return -values[index] & 0xFFFFFFFF
    if kind == 'bits':
        return (word >> index) & ((1 << width[0]) - 1)
    raise ValueError(f'Unsupported GF100 operand rule: {kind}')


def normalized_instruction(statement, word, rules):
    values = []

    def replace_number(match):
        register, decimal, hexadecimal, digits, other = match.groups()
        values.append(int(decimal or digits or other, 16 if hexadecimal else 10))
        return (register or hexadecimal or '') + '{}'

    shape = NUMBER.sub(replace_number, ' '.join(statement.split()))
    for mask, value, template, fields in rules.get(shape, ()):
        if word & mask == value:
            operands = iter(decode_operand(field, word, values) for field in fields)

            def format_operand(match):
                number = next(operands)
                if match[1] == 'R':
                    return 'RZ' if number == 63 else f'R{number}'
                if match[1] == 'P':
                    return 'pt' if number == 7 else f'P{number}'
                return hex(number)

            return OPERAND.sub(format_operand, template)
    raise ValueError(f'Unsupported GF100 instruction in the verified RRB image: {statement}')


def disassemble_section(envydis, section, rules):
    listing = subprocess.check_output(
        [envydis, '-m', 'gf100', '-V', 'gf100', '-i', '-n'], input=section, timeout=20,
    )
    instructions = (match for line in listing.decode('ascii').splitlines() if (match := LINE.fullmatch(line)))
    for index, (match, (word,)) in enumerate(zip(instructions, struct.iter_unpack('<Q', section), strict=True)):
        address, first, second, statement = match.groups()
        offset = index * 8
        if int(address, 16) != offset or int(second + first, 16) != word or '[unknown' in statement:
            raise ValueError(f'envydis did not decode the original RRB instruction at {offset:#x}.')
        normalized = normalized_instruction(statement, word, rules)
        yield f'/*{offset:04x}*/ /*0x{first}{second}*/ {normalized};\n'


def load_rules(path):
    return json.loads(path.read_text(encoding='ascii'))


def disassemble(envydis, sections, rules, destination):
    with destination.open('w', encoding='ascii') as output:
        for name, data in sections.items():
            if name.startswith('.text.'):
                output.write(f'Function : {name[6:]}\n')
                output.writelines(disassemble_section(envydis, data, rules))

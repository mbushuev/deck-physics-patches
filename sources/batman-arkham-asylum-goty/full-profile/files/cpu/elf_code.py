"""Link the small preassembled x86 patches without requiring binutils on game launch."""
from pathlib import Path
from struct import pack_into, unpack_from, iter_unpack


class CodeObject:
    def __init__(self, path: Path):
        image = path.read_bytes()
        if image[:7] != b'\x7fELF\x01\x01\x01' or unpack_from('<HH', image, 16) != (1, 3):
            raise ValueError(f'Expected a relocatable i386 object: {path.name}')
        header_offset, = unpack_from('<I', image, 32)
        size, count, name_index = unpack_from('<HHH', image, 46)
        if size != 40 or header_offset + count * size > len(image):
            raise ValueError('Invalid object section table.')
        headers = [unpack_from('<10I', image, header_offset + i * size) for i in range(count)]

        def content(section):
            offset, length = section[4:6]
            if offset + length > len(image):
                raise ValueError('Invalid object section bounds.')
            return image[offset:offset + length]

        def name(strings, offset):
            end = strings.index(0, offset)
            return strings[offset:end].decode('ascii')

        section_names = content(headers[name_index])
        self.sections = {name(section_names, section[0]): (index, content(section), section[8])
                         for index, section in enumerate(headers) if section[1] == 1 and section[2] & 2}
        symtab, = [section for section in headers if section[1] == 2]
        names = content(headers[symtab[6]])
        self.symbols = [(name(names, ident), value, info >> 4, index)
                        for ident, value, _, info, _, index in iter_unpack('<IIIBBH', content(symtab))]
        self.relocations = {section[7]: list(iter_unpack('<II', content(section)))
                            for section in headers if section[1] == 9}

    def place(self, locations, symbols):
        by_index = {self.sections[section][0]: addr for section, addr in locations.items()}
        public = {name: by_index[index] + value for name, value, bind, index in self.symbols
                  if name and bind in (1, 2) and index in by_index}
        external = dict(symbols, **public)
        output = {}
        for section, address in locations.items():
            index, original, alignment = self.sections[section]
            if alignment and address % alignment:
                raise ValueError(f'Invalid alignment for {section}.')
            code = bytearray(original)
            for offset, info in self.relocations.get(index, ()):
                name, value, _, target = self.symbols[info >> 8]
                if target == 0:
                    target_address = external[name]
                elif target == 0xfff1:
                    target_address = value
                else:
                    target_address = by_index[target] + value
                addend, = unpack_from('<I', code, offset)
                kind = info & 0xff
                if kind not in (1, 2):
                    raise ValueError(f'Unsupported x86 relocation type: {kind}.')
                relocated = target_address + addend - (address + offset if kind == 2 else 0)
                pack_into('<I', code, offset, relocated & 0xffffffff)
            output[section] = bytes(code)
        return output, public

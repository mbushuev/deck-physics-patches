"""Validate the public x86 D3D9 entry points and the exact Proton DXVK forwarding names."""
from pathlib import Path
from struct import unpack_from
import sys


def verify_exports(image, specification):
    def u32(offset):
        return unpack_from('<I', image, offset)[0]

    pe = u32(60)
    if image[pe:pe+4] != b'PE\0\0' or unpack_from('<H', image, pe+4)[0] != 0x14c:
        raise ValueError('Expected a 32-bit Windows DLL')
    count = unpack_from('<H', image, pe+6)[0]
    optional = pe+24
    if unpack_from('<H', image, optional)[0] != 0x10b:
        raise ValueError('Expected a PE32 optional header')
    sections = optional+unpack_from('<H', image, pe+20)[0]
    def offset(rva):
        for i in range(count):
            size, start, raw_size, file_offset = unpack_from('<4I', image, sections+40*i+8)
            if start <= rva < start+min(size,raw_size):
                return file_offset+rva-start
        raise ValueError(f'Unmapped data at RVA {rva:x}')
    def string(rva):
        start = offset(rva)
        return image[start:image.index(0,start)].decode('ascii')
    directory, size = unpack_from('<2I', image, optional+96)
    base, functions, names, targets, strings, indexes = unpack_from('<6I', image, offset(directory)+16)
    exported_names = {unpack_from('<H',image,offset(indexes)+2*i)[0]+base:
                      string(u32(offset(strings)+4*i)) for i in range(names)}
    for entry in specification.splitlines():
        alias, *flags = entry.removeprefix('/export:').split(',')
        name, destination = alias.split('=')
        ordinal = int(flags[0].removeprefix('@'))
        if not base <= ordinal < base+functions or exported_names.get(ordinal) != (None if 'NONAME' in flags else name):
            raise ValueError(f'Invalid exported name or ordinal for {name}')
        target = u32(offset(targets)+4*(ordinal-base))
        forwarded = directory <= target < directory+size
        if name == 'Direct3DCreate9':
            if not target or forwarded:
                raise ValueError('Direct3DCreate9 must be implemented locally')
        elif not forwarded or string(target) != destination:
            raise ValueError(f'Invalid DXVK forwarder for {name}: {string(target) if forwarded else target}')


if __name__ == '__main__':
    verify_exports(Path(sys.argv[1]).read_bytes(), Path(__file__).with_name('exports.rsp').read_text())

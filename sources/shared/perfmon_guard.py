"""Build guarded PE32 event handlers for verified PhysX and APEX modules."""

from dataclasses import dataclass
from hashlib import sha256
import struct


@dataclass(frozen=True)
class ModuleProfile:
    input_hashes: tuple[str, ...]
    sink_rva: int
    entries: tuple[int, ...]
    prologue: bytes
    section_name: bytes


def aligned(value, boundary):
    if boundary <= 0 or boundary & (boundary - 1):
        raise ValueError('Invalid PE section or file alignment.')
    return (value + boundary - 1) & -boundary


def jump(source, target):
    return b'\xe9' + struct.pack('<i', target - source - 5)


def build_guarded_image(source, profile):
    original = source.read_bytes()
    if sha256(original).hexdigest() not in profile.input_hashes:
        raise ValueError(f'Unsupported {source.name} build for the profiling guard.')
    image = bytearray(original)
    pe, = struct.unpack_from('<I', image, 0x3c)
    opt = pe + 24
    machine, count = struct.unpack_from('<HH', image, pe + 4)
    opt_size, = struct.unpack_from('<H', image, pe + 20)
    magic, = struct.unpack_from('<H', image, opt)
    if image[pe:pe + 4] != b'PE\0\0' or machine != 0x14c or magic != 0x10b:
        raise ValueError(f'Expected a PE32 x86 module for {source.name}.')
    base, image_alignment, file_alignment = struct.unpack_from('<III', image, opt + 28)
    image_size, header_size = struct.unpack_from('<II', image, opt + 56)
    table = opt + opt_size
    next_header = table + count * 40
    if next_header + 40 > header_size or any(image[next_header:next_header + 40]):
        raise ValueError(f'No room for the profiling section in {source.name}.')
    sections = [struct.unpack_from('<IIII', image, table + i * 40 + 8)
                for i in range(count)]
    if any(aligned(rva + max(vsize, size), image_alignment) > image_size
           for vsize, rva, size, _ in sections):
        raise ValueError(f'Inconsistent image size for {source.name}.')

    payload = bytearray()
    for entry in profile.entries:
        start = next(raw + entry - rva for vsize, rva, size, raw in sections
                     if rva <= entry and entry + len(profile.prologue) <= rva + min(vsize, size))
        original_check = b'\x83\x3d' + struct.pack('<I', base + profile.sink_rva) + b'\0'
        if (image[start:start + len(profile.prologue)] != profile.prologue or
                original_check not in image[start:start + 150]):
            raise ValueError(f'Unexpected performance event handler in {source.name}.')

        address = image_size + len(payload)
        # Recover the relocated instruction address without changing the caller's EAX.
        displacement = profile.sink_rva - (address + 6)
        stub = (b'\x50\xe8\0\0\0\0\x58\x83\xb8' + struct.pack('<i', displacement)
                + b'\0\x58\x75\x03\xc2\x08\x00' + profile.prologue)
        stub += jump(address + len(stub), entry + len(profile.prologue))
        payload.extend(stub)
        image[start:start + len(profile.prologue)] = jump(entry, address).ljust(
            len(profile.prologue), b'\x90')

    directory = opt + 96 + 4 * 8
    cert, certificate_size = struct.unpack_from('<II', image, directory)
    if certificate_size:
        end = cert + certificate_size
        if end > len(image) or any(raw < end and cert < raw + size
                                   for _, _, size, raw in sections):
            raise ValueError(f'Unexpected certificate location in {source.name}.')
        if end == len(image):
            del image[cert:]
        struct.pack_into('<II', image, directory, 0, 0)

    raw = aligned(len(image), file_alignment)
    raw_size = aligned(len(payload), file_alignment)
    image.extend(bytes(raw - len(image)) + payload + bytes(raw_size - len(payload)))
    struct.pack_into('<8sIIIIIIHHI', image, next_header, profile.section_name, len(payload),
                     image_size, raw_size, raw, 0, 0, 0, 0, 0x60000020)
    struct.pack_into('<H', image, pe + 6, count + 1)
    code_size, = struct.unpack_from('<I', image, opt + 4)
    struct.pack_into('<I', image, opt + 4, code_size + raw_size)
    struct.pack_into('<I', image, opt + 56, aligned(image_size + len(payload), image_alignment))
    struct.pack_into('<I', image, opt + 64, 0)
    return image

"""Install the verified paper, APEX and texture-cache changes in the matching game process."""
from hashlib import file_digest
import os
from pathlib import Path
import signal
from struct import pack
import time

from cpu_target import cpu_page
from elf_code import CodeObject


IMAGE_HASHES = {
    'ShippingPC-BmGame.exe': '4dac1f5e2ac6710b7378fdce74601f616f4753e3756cb5fda63c7519cc2eb028',
    'PhysXCore.dll': 'df8d6bf07d024b8dce846a4bfcc5fdf4c42afc5e67acd43afb66cf28bfffff88',
    'APEX_release.dll': '9f38bf619ba23deb576339e4dbb1b985c937819772f48192c5b8c5b5a46f539c',
    'libcuda.so.1': '5d775c6c536d58f2500a24f4fb4554825bca10900967b547618703e3754218e7',
}

# The legacy backend uses this bound in the registered-texture cache.
CACHE_COMPARISONS = {
    0x2131f05: '4883ff08', 0x2131f15: '4883ff08', 0x2131fe8: '4983f908',
    0x2132043: '4983f908', 0x21321c5: '4983fc08', 0x21321d5: '4983fc08',
    0x21322a8: '4983fd08', 0x21322fc: '4983fd08', 0x2132645: '4983fd08',
}


def relative(opcode, origin, target, size=5):
    return (bytes((opcode,)) + pack('<I', (target - origin - 5) & 0xffffffff)).ljust(size, b'\x90')


def checked_images(process, maps, shared_digest=None):
    expected = IMAGE_HASHES.copy()
    if shared_digest is not None:
        expected['libcuda.so.1'] = shared_digest
    images = {}
    for row in maps:
        fields = row.split(None, 5)
        if len(fields) != 6 or fields[2] != '00000000':
            continue
        path = Path(fields[5])
        if path.name not in IMAGE_HASHES:
            continue
        base = int(fields[0].split('-')[0], 16)
        with (process / 'root' / str(path).lstrip('/')).open('rb') as image:
            if file_digest(image, 'sha256').hexdigest() != expected[path.name]:
                raise ValueError(f'Unsupported Batman patch input: {path.name}.')
        if path.name in images:
            raise ValueError(f'Ambiguous loaded module: {path.name}.')
        images[path.name] = base
    if images.keys() != IMAGE_HASHES.keys():
        raise ValueError('The combined patch modules are not loaded.')
    return images


def match(memory, address, expected):
    if os.pread(memory, len(expected), address) != expected:
        raise ValueError(f'Unexpected Batman patch bytes at {address:#x}.')


def marker_edits(memory, edits, base, sites, prologue, sink, code_address):
    code = bytearray()
    guard = b'\x83\x3d' + pack('<I', sink) + b'\0'
    for rva in sites:
        site = base + rva
        if guard not in os.pread(memory, 150, site):
            raise ValueError('Unexpected performance marker guard.')
        stub_address = code_address + len(code)
        stub = b'\x9c' + guard + b'\x75\x04\x9d\xc2\x08\x00\x9d' + prologue
        code.extend(stub + relative(0xe9, stub_address + len(stub), site + len(prologue)))
        edits.append((site, prologue, relative(0xe9, site, stub_address, len(prologue))))
    edits.insert(0, (code_address, bytes(len(code)), bytes(code)))


def assemble_field(assets, code_page):
    serial = code_page + 0x800
    arithmetic, adapter = 0x1e285f0, 0x25d30b0
    serial_elf = CodeObject(assets / 'field-batch.o')
    scalar = bytearray((assets / 'field-original.bin').read_bytes())
    scalar_address = serial + len(serial_elf.sections['.text'][1])
    serial_code, symbols = serial_elf.place({'.text': serial}, {
        'cached_batch': scalar_address,
        'stock_batch_continue': 0x9f4235, 'stock_filter': 0x9f4000,
        'stock_point': 0x9f3a30, 'stock_axis_ready': 0x9f3add, 'stock_axis_rejected': 0x9f3be7,
    })
    for offset, target in ((0x86, 0x9f4000), (0xd9, symbols['cached_point'])):
        scalar[offset:offset+5] = relative(0xe8, scalar_address + offset, target)
    serial_payload = serial_code['.text'] + scalar
    if len(serial_payload) > 0x380:
        raise ValueError('The serial evaluator overlaps the marker code.')
    vector = CodeObject(assets / 'vector-field.o')
    axis_address = adapter + len(vector.sections['.text.vector_field'][1])
    axis, _ = CodeObject(assets / 'vector-axis.o').place({'.text': axis_address}, {
        'prepared_axis': symbols['prepare_axis'],
    })
    locations = {'.text.compute_four': arithmetic, '.text.vector_field': adapter}
    current = axis_address + len(axis['.text'])
    for name in ('.rodata.cst4', '.rodata.cst8', '.rodata.cst32'):
        align = vector.sections[name][2]
        current = (current + align - 1) // align * align
        locations[name] = current
        current += len(vector.sections[name][1])
    if current - adapter > 3920:
        raise ValueError('The vector adapter exceeds the verified code interval.')
    vector_code, _ = vector.place(locations, {'serial_field': serial, 'prepare_field_axis': axis_address})
    return [(serial, serial_payload), (axis_address, axis['.text']),
            *((address, vector_code[name]) for name, address in locations.items())]


def paper_edits(memory, images, code_page, assets, use_avx2, *, legacy_cache=True):
    edits = []
    core, apex, cuda = (images[name] for name in ('PhysXCore.dll', 'APEX_release.dll', 'libcuda.so.1'))
    if images['ShippingPC-BmGame.exe'] != 0x400000:
        raise ValueError('Unsupported Batman image base.')
    marker_edits(memory, edits, core, (0x1b0820, 0x1b08b0), bytes.fromhex('558bec83ec24'),
                 core + 0x347148, code_page + 0x500)
    marker_edits(memory, edits, apex, (0x6850, 0x68f0), bytes.fromhex('83ec245356'),
                 apex + 0x775a8, code_page + 0xb80)
    match(memory, core + 0x25f230, bytes.fromhex('32c0c20400'))
    lookup = code_page + 0x600
    lookup_data, _ = CodeObject(assets / 'mirror-skip.o').place({'.text': lookup}, {
        'always_false': core + 0x25f230, 'no_match': core + 0x11e664, 'continue_search': core + 0x11e5f3,
    })
    cap = code_page + 0x680
    if len(lookup_data['.text']) > cap - lookup:
        raise ValueError('The lookup code overlaps the retirement code.')
    match(memory, core + 0x1171b2, bytes.fromhex('8d8b88010000e8239b0000'))
    match(memory, core + 0x1171e5, bytes.fromhex('8b8344010000f7806005000000010000'))
    match(memory, core + 0x2505d0, bytes.fromhex('558bec56578bf98b'))
    trim, _ = CodeObject(assets / 'mirror-trim-scene.o').place({'.text': cap}, {
        'finish_retirement': core + 0x120970, 'retire_caller_return': core + 0x1171bd,
        'scene_vtable': core + 0x3125b4, 'mirror_vtable': core + 0x2fd444,
        'mesh_vtable': core + 0x313428, 'release_mesh': core + 0x2505d0,
        'physx_allocator': core + 0x3470f8,
    })
    if len(trim['.text']) > 0x180:
        raise ValueError('The retirement code overlaps the field evaluator.')
    edits.extend((addr, bytes(len(code)), code) for addr, code in ((lookup, lookup_data['.text']), (cap, trim['.text'])))
    edits.append((core + 0x11e5ed, bytes.fromhex('8b8e94000000'), relative(0xe9, core + 0x11e5ed, lookup, 6)))
    edits.append((core + 0x120e44, bytes.fromhex('e827fbffff'), relative(0xe8, core + 0x120e44, cap)))
    if use_avx2:
        edits.extend((addr, bytes(len(code)), code) for addr, code in assemble_field(assets, code_page))
        edits.append((0x9f4230, bytes.fromhex('83ec3833c0'), relative(0xe9, 0x9f4230, 0x25d30b0)))
    # The shared driver selects its own capacity. Offsets below only belong
    # to the original driver with its exact, pinned image digest.
    if legacy_cache:
        for rva, instruction in CACHE_COMPARISONS.items():
            old = bytes.fromhex(instruction)
            edits.append((cuda + rva, old, old[:-1] + b'\x40'))
    return edits


def install(process, log, shared_digest=None):
    assets = Path(__file__).with_name('objects')
    maps = (process / 'maps').read_text().splitlines()
    images = checked_images(process, maps, shared_digest)
    avx2 = 'avx2' in Path('/proc/cpuinfo').read_text().split()
    with (process / 'mem').open('r+b', buffering=0) as handle:
        memory = handle.fileno()
        edits = paper_edits(memory, images, cpu_page(maps), assets, avx2, legacy_cache=shared_digest is None)
        for address, old, _ in edits:
            match(memory, address, old)
        pid = int(process.name)
        os.kill(pid, signal.SIGSTOP)
        saved = []
        try:
            deadline = time.monotonic() + 0.5
            while True:
                running = False
                for thread in (process / 'task').iterdir():
                    try:
                        running |= thread.joinpath('status').read_text().partition('State:\t')[2][:1] != 'T'
                    except FileNotFoundError:
                        continue
                if not running:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError('Could not pause Batman safely for startup.')
                time.sleep(0.001)
            for address, old, new in edits:
                match(memory, address, old)
                saved.append((address, old))
                if os.pwrite(memory, new, address) != len(new):
                    raise OSError('Incomplete Batman patch write.')
                match(memory, address, new)
        except BaseException:
            for address, old in reversed(saved):
                os.pwrite(memory, old, address)
            raise
        finally:
            os.kill(pid, signal.SIGCONT)
    print('BATMAN_PAPER_READY mirror_cap=4096 physx_markers=1 apex_markers=1'
          f' force_field_avx2={int(avx2)} texture_cache=64 shared_driver={int(shared_digest is not None)}', file=log, flush=True)

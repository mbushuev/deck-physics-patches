"""Translate the verified Batman GOTY rigid-body GPU modules locally."""

from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from fermi_disassembly import disassemble, load_rules


ROOT = Path(__file__).resolve().parent
INPUTS = ROOT / 'translation'
SHARED_DECLARATION = '.extern .shared .align 16 .b8 rrb_dynamic_shared[];\n'
ENTRY = re.compile(r'^\s*\.visible \.entry (\w+)\(', re.MULTILINE)


def extract_modules(image, expected):
    """Read the SM 2.0 ELF behind each hash-qualified PE32 descriptor."""
    pe = struct.unpack_from('<I', image, 0x3c)[0]
    count, = struct.unpack_from('<H', image, pe + 6)
    optional_size, = struct.unpack_from('<H', image, pe + 20)
    optional = pe + 24
    if image[pe:pe + 4] != b'PE\0\0' or image[optional:optional + 2] != b'\x0b\x01':
        raise ValueError('Expected the original Batman PE32 RRB image.')
    base, = struct.unpack_from('<I', image, optional + 28)
    sections = [struct.unpack_from('<4I', image, optional + optional_size + 40*i + 8)
                for i in range(count)]

    def offset(address, size):
        rva = address - base
        for _, start, length, first in sections:
            if start <= rva and rva + size <= start + length:
                return first + rva - start
        raise ValueError(f'Unmapped RRB address {address:#x}.')

    modules = {}
    for name, descriptor in expected.items():
        start = offset(base + descriptor['rva'], 64)
        magic, version = struct.unpack_from('<II', image, start)
        if (magic, version) != (0x1ee55a01, 4):
            raise ValueError(f'Unexpected GPU descriptor for {name}.')
        record, = struct.unpack_from('<I', image, start + 60)
        visited = set()
        while record and record not in visited:
            visited.add(record)
            label, program, record, size = struct.unpack_from('<4I', image, offset(record, 16))
            if not label:
                break
            label_start = offset(label, 1)
            if not image.startswith(b'sm_20@', label_start):
                continue
            first = offset(program, size)
            binary = image[first:first + size]
            if not binary.startswith(b'\x7fELF\x01\x01') or name in modules:
                raise ValueError(f'Unexpected GPU binary for {name}.')
            modules[name] = binary
            break
        if name not in modules:
            raise ValueError(f'Missing SM 2.0 program for {name}.')
    return modules


def scripts(name):
    return run_path(str(INPUTS / name))


def lift_specialized(script, cubin, sass, target, *args):
    subprocess.run([sys.executable, '-B', str(INPUTS / script), str(cubin),
                    str(sass), str(target), *args], check=True, stdout=subprocess.DEVNULL)
    return target.read_text(encoding='utf-8')


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('The translated kernel does not match the expected instruction layout.')
    return text.replace(before, after, 1)


def solver(cubin, sass, work):
    target = work / 'solver.ptx'
    baseline = lift_specialized('lift-fermi-sm10-solver.py', cubin, sass, target, '--ordered-diagnostic')
    if cubin.stem.endswith('_sm10'):
        return baseline
    split = lift_specialized('lift-fermi-sm10-solver.py', cubin, sass, target,
                             '--ordered-diagnostic', '--split-iteration')
    primary, companion = ENTRY.search(baseline), ENTRY.search(split)
    if not primary or not companion or primary[1] != companion[1] or baseline[:primary.start(1)] != split[:companion.start(1)]:
        raise ValueError('Solver dispatches have different module resources.')
    phase = split[companion.start():].lstrip().replace(companion[1], 'deck_rrb_solver_phase', 1)
    for before, after in (
        ('    ld.volatile.global.u32 %r0, [%r0];\n    membar.gl;\n',
         '    ld.acquire.gpu.global.u32 %r0, [%r0];\n'),
        ('    membar.gl;\n    st.volatile.global.u32 [%r1], %r0;\n',
         '    st.release.gpu.global.u32 [%r1], %r0;\n'),
    ):
        if phase.count(before) != 2:
            raise ValueError('Unexpected per-body synchronization sites.')
        phase = phase.replace(before, after)
    return baseline.rstrip().replace('.target sm_50\n', '.target sm_70\n', 1) + '\n\n' + phase


def translate_module(cubin, sass, work, generic):
    name = cubin.stem
    target = work / 'output.ptx'
    if name.startswith('KernelRigidBodySolver_'):
        return solver(cubin, sass, work)
    specialized = {
        'KernelRBcalculateConvexAABBs': 'lift-fermi-rrb-aabb.py',
        'KernelRBSortParticles': 'gen-rrb-sort.py',
        'KernelRBFindSphereSphereContacts': 'lift-fermi-rrb-sphere-sphere.py',
    }
    if name in specialized:
        result = lift_specialized(specialized[name], cubin, sass, target)
        if name == 'KernelRBFindSphereSphereContacts':
            guarded = work / 'sphere-contacts.ptx'
            subprocess.run([sys.executable, '-B', str(INPUTS / 'gen-rrb-sphere-cell-ranges.py'),
                            str(target), str(guarded)], check=True, stdout=subprocess.DEVNULL)
            result = guarded.read_text(encoding='utf-8')
        return result
    if name == 'KernelBroadphase':
        generator = scripts('gen_rrb_broadphase.py')
        projection = (INPUTS / 'broadphase-axis.ptx.in').read_text(encoding='utf-8')
        textures = '\n'.join(f'.global .texref {key};' for key in generator['textures'])
        kernels = ''.join(generator['build'](32, stage) for stage in ('aabb', 'reorder', 'count', 'write'))
        return projection + '\n' + textures + '\n' + kernels
    if name == 'KernelRBFindSpherePlaneContacts':
        counts = (INPUTS / 'sphere-plane-count.ptx.in').read_text(encoding='utf-8')
        return counts + scripts('gen_rrb_sphere_plane.py')['build_make'](32)
    authored = {
        'KernelRBTransformParticles': ('gen_rrb_transform.py', 'generate'),
        'KernelVoxelizeConvex': ('gen_rrb_voxelize.py', 'generate'),
        'KernelVoxelizeConvexBatched': ('gen_rrb_voxelize_batched.py', 'kernel'),
    }
    if name in authored:
        script, function = authored[name]
        return scripts(script)[function](32)

    result, _ = generic['translate'](cubin, sass, None)
    if name in {'KernelRBIntegrate', 'KernelRBFindSphereHeightFieldContacts',
                'KernelRBFindSphereConvexContacts', 'KernelRBCountSphereMeshContacts'}:
        result = replace_once(result, SHARED_DECLARATION, '')
    if name == 'KernelRBFindSphereConvexContacts':
        return scripts('gen-rrb-convex-hierarchy.py')['add_hierarchy'](result, True)
    if name == 'KernelRBCountSphereMeshContacts':
        result = scripts('gen-rrb-mesh-contact-fused.py')['fuse'](result)
        result = scripts('gen-rrb-mesh-skip-full.py')['skip_full_contacts'](result)
        result = scripts('gen-rrb-mesh-axis-mask.py')['optimize'](result)
        # The axis mask already rejects cells outside these same bounds.
        begin = result.index('    @!%p0 bra S0498;\n')
        end = result.index('S0510:\n', begin) + len('S0510:\n')
        result = result[:begin] + result[end:]
        result = scripts('gen-rrb-mesh-triangle-boxes.py')['optimize'](result)
        return replace_once(result, '    .param .align 4 .b8 arga0[4]\n) {',
                            '    .param .align 4 .b8 arga0[4]\n) \n.maxntid 256, 1, 1\n{')
    return result


def generate(image_path, envydis, output):
    expected = json.loads((ROOT / 'rrb-modules.json').read_text(encoding='utf-8'))
    image = image_path.read_bytes()
    if sha256(image).hexdigest() != expected['image_sha256']:
        raise ValueError('Batman RRB.dll differs from the supported Steam build.')
    programs = extract_modules(image, expected['modules'])
    generic = scripts('lift-fermi-rrb-module.py')
    rules = load_rules(INPUTS / 'rules.json')
    output.mkdir()
    index = []
    with TemporaryDirectory(dir=output.parent) as directory:
        work = Path(directory)
        for name, binary in programs.items():
            cubin = work / Path(name).with_suffix('.cubin')
            cubin.write_bytes(binary)
            sass = cubin.with_suffix('.sass')
            disassemble(envydis, generic['read_elf'](cubin), rules, sass)
            source = translate_module(cubin, sass, work, generic)
            original = {match[1] for match in generic['SOURCE_FN'].finditer(sass.read_text())}
            translated = set(ENTRY.findall(source))
            if original - translated or translated - original - {'deck_rrb_solver_phase'}:
                raise ValueError(f'GPU entry names differ for {name}.')
            module = expected['modules'][name]
            filename = f"2e00b786-{module['module_key']}.ptx"
            data = source.encode('utf-8')
            if sha256(data).hexdigest() != module['ptx_sha256']:
                raise ValueError(f'Generated GPU module differs from the tested build: {name}.')
            (output / filename).write_bytes(data)
            index.append(filename)
    (output / 'index.txt').write_text('\n'.join(sorted(index)) + '\n', encoding='utf-8')

"""Prepare the local Batman GPU modules and legacy CUDA dependency."""

from hashlib import file_digest
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from BatmanBridge import prepare_runtime
from generate_rrb_modules import generate
from NvidiaPackages import cache_directory, download_archive, import_archive, progress_dialog, verified
from prepare_field import prepare as prepare_field


ROOT = Path(__file__).resolve().parent
ENVYDIS_DIGEST = '94f3e666e4acf897d616153032122adba85b0ecf26cdab77a970d8523607bd47'
CUDA_RUNTIME = 'cudart32_30_9.dll'
LEGACY_CUDA_DIGEST = '08c137f66758b6c342c0dd32fa45e8fc8c9f0c287997e46e515610c2aa84d0ed'
CUDA_DIGESTS = {
    'b35f4df507041d38984c796627a93ed378bd7be5631ac9a7046fdeb84ab689d6',
    LEGACY_CUDA_DIGEST,
}
LEGACY_NAME = 'PhysX_9.10.0513_SystemSoftware.exe'
LEGACY_URL = f'https://us.download.nvidia.com/Windows/9.10.0513/{LEGACY_NAME}'
LEGACY_SIZE = 34013024
LEGACY_DIGEST = '449ad1fd72e9ceb6738a921fd803d3da1671048e49b0f4248fa7bb9bde3a4732'
LEGACY_CAB_OFFSET = 6376659
LEGACY_CAB_SIZE = 25170731
LEGACY_CAB_MEMBER = CUDA_RUNTIME + '.3519F62D_1F72_101B_B1DB_834CDCF298A9'
CUDA_SIZE = 290408


def matches(path, expected):
    if not path.is_file():
        return False
    with path.open('rb') as source:
        return file_digest(source, 'sha256').hexdigest() in expected


def fetch_cuda_runtime(destination):
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = destination.with_name(LEGACY_NAME)
    if not verified(archive, LEGACY_SIZE, LEGACY_DIGEST):
        with progress_dialog('NVIDIA legacy CUDA runtime (PhysX 9.10.0513)') as update:
            download_archive(LEGACY_URL, archive, LEGACY_SIZE, LEGACY_DIGEST, update)
    with TemporaryDirectory(dir=destination.parent) as directory:
        work = Path(directory)
        cab = work / 'physx.cab'
        # This cabinet offset belongs to the exact self-extracting archive checked above.
        with archive.open('rb') as source:
            source.seek(LEGACY_CAB_OFFSET)
            cab.write_bytes(source.read(LEGACY_CAB_SIZE))
        extracted = work / CUDA_RUNTIME
        with extracted.open('wb') as output:
            subprocess.run(['7z', 'x', '-so', str(cab), LEGACY_CAB_MEMBER], stdout=output,
                           check=True, timeout=20)
        if not matches(extracted, {LEGACY_CUDA_DIGEST}):
            raise ValueError('The NVIDIA legacy package did not produce the verified CUDA runtime.')
        extracted.replace(destination)
    return destination


def find_cuda(executable, prefix):
    windows = prefix / 'pfx/drive_c'
    cache = cache_directory()
    destination = cache / CUDA_RUNTIME
    candidates = (
        executable.with_name(CUDA_RUNTIME),
        windows / 'windows/syswow64' / CUDA_RUNTIME,
        windows / 'Program Files (x86)/NVIDIA Corporation/PhysX/Common' / CUDA_RUNTIME,
        destination,
    )
    for candidate in candidates:
        if matches(candidate, CUDA_DIGESTS):
            return candidate
    previous = cache.parent / 'batman-rrb' / CUDA_RUNTIME
    if matches(previous, CUDA_DIGESTS):
        with previous.open('rb') as source:
            expected = file_digest(source, 'sha256').hexdigest()
        if expected in CUDA_DIGESTS:
            import_archive(previous, destination, CUDA_SIZE, expected)
            return destination
    return fetch_cuda_runtime(destination)


def prepare(prefix, executable):
    tool = ROOT / 'translation/envydis'
    if not matches(tool, {ENVYDIS_DIGEST}):
        raise ValueError('Missing or unexpected GF100 decoder. Replace the Batman Physics Performance archive.')
    tool.chmod(0o700)
    output = ROOT / 'generated'
    output.mkdir()
    prepare_runtime(output / 'runtime', ROOT / 'bridge.json')
    cuda = find_cuda(executable, prefix)
    prepare_field(executable, ROOT / 'cpu/objects/field-original.bin')
    shutil.copyfile(cuda, output / CUDA_RUNTIME)
    print('Translating Batman’s 19 rigid-body GPU modules with envydis.', flush=True)
    generate(executable.with_name('RRB.dll'), tool, output / 'rrb')


if __name__ == '__main__':
    try:
        prepare(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error

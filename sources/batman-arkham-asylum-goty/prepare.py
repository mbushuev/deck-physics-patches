"""Build the Batman APEX profiling guard from the installed game DLL."""

from hashlib import sha256
from pathlib import Path
import sys

from perfmon_guard import ModuleProfile, build_guarded_image


PROFILE = ModuleProfile(
    ('9f38bf619ba23deb576339e4dbb1b985c937819772f48192c5b8c5b5a46f539c',),
    0x775a8, (0x6850, 0x68f0), bytes.fromhex('83ec245356'), b'.pxpm',
)
EXPECTED = '4e7482a63c7a49eda1cb9a6d7794261461f9de9388e0bc6b8f1b4cd1e361a41c'


def main(executable):
    source = executable.with_name('APEX_release.dll')
    image = build_guarded_image(source, PROFILE)
    if sha256(image).hexdigest() != EXPECTED:
        raise ValueError('Generated APEX_release.dll differs from the validated build.')
    output = Path(__file__).resolve().parent / 'generated'
    output.mkdir()
    (output / source.name).write_bytes(image)


if __name__ == '__main__':
    main(Path(sys.argv[2]))

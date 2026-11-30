"""Validate the compatible game build and reconstruct the scalar fallback locally."""
from hashlib import file_digest
from pathlib import Path
from struct import pack
import sys


EXPECTED = {
    'APEX_Destructible.dll': 'd9abb7d71064418cad44a8ee3988a820ccc1730c5ae7c3b57952a0d7c44a1db2',
    'ShippingPC-BmGame.exe': '4dac1f5e2ac6710b7378fdce74601f616f4753e3756cb5fda63c7519cc2eb028',
    'RRB.dll': '5d3c259d56dd57a7b8a41b8214db6328844dc823ec978d41471d7c3792aef631',
    'APEX_release.dll': '9f38bf619ba23deb576339e4dbb1b985c937819772f48192c5b8c5b5a46f539c',
}


def prepare(executable, target):
    for name, digest in EXPECTED.items():
        path = executable if name == 'ShippingPC-BmGame.exe' else executable.with_name(name)
        with path.open('rb') as source:
            if file_digest(source, 'sha256').hexdigest() != digest:
                raise ValueError(f'Unsupported Batman build: {name}')
    entry, end, image_base = 0x9f4230, 0x9f43e7, 0x400000
    with executable.open('rb') as source:
        source.seek(entry - image_base)
        scalar = source.read(end - entry)
    if len(scalar) != end - entry or scalar[:5] != bytes.fromhex('83ec3833c0'):
        raise ValueError('Invalid field evaluator input.')
    for offset, original in ((0x86, 0x9f4000), (0xd9, 0x9f3a30)):
        if scalar[offset:offset+5] != b'\xe8' + pack('<i', original - entry - offset - 5):
            raise ValueError('Invalid field call position.')
    target.write_bytes(scalar)


if __name__ == '__main__':
    prepare(Path(sys.argv[2]), Path(__file__).parent / 'cpu' / 'objects' / 'field-original.bin')

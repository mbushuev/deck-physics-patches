"""Package the source inputs for the full Batman profile."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


from hashlib import sha256


root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--envydis', required=True, type=Path, help='Pinned Linux x86-64 envydis binary')
parser.add_argument('--output', type=Path, default=root.parents[2] /
                    'patches/batman-arkham-asylum-goty/batman-physics-performance.deckphysx.zip')
args = parser.parse_args()
decoder = args.envydis.read_bytes()
if sha256(decoder).hexdigest() != '94f3e666e4acf897d616153032122adba85b0ecf26cdab77a970d8523607bd47':
    parser.error('envydis did not match the pinned build.')

inputs = [root / 'patch.json', *sorted(p for p in (root / 'files').rglob('*') if p.is_file())]
with ZipFile(args.output, 'w') as package:
    for path in inputs:
        info = ZipInfo(path.relative_to(root).as_posix())
        package.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
    package.writestr(ZipInfo('files/translation/envydis'), decoder, compress_type=ZIP_DEFLATED)

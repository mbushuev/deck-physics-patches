"""Build the Batman APEX profiling guard archive."""

from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SOURCE = Path(__file__).resolve().parent
OUTPUT = (SOURCE.parents[1] / 'patches/batman-arkham-asylum-goty/'
          'apex-profiling-guard.deckphysx.zip')


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'patch.json': SOURCE / 'patch.json',
        'files/prepare.py': SOURCE / 'prepare.py',
        'files/perfmon_guard.py': SOURCE.parent / 'shared/perfmon_guard.py',
    }
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        pending = Path(directory) / output.name
        with ZipFile(pending, 'w') as archive:
            for member, path in sorted(payload.items()):
                archive.writestr(ZipInfo(member), path.read_bytes(), compress_type=ZIP_DEFLATED)
        pending.replace(output)


if __name__ == '__main__':
    build(OUTPUT)
    print(OUTPUT.name)

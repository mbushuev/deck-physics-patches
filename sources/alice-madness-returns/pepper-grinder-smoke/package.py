"""Package the source-built proxy and the local opacity texture recipe."""
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parent
dll, output = map(Path, sys.argv[1:])
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for source, member in ((root/"patch.json", "patch.json"), (root/"prepare.py", "files/prepare.py"),
                           (root/"textures.json", "files/textures.json"), (dll, "files/d3d9.dll")):
        info = zipfile.ZipInfo(member, date_time=(2026,1,1,0,0,0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o100644 << 16
        archive.writestr(info, source.read_bytes())

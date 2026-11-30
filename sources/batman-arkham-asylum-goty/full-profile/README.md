# Batman Physics Performance patch source

Use Python 3.11 or later to package this directory.

```sh
python3 package.py --envydis ./envydis
```

The package uses a pinned Linux x86-64 build of [envytools](https://github.com/envytools/envytools/tree/f102b82381f3f11cee113d16374c87091db039d9).
Setup uses its GF100 decoder to build all 19 GPU modules from the
verified Steam GOTY installation. The decoder and operand rules are
included in the patch archive. Module hashes are verified before setup
activates the profile.

The two `ptx.in` files are kernel source templates. The CPU payload
contains the startup code and compiled patch stubs. The scalar field
fallback and all translated game modules are created on the player's
device. Deck Physics 0.3.1 or later downloads the matching bridge and
native helpers from [ZLUDA Wine](https://github.com/mbushuev/zluda-wine/tree/batman-asylum).
The archive and its SHA-256 are pinned in `files/bridge.json`.

Batman uses PhysX 2.8.1.58 from its Proton prefix. The full patch also
requires the matching `cudart32_30_9.dll` imported by the game's
`RRB.dll`. Setup reuses a verified local copy or extracts it from
NVIDIA PhysX 9.10.0513. The archive and extracted DLL are kept in the
shared NVIDIA cache. Deck Physics resumes interrupted package downloads
and verifies the SHA-256 before extracting the DLL. The PhysX engine in
the Proton prefix continues to use the current package.

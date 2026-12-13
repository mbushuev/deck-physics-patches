# Deck Physics Patches

Optional per-game performance patches for the [Deck Physics installer](https://github.com/mbushuev/deck-physics). Use Deck Physics 0.5.0 or later for both Arkham profiles. Each game has its own settings.

| Game | Patch set and test results |
| --- | --- |
| Batman: Arkham Asylum GOTY | [Performance, patch tests, and battery measurements](docs/batman-benchmarks.md) |
| Batman: Arkham City GOTY | [Installation and debris corridor measurements](docs/arkham-city-benchmarks.md) |
| Alice: Madness Returns | [Pepper Grinder smoke and lava checkpoint measurements](docs/alice-pepper-smoke.md) |
| Mafia II Classic | [GPU clothing and benchmark results](docs/mafia-ii-benchmarks.md) |
| Borderlands 2 | [Physics Performance and benchmark results](docs/borderlands-2-benchmarks.md) |

## Install

In Desktop Mode, open Deck Physics, select a game, and click **Download patches**.
Select the patches and click **Set Up Game**. The installer downloads only the
selected game's patch set.

### Install from an archive

For the full patch bundle, download `DeckPhysics-Patches-*.zip` from the
**Package game patches** workflow in Actions. Extract the bundle next to
`Install.sh` and merge the `patches/` directory.

For a single patch from [Releases](https://github.com/mbushuev/deck-physics-patches/releases),
copy the archive into its game's directory under `patches/`. Keep each
`.deckphysx.zip` zipped. Open `Install.sh` and select the game and patches.

```text
Install.sh
patches/
  batman-arkham-asylum-goty/
    cloth-bounds.deckphysx.zip
    cloth-triangle-groups.deckphysx.zip
    cloth-triangle-reads.deckphysx.zip
    cloth-shape-reads.deckphysx.zip
    apex-profiling-guard.deckphysx.zip
    batman-physics-performance.deckphysx.zip
  batman-arkham-city-goty/
    arkham-city-physics-performance.deckphysx.zip
```

Each patch archive declares its Steam App ID, title, description and dependencies. The installer shows the patches for the selected game's profile.

The bundle version comes from `VERSION`. Run **Package game patches** in
Actions to refresh an expired bundle. Put a separately downloaded
Batman patch archive in the Batman folder shown above.

## Batman: Arkham Asylum GOTY

**Batman Physics Performance** uses the shared bridge with Deck Physics 0.5.0. Versions from 0.3.1 through 0.4.0 retain the original Asylum bridge.
Download it through the patch browser and enable the required cloth patches
and graphics mask. Setup downloads the matching ZLUDA Wine bridge and builds
19 GPU modules from the installed game. See the [full profile source](sources/batman-arkham-asylum-goty/full-profile/)
and [test results](docs/batman-benchmarks.md#batman-physics-performance).

**APEX Profiling Guard** is an optional patch for the tested Steam build.
It skips preparing performance events when their profiling sink is inactive.
In the built-in benchmark on Steam Deck OLED, it raised the two-run mean from 88.05 to 89.23 FPS. See the [test conditions and results](docs/batman-benchmarks.md#optional-apex-profiling-guard).

Build the package with Python 3.11 or later.

    python3 sources/batman-arkham-asylum-goty/package.py

Batman and Mafia II use the same profiling guard generator in
[sources/shared](sources/shared). Each game provides the verified module
versions and event handlers used for its build.

## Mafia II Classic

The optional GPU Clothing patch requires Deck Physics 0.2.0 or later. It uses the Steam Classic executable and its installed PhysX 2.8.3 runtime.
Enable **GPU Clothing**, **Six-CU graphics mask**, and **Blocking GPU waits** in
Deck Physics. Set APEX PhysX to High in the game.

Build the patch on x86-64 Linux with Python 3.11 or later, a C compiler targeting
Steam Linux Runtime 4, and GNU Binutils.

    python3 sources/mafia-ii-classic/package.py

Copy the resulting archive to the installer's `patches/mafia-ii-classic/` folder.
The archive contains the preparation scripts and the patch's own compiled code.
Setup generates the game-specific files from the matching local DLLs. The
launcher mounts them read-only for the game session. The installed game files
stay intact.

## Update the patch catalog

After rebuilding a patch archive, run

    python3 tools/Build-PatchCatalog.py

Commit the updated archive and catalog together. The installer verifies each
download against the catalog. Copy the Borderlands 2 archive from the published installer before regenerating its catalog entry. Both downloads use the same archive fingerprint. Generated game executables and PhysX modules
stay in the user's local installation.

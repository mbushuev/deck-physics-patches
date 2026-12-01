# Pepper Grinder Smoke

This optional Alice: Madness Returns profile prepares one BC4 opacity texture from the installed PC edition. Setup verifies 27 mip levels in four cooked game files and checks the final texture digest before enabling the material.

The 32-bit D3D9 proxy forwards to the DXVK library supplied with the selected Proton. It recognizes the game's shader programs, textures, and blend state before specializing a draw. At 1280 × 800 it can bin the original quads into tiles and skip the scene-depth sample for transparent pixels. The rest of the scene continues through the original renderer.

The Windows workflow builds the proxy with the x86 MSVC toolchain and the LLVM COFF linker included in a Windows MSVC Rust toolchain. It validates every exported name and DXVK forwarding target before packaging. Run `build.cmd output` with an existing output directory, then `python package.py output/d3d9.dll output/pepper-grinder-smoke.deckphysx.zip`. The archive contains the proxy, texture recipe, patch manifest, and preparation script. Installation requires the game files and SteamOS's liblzo2.

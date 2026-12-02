# Borderlands 2 Physics Performance

Requires [Deck Physics 0.4.0 or later](https://github.com/mbushuev/deck-physics/releases/tag/v0.4.0) and the Windows Steam build of Borderlands 2. Open Deck Physics, select **Borderlands 2**, click **Download patches**, and enable **Borderlands 2 Physics Performance**. Click **Set Up Game**. Use **Enable in Steam** once, then launch through **Play** or **Run benchmark**. Choose this patch on its own.

The patch keeps all eight compute units available for rendering and compute. The Deck Physics profile supplies GPU PhysX High using the shared NVIDIA package. The patch archive contains only its settings. The [patch manifest source](https://github.com/mbushuev/deck-physics/blob/v0.4.0/packaging/bundled-patches/borderlands-2/borderlands-2-physics-performance.json) is part of the installer source.

## Steam Deck OLED benchmark

The run after installation used Valve Proton 11.0-3, PhysX High, VSync off, 1280 × 800 and automatic GPU clocks. The measurement covered sixty seconds of the moving built-in benchmark in Desktop Mode.

| Configuration | Average FPS | p99 frame time | Slowest five seconds |
| --- | ---: | ---: | ---: |
| Deck Physics profile, two reference runs | 60.92–61.99 | 22.67–24.26 ms | 54.0–54.8 FPS |
| Profile with installed patch | 63.34 | 21.70 ms | 55.0 FPS |

The slowest second with the patch averaged 51 FPS. Both sets use the same GPU scheduling and are presented as a check of the packaged setup. The benchmark reported GPU PhysX enabled with the installed patch.

[Installer compatibility and test details](https://github.com/mbushuev/deck-physics/blob/v0.4.0/docs/compatibility/borderlands-2.md)

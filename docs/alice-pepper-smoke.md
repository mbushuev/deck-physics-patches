# Alice: Madness Returns — Pepper Grinder smoke

In Deck Physics 0.3.2 or later, select **Alice: Madness Returns → Download patches → Pepper Grinder Smoke → Set Up Game**. The installer generates an opacity texture from the installed game and uses the 32-bit DXVK renderer supplied with Proton. To remove the effect of the patch, deselect it and run setup again.

## Lava checkpoint

Steam Deck OLED, Valve Proton 11.0-3, 1280 × 800, 100% render scale, 4× MSAA, PhysX High, uncapped frame rate, graphics CU mask `0x3f`, and blocking GPU waits. The comparison used the same saved checkpoint, camera position and gun. Each row covers two continuous 12-second trigger holds. Dense smoke covers seconds 4.5–8.5. Frame times come from presents with GPU profiling disabled. The short intervals used to capture verification screenshots are excluded.

| Renderer | Whole burst, FPS | Dense smoke, FPS | Whole burst, p99 | Slowest full second, FPS |
| --- | ---: | ---: | ---: | ---: |
| Stock, before | 52.53 | 41.09 | 29.18 ms | 36 |
| Pepper Grinder Smoke | 55.96 | 48.35 | 24.87 ms | 45 |
| Stock, repeat | 50.33 | 40.14 | 28.98 ms | 36 |

GPU clocks were automatic. These are measurements of this checkpoint, with some variation between runs. Smoke and pepper fragments were visible with both renderers. The installed patch reported rendering both compact and tiled smoke, and GPU PhysX remained active. Dense smoke still fell below 60 FPS.

## Package verification

The installer downloaded the patch into an empty cache and set up a new Proton prefix. All 27 source texture levels matched their expected hashes. The generated opacity texture had SHA-256 `f9f3dad3e44c84b4ce9305bc094793c78cb66fa1b1ec35bad36160a563d4cca4`. The test checked the loaded proxy against the Actions artifact and the loaded renderer against the DXVK DLL from Proton 11.0-3.

[Patch source and build instructions](../sources/alice-madness-returns/pepper-grinder-smoke/README.md)

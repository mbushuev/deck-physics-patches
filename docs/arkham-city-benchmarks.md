# Batman: Arkham City GOTY on Steam Deck OLED

Use Deck Physics 0.5.0 or later with the Steam GOTY build (200260). In Desktop Mode choose **Batman: Arkham City GOTY**, click **Download patches**, and select **Arkham City Physics Performance** on its own. Leave **Six-CU graphics mask** and **Blocking GPU waits** unchecked. Click **Set Up Game**, then **Enable in Steam**. Set PhysX to High in the game. Use **Run benchmark** to repeat the route.

## Profile

The patch uses four workers, parallel particle transforms, packed force and color calculations, ordered output and its own GPU wait policy. The [shared bridge](https://github.com/mbushuev/deck-physics/blob/main/docs/shared-bridge.md) enables background texture cleanup for City. The game keeps all eight compute units available. The selector only applies to this game.

Setup verifies the local inputs and builds the replacements from deltas. The archive includes the wait helper and a fallback bridge recipe. No game executables or NVIDIA DLLs are distributed. See [the preparation script](../sources/batman-arkham-city-goty/files/prepare_arkham_city.py) and [profile settings](../sources/batman-arkham-city-goty/patch.json).

## Performance

Steam Deck OLED, Desktop Mode, Valve Proton 11.0-3, 1280 × 800, PhysX High, four workers, VSync off, automatic GPU clocks and all effects. The in-game score covers the full route. Frame times cover the same six seconds after the camera cuts to the debris corridor. These are development measurements with the shared bridge and no profiler.

| GPU cache | Benchmark average | Debris corridor | Corridor p99 |
| --- | ---: | ---: | ---: |
| Cold | 59 FPS | 42.57 FPS | 30.72 ms |
| Warm | 59 FPS | 42.98 FPS | 30.04 ms |

The corridor still drops below 45 FPS. The full benchmark average does not describe the slowest scene.

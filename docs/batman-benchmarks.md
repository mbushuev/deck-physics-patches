# Batman: Arkham Asylum GOTY on Steam Deck OLED

## Shared bridge in 0.5.0

Refresh **Download patches** for Asylum and select **Batman Physics Performance**, the four cloth patches and **Six-CU graphics mask**. Clear **APEX Profiling Guard** and **Blocking GPU waits**. Click **Set Up Game**. This profile uses four workers, 64 registered texture states and synchronous cleanup by default. City uses separate settings.

In the Scarecrow wall sequence, development builds with PhysX High averaged 54.64 FPS with a cold cache and 55.29 FPS with a warm cache. Enabling background cleanup in the warm comparison gave 54.45 FPS. The wall sequence can fall below 60 FPS. These campaign samples and the older built-in benchmark measure different scenes.

## Earlier benchmark conditions

The tests used Batman: Arkham Asylum GOTY on Steam Deck OLED with Valve Proton 11.0-2e, PhysX 2.8.1.58, and PhysX High. They ran the game's built-in benchmark and scored 80 seconds per run.

## Uncapped performance on AC power

Both configurations used the Six-CU graphics mask, the same bridge and game settings, and automatic GPU clocks. Frame limiters and VSync were off during the scored interval.

| Configuration | Average FPS | Final five seconds | 99th-percentile frame time |
| --- | ---: | ---: | ---: |
| Graphics mask control | 82.63 | 71.4 FPS | 18.56 ms |
| Graphics mask, collision patches, and startup blocking waits | 87.56 | 71.8 FPS | 19.16 ms |

Adding the collision patches and blocking waits raised the mean by about 4.9 FPS. The final five seconds improved by 0.4 FPS and the 99th-percentile frame time rose by 0.60 ms.

## Optional APEX Profiling Guard

Two control runs and two runs with the profiling guard used the same
built-in flight in A–B–B–A order on Steam Deck OLED at 1280 × 787. All
runs used Valve Proton 11.0-2e, PhysX High, the graphics mask, blocking
waits and the four cloth collision patches. The Deck was connected to AC,
GPU clocks were automatic, and VSync and frame limiters were off. Scores
use seconds 15 through 90 of each frame log.

| Order | APEX Profiling Guard | Average FPS | p99 frame time |
| --- | --- | ---: | ---: |
| A1 | Off | 87.478 | 19.663 ms |
| B1 | On | 89.493 | 19.045 ms |
| B2 | On | 88.974 | 19.245 ms |
| A2 | Off | 88.626 | 17.955 ms |

The guard raised the two-run mean from 88.05 to 89.23 FPS (+1.34%).
Mean p99 rose from 18.81 to 19.15 ms. Both guarded runs returned to the
title screen after the benchmark and verified that the profiling sink
was inactive.

Deck Physics prepares a matching APEX DLL locally. The original signed
PhysXCore is used with this patch. The Batman loader rejected both a
modified PhysXCore and a control copy whose certificate directory was
cleared without changing its executable code.

The download contains the patch generator and manifest. During setup,
Deck Physics builds the guarded APEX module from the matching local game
file and loads it for the game session.

## Battery draw at a 60 FPS cap

Four runs used Gaming Mode on battery with the same screen brightness, game settings, and automatic GPU clocks. The optimized setup used the graphics mask, collision patches, and startup blocking waits.

| Configuration | Average FPS | Whole-device draw |
| --- | ---: | ---: |
| Unmodified Proton-ZLUDA stack | 59.23 | 12.89 W |
| Optimized setup | 59.29 | 12.17 W |

The combined changes reduced mean draw by **0.72 W (5.6%)** in this comparison.

## Wait policy on the patched setup

Separate comparisons kept the graphics mask and collision patches active in every run and changed only the wait policy. Each row summarizes two runs per policy on battery in Gaming Mode.

| Frame limit | Original waits | Startup blocking waits |
| --- | ---: | ---: |
| 60 FPS cap | 12.24 W at 59.41 FPS | 12.07 W at 59.21 FPS |
| Uncapped | 19.25 W at 87.56 FPS | 18.74 W at 87.91 FPS |

The capped pairs went in opposite directions. Both uncapped pairs favored blocking waits, with a mean saving of 0.52 W before rounding.


## Full-profile research

The experimental Batman profile combines cloth collision changes,
a phased GPU rigid-body solver, four PhysX workers, guarded CPU fast
paths and an indexed texture view cache for debris. It also restores
the shared debris budget through the GPU path and skips the inactive
profiling handlers in both PhysXCore and APEX. The public APEX Profiling
Guard above covers the APEX handlers. The research profile uses a
separate bridge and 19 locally prepared legacy GPU modules.

The following measurements used Steam Deck OLED on AC, Valve Proton
11.0-2e, PhysX High, 1280 × 787, automatic GPU clocks and the Six-CU
graphics mask. VSync, frame limits and profiling were off. Max_A1
scores cover seconds 5–95, including the camera transitions.

| Max_A1 run | Average FPS | p99 frame time |
| --- | ---: | ---: |
| Full research profile A | 100.402 | 19.821 ms |
| Full research profile B | 100.337 | 18.643 ms |

The two-run mean was **100.37 FPS**. In a separate control pair that
kept blocking waits and the original force-field evaluator, the combined
PhysXCore and APEX profiling guards raised the average from **82.07 to
98.44 FPS**. The GPU remained in auto and averaged 1,000 and 1,102 MHz
respectively. These are individual runs with the research stack.

The debris test starts from the same checkpoint before the wall breaks
and scores seconds 20–27 after load. With the old texture view cache,
the heavy window averaged 38.48 FPS and p99 was 52.54 ms. With the
indexed 3,840-slot cache, two runs averaged **58.47 and 58.11 FPS** with
p99 of 32.12 and 28.52 ms. The clean installed research profile still
had 164 of 407 frames over 16.67 ms in that window. This cache recorded
zero hits in Max_A1.

The full-profile visual checks showed moving flags, smoke, airborne
paper and the debris vortex.

## Batman Physics Performance

Deck Physics 0.3.1 installs the full profile using the
[bridge built by GitHub Actions](https://github.com/mbushuev/zluda-wine/actions/runs/46518167063).
On Steam Deck OLED, setup fetched the pinned bridge into an empty bridge cache
and generated all 19 GPU modules and their index. All generated files matched
the working installation byte for byte. The Unix bridge and two native helpers
also matched. The two Windows bridge modules were rebuilt and checked in-game.

Both bridges ran Max_A1 on AC at 1280 × 787 with Valve Proton 11, PhysX High,
the Six-CU graphics mask, four PhysX workers and automatic GPU clocks. The
scores cover seconds 5–95 with VSync, frame caps and profilers off.

| Bridge | Average FPS | p99 frame time | Average GPU clock |
| --- | ---: | ---: | ---: |
| Working local bridge | 99.13 | 19.18 ms | 1,100 MHz |
| Actions bridge | 95.98 | 21.01 ms | 1,037 MHz |
| Actions bridge, repeat | 100.37 | 20.76 ms | 1,102 MHz |

The GPU clocks varied across runs. The benchmark compares the complete game
launches at their measured clocks.

The separate wall-break checkpoint averaged **58.62 FPS** with a
**34.20 ms** p99 over seconds 20–27. The wall debris and the
vortex were visible in the captured run.

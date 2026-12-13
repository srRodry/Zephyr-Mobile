# Research 116 integration notes

Baseline srRodry/Zephyr-Mobile 0b4dfd53, 2026-12-13. Independent adaptations and validation boundaries.

| Source inspected | Applied | Kept separate |
| --- | --- | --- |
| [Xendroid-Plus](https://github.com/phforner0/Xendroid-Plus/tree/8b1919d36) | fda14e5c0 launch protection with one scan after the active ID arrives, directory symlink checks. Fable II 4D5307F1 float24 terrain and c23a43dae 64 KiB UMA watch threshold scoped to that title. | The D24S8 latch, 4K/16K shared watch arbitration, fiber migration and new HIR opcodes require their matching backends and differential testing. No global UMA change. |
| [ax360e](https://github.com/aenu1/ax360e/tree/f1ae5e7e) | 8d0466d9 physical-device filtering, skip idle vibrator service calls and clear unplugged state. | Auto-reset FIFO handoff from 75de7565 already has a gated counterpart. Preserve the runtime flag, per-player routing and companion support. Save files and pause lifecycle from the Canary fork are not interchangeable. |
| [Xenolith](https://github.com/dfdx047/Xenolith/tree/dfe4752e) | eb2d138c physical identifier writeback, 1816d3dc KGSL window accounting, 7d0d24ea one-second presentation samples, abd5858d thermal filtering, 1f9bfe13 lazy missing games. Zephyr retains its own covers, focus behavior and themes. | 8xx frame generation guard and Mali memory profiles are not a fix for Adreno 7xx. No bundled third-party driver or binary changes. |

## Device checks

Compare the same checkpoint, driver, effect mode and starting temperature against 115. Keep guest FPS separate from generated frames. Compare first export wait, missing geometry, smoke alpha and device loss across three cold starts and a sustained 15-minute run. Verify actual CPU/GPU sensor availability independently of the battery. No claimed speedup.

Check warm cache retention at launch, title-less boot, controller disconnect during rumble, fast library filtering, large missing-title lists and portrait/landscape HUD. Test terrain with and without sample-rate shading. Physical mapping E0000000 is biased by 4096 in PhysicalHeap::GetPhysicalAddress. A virtual or unaligned destination must never generate a PM4 write.

# Army TDC Research validation — 2026-12-13

Baseline: Research beta 110, commit `01171691d9dcf961ffbb79ab48158e3e61aecec8`.
Integrated experimental changes: `20f247c3714b35112006f2ac1ac3e65d15e8a77f`.

This is a Research candidate, not a stable release or a confirmed graphics fix.
Retain the existing Research package and signing certificate.

## Changes
- Session-only Army smoke/lighting modes 0–7: bit 2 disables the experimental host alpha packing; modes 0–3 retain the old behavior.
- First deferred MEMEXPORT early submission threshold 8 draws instead of 32 on the Army direct-delta path; 32 restores the prior threshold. Other early submissions preserve their threshold and cap.
- Sparse export comparison skips identical 256-byte regions and preserves unrelated guest bytes. Snapshot allocation overflow guarded.
- ArmyStages adds delta_us; ArmyFirstExport records first wait draw position, submission lag and early submits.
- Host differential publication regression: 1,040 cases, ASan and UBSan, passed on Actions run 49087283518.

## Device acceptance
1. On the Edge 30 Ultra, use the same driver, render resolution, game checkpoint and starting battery temperature as the baseline.
2. Compare mode 0 against mode 4 first at the same smoke/explosion scene; then 1 vs 5, 2 vs 6, 3 vs 7 if needed. Record screenshots and timestamps. Do not call the problem fixed solely because effects disappear.
3. Capture matched 120-frame telemetry windows after warm-up; compare median and tail frametime, first MEMEXPORT wait, submissions per frame, delta publication and thermal state. Compare the 8-draw setting against 32 separately with the same mode.
4. Check for broken lighting, soft particles, HUD, cutscenes, crashes and save progression; retest another title for regression.
5. Export the diagnostic ZIP. Use tools/compare-army-export.py before.zip after.zip with a matched frame range.

Independent post-export snapshots, adaptive GMEM/SYSMEM and device validation remain pending. No claimed FPS gain before measurement.

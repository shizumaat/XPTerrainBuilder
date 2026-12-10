# lt2glass (2026-12-09, closed)

(1) DONE: `agp_floors.flush` asks the armed shared-repo guard first; test
`test_agp_floors2090.py::test_an_armed_guard_refusal_is_asked_not_raised`
red on the pre-fix file, green with the fix.

(2) HECA T2_glass unit:46 O6 -0.337 -> -7.71: ATTRIBUTED, NOT FIXED.
- Instrument: replay `--sampler patch` reproduces the drawn reading
  (O1 +35.84 / O6 -7.77 vs drawn +35.75 / -7.71); `--sampler graded` does not.
- The worst cell is row 291 `Airport/T23/building_2_texture.obj`, a 2 m piece
  (obj x -1438..-1402) at 30.114161,31.397447 standing at z0 91.26 (the road)
  under pad building5 at ~98.6.  In 12b that piece was inside body b0 (243
  verts, class long_connector, excluded from O3/O6 by 12-04c) at zero 91.65;
  in 12f it is its own non-connector body (b2_421d6e4a, 210 verts) at 91.26.
  Drawn height moved -0.39 m; the -7.4 m is an UNMASKING of a piece buried
  in both builds.
- Interventions (fresh capture, replay, patch-sampler plan): lkdenfix,
  lunrouted, lphli, lheca3979 reverted -> unchanged; the GOOD sha 679dc1d1a's
  own capture + replay -> -7.46 (same split).  No merge in the window causes
  it; the 12b build's 2-body split is not reproduced by its own code's replay.
- The defect is the ground: pad building5 covers the curb road under T23.

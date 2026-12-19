# KMSO 12/30 runway dip — attribution, census and a runway-profile rule proposal (#2233)

Lane `lkmso`, 2026-12-09, base `origin/main` 34e776966. Attribution only: no
engine change in this round. Evidence is replay evidence (RULINGS
2026-11-17r): one fresh capture, four replay arms, a target census
off registered captures, public data. No tile build.

## 1. The site (owner 2026-12-09T00:34Z, 46.922388989, -114.102368942)

The owner's point lies on the 12/30 centreline at station s ≈ 420 m from the
RWY 12 threshold (0.6 m off the axis), inside the FAA end zone (first 762 m).
KMSO has one runway in apt.dat (8/26 is closed permanently, FAA NASR remark).

Control replay (`--replay KMSO.pkl --from constraints --emit --verify`),
12/30 built ridge against the straight line between the CIFP pins
(972.92 m at RWY 12, 977.19 m at RWY 30; 0.147 %, the ARINC gradient
`+0147` in the CIFP RWY record):

| station m | built z | straight chord | built − chord | DEM on centreline | target (trend) |
|---|---|---|---|---|---|
| 137 (Butler Creek, NHD) | 972.22 | 973.13 | −0.91 | 968.04 | 972.28 |
| 300 | 972.41 | 973.37 | −0.96 | 977.42 | 972.38 |
| **420 (owner site)** | **971.17** | **973.54** | **−2.37** | 973.39 | 971.21 |
| 508 (unnamed creek, NHD) | 969.94 | 973.67 | −3.73 | 965.51 | 970.00 |
| **586–600 (lowest point)** | **969.35** | 973.80 | **−4.44** | 969.94 | 969.14 |
| 762 (end of end zone) | 971.45 | 974.05 | −2.60 | 972.85 | 971.44 |
| 914 (end of the TDZ) | 973.75 | 974.27 | −0.52 | 974.11 | 974.00 |

- The dip is 4.44 m deep (s ≈ 600 m) and about 1,000 m long between the
  stations where it is 0.5 m under the chord (s ≈ 50 to 950). The lowest point
  is 3.57 m under the RWY 12 threshold.
- Grades: −1.44 % going down (s 450–500), +1.54 % coming up (s 650–850).
  The law allows 1.5 % (FAA E), and 0.8 % in the end zone.
- Change of grade: 2.12 pp per 100 m at s = 600. K = 305 m per 1 % allows
  0.33 pp per 100 m, so this is 6.5 times the K law. Change of grade per
  12 m ridge station: 0.24–0.26 pp. The row's bound is 0.039 pp.
- The verify DEFECT families read ALL ZERO (`runway_vertical_curve` 0). See §3 for why.
- Built z sits 0.43 m under to 0.48 m over the target (RMS 0.13 m), so the
  runway follows its target closely.

Plots (Pillow): `kmso_12_30_profile.png` and `kmso_12_30_profile_zoom.png`
in the lane scratchpad (upper panel profiles, lower panel change of grade
against the K band).

## 2. Mechanism: the target, not the side terrain

**The owner's reading is partly right.** The creek terrain is what pulls the
profile down. But it does not pull from beside the runway; it pulls from the
DEM UNDER THE CENTRELINE.

- The runway's target is spec §21: a moving quadratic fit of the production
  DEM, ±500 m tricube, sampled ONLY at the runway's own ridge vertices
  (`constraints/runway_chord._trend`), then shifted linearly through the two
  CIFP pins. Weight `[design] chord` 300.
- KMSO's DEM is USGS 3DEP 1/3" (10 m). Its source at the airport is dated
  **1961** (3DEP index). The DEM shows the two creek valleys as they were
  before the runway's NW part was built over them:
  - On the centreline, the DEM reads 968.0 at s = 150 and 965.4 at s = 520,
    with a 977.6 ridge between them at s = 320.
  - The valleys are as deep on the axis as 60 m either side, so there is no
    embankment in the data.
  - From s ≈ 750 on, the DEM is flat across the runway (the older runway).
- The DEM residual against its own trend reaches −5.52 / +4.48 m on the
  centreline. The quadratic fit cannot follow a 9 m, 150 m wide gully, so it
  averages it into a 1 km sag. The target itself has 3.08 % grade and
  6.46 pp per 100 m change of grade, 20 times K.

Row by row (`--why-from ctl.solved.pkl --why-vertex 55`, v55 = the lowest
ridge vertex):

| family | binding? | what it does |
|---|---|---|
| chord (target) | yes | holds every ridge vertex to the trend target |
| `runway_vertical_curve` (K) | yes, but held at 6.5× its bound | see §3 |
| `runway_end_zone` (no grade change, preference) | yes, held at its ceiling | same tolerance as K |
| `runway_chain` / `runway_profile` (crown to the strip edge) | lateral only | carries the ridge to the edge; ±0.34 m crown |
| `runway_flex` band | at 0.000 | no pad pulls the runway (beta_R 0) |
| stage-1 `runway.first_hold` | ≤ 0.05 m | the runway is solved first, alone (RULINGS 2026-11-02a (4)) |
| strip, taxiway, route, crossing ties | none on the ridge | stage 0 has no neighbour rows; stage 1 holds the runway within 0.05 m of stage 0 |

**Intervention A1 (proof).** One variable: the runway's target is the
straight chord (the §21.2 (2) fallback; `runway_chord._trend → None` in a
replay wrapper). Nothing else changes: the same capture, laws, strip and
neighbours.

| arm | bow vs chord | lowest point | z at owner site | max change of grade | site z−DEM (30 m) | DEFECTs |
|---|---|---|---|---|---|---|
| control (trend target) | −4.44 m at s 598 | 969.35 | 971.17 | 2.12 pp/100 m | mean −2.5, min −4.68 | 0 |
| **A1 chord target** | **0.00** | 972.83 (threshold overrun) | **973.54** | **0.001** | mean −0.14, min −2.44, max +1.65 | 0 |

- **The dip is gone.** The runway lies on the chord to ≤ 0.01 m over its whole length.
- The creek-side low ground stayed where it was, and it moved the runway by
  0.00 m. **Side terrain pulls nothing**: the runway-first stage already
  isolates it.
- The stage-1 hard set also settles cleaner. The worst hard row drops from
  0.0158 to 0.0003, and the first-hold rows relaxed in pass 1a drop from 146
  (worst 3.20 m) to 0.

## 3. Second finding: the K law is not enforced at 12 m ridge stations (verify is blind too)

The two rows at fault:

- **K row (12 m stations).** The `runway_vertical_curve` rows sit on the ridge
  stations, about 12 m apart. Each one is a three-term row in grade-change
  units, with bound b = d / K × 0.01 = 0.00039 at d = 12 m.
- **End-zone row.** The end-zone row (bound 0) uses the same three terms.

The projection (`solve/project._scaled`) and the hard set normalise a row by
Σ|c|/2 = 2/d. So "held at hard_tol_m 0.02 m" means the grade-change excess is
at most 0.02 × 2 / d = 0.0033 per station. That is **8.5 times the K bound
itself**, about 2.8 pp per 100 m.

The verify reader (`verify/runway.runway_vertical_curve`) adds the rate
quantum `coarse_noise_m × (1/d1 + 1/d2)`. That is 0.017 per station, so it
sees nothing under about 14 pp per 100 m.

At KMSO the built 0.26 pp per station (2.1 pp per 100 m, 6.5 × K) therefore
reads "held" and "0 DEFECT". The K law has been effectively unenforced on any
runway whose target curves.

| arm | change | bow | max change of grade (50 m bins) |
|---|---|---|---|
| control | — | −4.44 | 2.12 pp/100 m |
| A2: K rows × 100 (units only) | none, as the Σ\|c\| normalisation predicts | −4.42 | 2.04 |
| **A3: K rows ALSO over a ~100 m baseline** (every 8th station, same ruling head, hard) | the bound at 100 m is 0.17 m of surface, 8 × tolerance | **−3.16** | **0.70** |

- **A2 refutes the "units" reading.** The tolerance is scale-free, so
  restating the row in other units changes nothing.
- **A3 confirms the baseline reading.** A K-lawful trend profile still dips
  3.2 m at KMSO. K alone does not remove the dip; the target does.
- **Census inference (not measured on built surfaces).** The built ridge
  follows the target to within about 0.5 m, and nothing holds K below about
  2.8 pp per 100 m. So any runway whose target exceeds K most likely ships
  over K too. Nine runways in the census have such targets (§5).

## 4. What the published data says (scout, public sources)

| item | value | source |
|---|---|---|
| RWY 12 end | 3192.4 ft / 973.04 m (CIFP 3192 ft, 972.92 m) | FAA NASR APT_RWY_END, cycle 2026-11-26 |
| RWY 30 end | 3205.5 ft / 977.04 m (CIFP 3206 ft, 977.19 m) | same |
| **TDZE RWY 12** | **3200.2 ft / 975.42 m**: the highest point in the first 3,000 ft (914 m) | same |
| TDZE RWY 30 | 3205.6 ft / 977.07 m | same |
| field elevation | 3205.6 ft / 977.07 m; the ALP calls RWY 30 "TDZE & HIGH POINT" | NASR APT_BASE; 2026 ALP sheet 6 |
| FAA runway gradient | blank in NASR. The ALP prints "0.05 %", but the arithmetic gives 0.138 %. The CIFP ARINC record gives +0.147 % | NASR; ALP sheet 1; CIFP `RWY:RW12 ,+0147` |
| line of sight | the 2025 contour survey finds the 5 ft line of sight violated by **4.17 ft**. That is a CREST (convex), not a sag | 2026 ALP sheet 1, non-standard conditions |
| creeks | NHD intermittent streams cross the centreline at 137 m (Butler Creek) and 508 m (unnamed) from RWY 12. A culvert or fill is likely but not documented | USGS NHD MapServer layer 6 |
| DEM | the 3DEP 1/3" source at the airport is dated 1961. The MT 2021 1 m lidar tiles are VOID over the airport (#2229) | 3DEP index; TNM `MT_Statewide_Phase3_2021_B21` |

URLs:
- https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip
- https://admin.flymissoula.com/wp-content/uploads/2026/05/2026-0116_MSO-ALP-UPDATE.pdf
- https://admin.flymissoula.com/wp-content/uploads/2023/11/01-MSO-Inventory.pdf
- https://admin.flymissoula.com/wp-content/uploads/2020/03/Chapter-6-ALP-Narrative-and-ALP-Set.pdf
- https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/6
- https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer
- https://tnmaccess.nationalmap.gov/api/v1/products

**Reading.** The real 12/30 rises from RWY 12. It climbs at least 2.4 m in
its first 914 m (to the TDZE, about 0.26 %), then about 1.65 m over the
remaining 1,985 m (about 0.08 %). That is a CONVEX profile, consistent with
the published crest violation.

Nothing published shows a sag. The built dip (−4.4 m, concave) has the
opposite sign. Even the straight chord sits 1.15 m under the TDZE at the end
of the TDZ. The runway crosses both creeks on fill.

## 5. Census — targets at the 7 test airports, the 4 certified airports and KMSO

Off each airport's latest registered capture (`frames.py latest ICAO --kind
capture`; the trend code is today's, and the capture's DEM is the one it was
taken on).

**Columns:**
- `resid`: the centreline DEM's short-wave relief, the DEM minus its own trend, min / max.
- `tgt dg`: the target's largest change of grade, pp per 100 m. K allows 0.33.
- `bow`: the target against the straight chord.
- `|tgt−DEM|`: the mean misfit of the target to the DEM.
- `|chord−DEM|`: the same for the chord.

| airport (DEM) | runway | bow min / max m | tgt dg | resid m | \|tgt−DEM\| / \|chord−DEM\| | class |
|---|---|---|---|---|---|---|
| **KMSO (3DEP 10 m, 1961)** | 12/30 | **−4.67** / +0.33 | **6.46** | **−5.52 / +4.48** | 1.58 / 1.86 | **DEM feature pulls the profile** |
| KATL (1 m) | 08R/26L | −11.07 / +0.12 | 0.87 | −0.15 / +0.69 | 0.50 / 5.73 | long-wave, lidar-backed: real |
| KATL | 08L/26R | −5.80 / 0.01 | 0.44 | −0.13 / +0.42 | 0.42 / 3.31 | real |
| KATL | 10/28 | −4.36 / +0.46 | 0.55 | −0.54 / +0.49 | 0.60 / 2.29 | real |
| KATL | 09L/27R | −1.49 / +2.09 | 0.21 | ±0.09 | 0.09 / 0.96 | real |
| KATL | 09R/27L | 0 / +0.41 | 0.35 | −0.04 / +0.31 | 0.23 / 0.03 | real, small |
| KEGE (1 m) | 07/25 | −2.67 / +0.43 | 0.76 | −0.19 / +0.74 | 0.50 / 1.23 | real |
| KMCI (1 m) | 01R/19L | 0 / +4.15 | 0.26 | ±0.25 | 0.35 / 1.74 | real |
| KMCI | 01L/19R, 09/27 | ≤ 1.9 | ≤ 0.18 | ≤ 0.28 | ≤ 0.25 | real, small |
| PHLI (1 m) | 17/35, 03/21 | 0 / +2.33 | ≤ 0.28 | ≤ 0.26 | 0.72–0.75 / 1.84 | real |
| CYYZ (HRDEM 1 m) | 15L/33R | −0.62 / +6.05 | 0.30 | ±0.10 | 0.34 / 2.10 | real |
| CYYZ | 05/23, 15R/33L, 06R/24L, 06L/24R | −3.41 … +2.34 | ≤ 0.16 | ≤ 0.16 | ≤ 0.59 | real |
| EGLL (1 m) | 09L/27R, 09R/27L | 0 / +1.26 | ≤ 0.10 | ≤ 0.09 | ≤ 0.08 | real, small |
| BIKF (IslandsDEM 2 m) | 01/19 | 0 / +5.47 | 0.22 | ±0.16 | 0.07 / 3.05 | real |
| BIKF | 10/28 | −1.19 / +2.10 | 0.34 | ±0.21 | 0.20 / 0.92 | real |
| HECA (Copernicus 30 m) | 05R/23L | −8.54 / 0 | 0.34 | −0.52 / +0.23 | 1.62 / 6.85 | coarse DEM: long-wave, real per the owner's "HECA is not flat" |
| HECA | 05C/23C, 05L/23R | −2.74 … +0.67 | ≤ 0.48 | ≤ 0.42 | ≤ 0.89 | coarse |
| LGAV (30 m) | 03R/21L, 03L/21R | −6.17 / −5.76 | ≤ 0.21 | ≤ 0.09 | 1.9 / 5.4–5.6 | coarse; the target misfits the DEM 1.9 m. Ask (Q4) |
| OMDB (30 m) | 12L/30R, 12R/30L | −3.53 … +0.77 | ≤ 0.32 | ≤ 0.30 | ≤ 0.11 | coarse |
| LDSP (FABDEM 30 m) | 05/23 | −0.93 / +4.19 | 0.47 | ±0.17 | 1.38 / 1.63 | coarse |

- **Pulled by a local DEM feature: 1 runway of 28, KMSO 12/30.** Every other
  runway's centreline DEM is smooth to its own trend within ±0.74 m. KMSO is
  ±5.5 m. Its target needs 20 × K; the next worst needs 2.7 × K (KATL 08R/26L).
- **Real long-wave curves: the other 27 runways.** On lidar the target fits
  the DEM within 0.1–0.75 m where the chord misses it by up to 5.7 m
  (KATL 08R/26L). These are surveyed pavement sags and crowns, and a straight
  chord would bury or float them.
- **Targets over K: 9 runways.**

  | runway | tgt dg, pp/100 m | × K |
  |---|---|---|
  | KMSO 12/30 | 6.46 | 20 × |
  | KATL 08R/26L | 0.87 | 2.7 × |
  | KEGE 07/25 | 0.76 | 2.3 × |
  | KATL 10/28 | 0.55 | |
  | HECA 05L/23R | 0.48 | |
  | LDSP 05/23 | 0.47 | |
  | KATL 08L/26R | 0.44 | |
  | KATL 09R/27L | 0.35 | |
  | HECA 05R/23L | 0.34 | |

  BIKF 10/28 is at 0.34 against a bound of 0.333, which is about level.
  Under §3 these likely ship over K. Not measured on built surfaces in this
  round.

## 6. Rule proposal (for the owner)

**R1 — the runway profile = least curvature through what is PUBLISHED,
within the law.**

- The target is the smoothest profile (least change of grade) through the
  hard pins: CIFP thresholds, crossing anchors, seam pins.
- The hard laws bound it:
  - max grade 1.5 % (FAA C–E, ICAO 4) or 2 %
  - end-zone 0.8 %
  - no change of grade in the FAA end zones (lesser of the quarter and 762 m)
  - K = 305 m per 1 % (FAA C–E) or 300 / 150 / 75 m (ICAO 4 / 3 / 1–2)
- Where a published elevation exists, it is a soft datum. For the US that is
  the TDZE (the highest point in the first 914 m) and the field elevation
  (the airport's high point). With neither, the target is the straight chord.

**R2 — the DEM enters the runway profile only where the DEM reads the
runway.** The §21 trend stays as the target only when all three hold:

- (a) The centreline DEM's short-wave relief against its own trend is within
  ±0.75 m (proposed bar). The census separates KMSO at ±5.5 from every other
  runway at ≤ 0.74.
- (b) The trend target is itself K-lawful (≤ 1.5 × K proposed: KMSO 20 ×,
  next worst 2.7 ×). Otherwise it is fitted UNDER the K and end-zone laws (a
  constrained fit, not the moving quadratic).
- (c) It never contradicts a published datum by more than the DEM-class
  tolerance.

Where any of the three fails, the target falls back to R1. This is the "DEM
predates the airport" class of 2026-11-06a (2) ("built up as FILL, never
pulled down to the DEM") read locally along the runway rather than
airport-wide.

**R3 — side terrain never pulls the centreline.** This is already true by
construction (runway first, stage 0 alone). A1 measured 0.00 m. Kept and
twinned. The adjacent ground fills to the runway (11-06a (2)).

**R4 — K is enforced where it can be seen.** The bug fix, no new law:

- The K and end-zone rows are stated over a baseline whose bound exceeds the
  0.02 m held tolerance with margin. At least about 100 m: 0.17 m of surface.
  The 12 m rows can stay as smoothness.
- The verify reads K per 100 m, the `rwy_profile.py` reading, not per 12 m
  under a 0.1 m quantum.
- A3 shows the effect at KMSO: 2.12 → 0.70 pp per 100 m.

**Numbers at KMSO under the proposal.**

- Under R1 with the CIFP pins only (= A1): a straight 0.147 % from 972.92 to
  977.19. The dip goes from −4.44 to 0.00, and the change of grade is 0. The
  creek-side strip fills to it.
- With the FAA TDZE as a datum (Q2): about 0.26 % to about 975.4 by s ≈ 900,
  a vertical curve of at least 55 m just past the end zone, then about
  0.08 % to 977.19. That is convex, like the real runway.

## 7. Owner questions (with recommendations)

1. **The runway gate (R2).**
   - Options:
     - (a) Fall back to the chord, or R1, where the centreline DEM is not
       runway-like (±0.75 m relief, or a target over 1.5 × K).
     - (b) Always the straight chord or R1, with the DEM never in the
       runway profile.
     - (c) Keep today's trend.
   - **Recommend (a).** (b) would lose the surveyed curves the census shows
     on lidar (KATL 08R/26L: chord misfit 5.7 m against the trend's 0.5 m).
     (c) keeps the KMSO dip.
2. **Published TDZE / field elevation as profile data.**
   - What it gives: FAA NASR has TDZE for every US runway end. At KMSO it
     makes the profile convex (+1.15 m over the chord at s = 914).
   - The cost: it is a new data source, and the feature freeze runs until
     1.0.
   - **Recommend:** file as Post 1.0. For now, R1 with the CIFP pins (the
     chord) is the fix.
3. **R4 (K seen at 100 m).**
   - The K law is hard on paper but held only to about 2.8 pp per 100 m at
     12 m stations, and the verify cannot see under about 14 pp per 100 m.
   - Fixing it moves the runways whose targets exceed K (up to 9 in this
     census; KATL 08R/26L the largest).
   - **Recommend yes**, as a bug fix with a census of movers at the drawn
     gate's sites.
4. **Coarse-DEM bows (30 m Copernicus/FABDEM: LGAV −6 m, HECA 05R/23L −8.5 m).**
   - These are smooth (they pass R2 (a)), but a 30 m DEM cannot tell a sag
     from a drainage swale beside the runway.
   - Should R2 also require a fine/lidar DEM, or a published datum, before a
     bow over, say, 2 m is kept?
   - **Recommend:** no change now. HECA is ruled "not flat", and LGAV is
     certified. Revisit if a sim read flags them.
5. **FAA end zone "no grade change" stays a preference** (hard at the K
   ceiling).
   - The KMSO dip sits inside RWY 12's end zone.
   - **Recommend:** keep the preference, read it at the R4 baseline.

## 8. Reproduce

- Capture:

  ```
  v2_solve_replay.py --capture KMSO --out KMSO.pkl
  ```

  36 s, 2.8 GB RSS. Registered as a `capture` frame.
- Control:

  ```
  --replay KMSO.pkl --from constraints --emit DIR --solved-out ctl.solved.pkl --verify --site 46.922388989,-114.102368942 --site-radius 30
  ```

- Why:

  ```
  --why-from ctl.solved.pkl --why-vertex 55
  ```

- **Arms** (replay wrappers, not shipped):
  - A1: `runway_chord._trend = lambda *a, **k: None`.
  - A2: wrap `runway_profile.runway_vertical_curve` so its rows (terms,
    bounds, ceiling) are multiplied by 100.
  - A3: wrap it to also emit the same three-term K rows over every 8th
    `curve_stations` station (offsets 0..7). Same ruling head, bound
    `runway_vertical_curve_bound(mean d)`.
- **Census:** off each capture, `runway_chord._chords(pm, law, airport)`. Per
  runway, at 25 m stations: the target vs `straight_z`, its own change of
  grade, and the DEM at the ridge vertices minus `trend.at(s)`.

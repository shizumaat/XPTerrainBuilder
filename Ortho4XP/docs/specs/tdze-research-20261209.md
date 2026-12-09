# TDZE and threshold elevations as runway-profile soft points: decision memo (#2233 follow-up)

Scout `ltdze`, 2026-12-09, base `origin/main` 34e776966. Read and measure
only: no engine change, no tile build. Evidence is target-level replay off
capture pickles (RULINGS 2026-11-17r). Owner question 2026-12-09T01:05Z: is
it worth pursuing touchdown-zone elevation (TDZE) and threshold elevations as
extra soft points for runway profiles? Feature freeze: a Post 1.0 decision.

Context: `kmso-runway-dip-20261209.md` (branch `claude/lkmso`) §6 R1/R2 and
§7 Q2; the fix lane `lkmsofix` adds the R2 gate (DEM trend only where it
reads the runway, else least curvature through the CIFP pins).

## 0. Answer

**US-only, Post 1.0, and in a narrow role.** Do not pursue outside the US.

- **The data is good.** FAA NASR TDZE agrees with the DEM to −0.16 …
  +0.02 m at all 22 runway ends measured off KMSO (§4.2). Those are KTEX,
  KEGE, KASE, KATL × 5 and KMCI × 3; 20 ends are on 1 m / lidar DEMs, and
  KASE's DEM class was not checked. Only the 1961 DEM at KMSO disagrees
  (+2.20 / −2.28 m).
- **Where it matters: a runway whose DEM does not read it (R2 (a) fails,
  the KMSO class).**
  - There every DEM-derived target follows the wrong ground. The
    constrained fit of the trend is 2.50 m under the RWY 12 TDZE.
  - TDZE soft points move the fallback by 1.38 m. They turn the chord
    convex, the sign the published crest violation implies: +1.38 m over
    the chord at s ≈ 770 m. That holds within every law (K, end zone,
    max grade).
  - On today's census this is 1 runway of 28.
- **Where it does not help.**
  - **A runway whose trend passes the gate.** Two points per runway end
    cannot describe a lidar profile. The least-curvature profile through
    TDZE departs from a passing lidar trend by up to 3.98 m (KATL 09R/27L),
    while the trend already meets TDZE within 0.27 m.
  - **A runway whose trend only fails K, if R2 (b) is the constrained fit
    the spec words** (§4.4). That fit meets TDZE within −0.15 … +0.48 m
    without it.
  - TDZE is therefore a CHECK on the trend (the spec's R2 (c)) and a datum
    for the R2 (a) fallback, not a replacement.
- **The published points can break the law.** At KASE 15/33 they need
  ≥ 2.06 % against a 2.0 % cap. A TDZE feature therefore needs a data-vs-law
  rule (§4.3).
- **Outside the US there is no usable source.** ICAO publishes TDZE only for
  precision-approach runways, in ~200 national AIPs (PDF or HTML, terms vary
  by state). No open, global, machine-readable dataset carries it: not
  X-Plane CIFP, Navigraph DFD, apt.dat or OurAirports (§1).
  Threshold elevations, which we already pin worldwide from CIFP, are the
  global ceiling.

**A finding for `lkmsofix` (not a TDZE question).** Read the spec's R2 (b)
("target ≤ 1.5 × K") as a fallback to the chord, and it drops 4 lidar
runways to the chord:
- KEGE 07/25 (a certified airport)
- KATL 08L/26R, 10/28 and 08R/26L

On those runways the DEM agrees with the published TDZE within 0.16 m, and
the chord misses it by 2.5–3.0 m. The spec's own text for (b) is "fitted
UNDER the K and end-zone laws (a constrained fit)", not the chord. §4.4
measures that arm.

## 1. Availability

| source | THR elev | TDZE | runway-end / displaced elev | gradient | coverage | ships with X-Plane / data repo |
|---|---|---|---|---|---|---|
| FAA NASR 28-day subscription, `APT_RWY_END.csv` (cycle EFF_DATE 2026/11/26) | `RWY_END_ELEV` (0.1 ft) | `TDZ_ELEV` (0.1 ft) | `DISPLACED_THR_ELEV` + `DISPLACED_THR_LEN` | `RWY_GRAD` column exists, **0 of 39,866 rows filled** | US + territories only; counts below | **neither**: not in X-Plane, not in `/Users/noah/XPTerrainBuilderData` (searched) |
| X-Plane CIFP `RWY:` record (`Resources/default data/CIFP`, cycle 2406; `Custom Data/CIFP`, Navigraph 2612) | yes, whole feet | **no field** | displaced distance (ft), no displaced elevation | default: 6,310 of 39,673 records; Navigraph: 43,741 of 44,758 | worldwide (both carry EGLL, LGAV, BIKF, OMDB, HECA, …) | yes. **The engine already pins it** (`airport/cifp.py`, `Settings_Model.autodetect_cifp`: Custom Data wins) |
| ARINC 424 / Navigraph DFD `tbl_runways` | `landing_threshold_elevation` | **no column** | `displaced_threshold_distance` | `runway_gradient` | worldwide | Navigraph licence (personal, non-transferable; `Custom Data/cycle_info.txt`) |
| X-Plane `apt.dat` | no | no | no | no | worldwide | the airport header carries FIELD elevation (ft) only. The 1302 metadata keys hold no elevation: census of the global apt.dat gives 23 keys (gui_label, country, …, datum_lat/lon, transition_alt/level, flatten, closed) |
| OurAirports `runways.csv` | `le_/he_elevation_ft` | no | `le_/he_displaced_threshold_ft` | no | worldwide, volunteer; fill rate NOT MEASURED (§6) | no |
| National AIP / eAIP AD 2.12 "THR elevation and highest elevation of TDZ of precision APP RWY" | yes | **precision-approach runways only** | no | "slope of RWY-SWY" column (often coarse) | every ICAO state, ~200 AIPs; HTML (e.g. eAIP NL, FR) or PDF | no |
| EUROCONTROL EAD Basic | as the AIPs | as the AIPs | — | — | ECAC + others | free registration with personal credentials, web-only, non-commercial reuse with attribution. EAD Pro (AIXM) needs a signed data-user agreement |
| ICAO PANS-AIM (Doc 10066) data catalogue | required; 0.5 m NPA, 0.25 m PA | required for PA runways | — | — | a requirement, not a dataset | — |

### FAA NASR fill rates

Measured on `APT_RWY_END.csv`, 39,866 runway ends, joined to `APT_BASE`.

| population | ends | `RWY_END_ELEV` | `TDZ_ELEV` | displaced > 0 | … with `DISPLACED_THR_ELEV` |
|---|---|---|---|---|---|
| all | 39,866 | 59.1 % | 29.0 % | 8.7 % | 5.2 % |
| airports (site type A) | 31,899 | 54.0 % | 35.9 % | 10.8 % | 6.5 % |
| public-use airports | 14,013 | 90.4 % | 74.1 % | 15.9 % | 12.8 % |
| airports with an ICAO id (what we build) | 8,954 | **95.5 %** | **90.7 %** | 13.4 % | 12.9 % |
| ILS ends | 1,554 | 99.5 % | 99.5 % | 17.4 % | 17.4 % |

TDZE source: "3RD PARTY SURVEY" for 7,759 ends. The next largest are AVN
(876), blank (666), OWNER (440), NGS (430) and MILITARY (402).

## 2. Access, format, licence, cadence

- **FAA NASR.**
  - Format: `https://nfdc.faa.gov/webContent/28DaySub/extra/<DD_Mon_YYYY>_APT_CSV.zip`,
    a CSV zip of 8.5 MB. Unzipped, `APT_RWY_END.csv` is 11.6 MB and
    `APT_BASE.csv` 9.9 MB.
  - Cadence: 28 days (AIRAC).
  - Licence: a US federal-government work, public domain and redistributable.
    The page's own terms were NOT re-read this round.
  - No PDF scraping needed.
- **AIPs outside the US.**
  - Per-state HTML or PDF, on the 28-day AIRAC cycle.
  - Copyright sits with each state or ANSP. Examples: the UK CAA owns its
    content and needs approval beyond its stated uses; EAD Basic allows
    non-commercial reuse with attribution, under personal non-transferable
    credentials.
  - Getting TDZE means scraping AD 2.12 tables state by state, with
    layouts that differ by state. The value exists only for precision
    runways.
  - eAIP NL (LVNL) refused automated fetch (HTTP 403).
- **OurAirports.**
  - `runways.csv` is 4.09 MB, updated nightly, and public domain ("All
    data is released to the Public Domain", ourairports.com/data).
  - No TDZE. Its end elevations duplicate what CIFP gives worldwide, to
    better than OurAirports' volunteer provenance.
- **Navigraph / Jeppesen.** Personal subscriber licence. We may READ the
  user's installed copy, as we already do for CIFP, but never redistribute
  it. It has no TDZE anyway.

## 3. Build-time cost

Measured on local data, at dev nice. Single runs, so ±25 %.

- **Acquisition.**
  - One 8.5 MB download per 28-day cycle, for the whole US. The download
    was not re-run (the copy the `lkmso` scout fetched was read).
  - A trimmed table is 8,689 rows: ICAO-id airports, end / displaced /
    TDZ elevations. That is 204 KB as CSV and **78 KB gzipped**, small
    enough to ship in the engine and refresh per AIRAC with the data repo
    (`build_airport.py --refresh-data`; a new scope would be needed).
- **Parse.** Reading `APT_BASE.csv` and `APT_RWY_END.csv` whole with the
  `csv` module takes **0.18–0.49 s** per process. That cost is per build,
  not per tile, and the trimmed table would be ~0.01 s.
- **Solve.**
  - The research QP (OSQP, 10 m stations) takes 0.46–174 s per runway. That
    time is spent enumerating where the TDZE maximum sits (4–76 QPs). It is
    not a production estimate.
  - In production, TDZE would be a few soft rows (or an upper bound plus one
    soft row) inside the existing stage-0 runway solve, or a target-time
    constrained fit. Its cost is NOT MEASURED. Measuring it needs an engine
    change, then the harness entry `v2_solve_replay.py --replay <ICAO>.pkl
    --from constraints --verify` timed with `--runs N`.

## 4. Measured difference (target-level replay; no solve, no emit)

### 4.1 Method

Script: `tdze_arm.py`, in the scout's scratchpad, deleted at report. It
reproduces from §6 below.

- **Inputs.** Off each capture pickle, `runway_chord._chords(pm, law,
  airport)` gives every runway's CIFP pins (s0, z0), (s1, z1), the
  production trend target `c.z(s)` and the DEM at the ridge vertices.
- **Stations.** Every 10 m over the apt.dat runway length.
- **Arms.**
  - **R1** = least curvature through the CIFP pins alone. With no other
    datum, and every law met, this is the straight chord (`straight_z`).
  - **R2** = the spec's gate. The trend where the centreline DEM's
    short-wave relief is within ±0.75 m AND the trend's change of grade is
    ≤ 1.5 × K. Else R1. Read literally as a fallback (see §0 and §4.4).
  - **T (TDZE)** = least change of grade through the CIFP pins, subject to
    the hard laws: max grade by code, end-zone 0.8 %, no grade change in the
    FAA end zones, and K per 10 m station (FAA C–F 305 m, A/B 91.4 m). It
    adds these NASR data:
    - **TDZE.** The max over [THR, THR + 914 m] is ≤ TDZE + 0.05 m. It also
      REACHES TDZE (a soft point at the enumerated best station) when TDZE
      stands more than 0.05 m above the pin.
    - **Physical end.** `RWY_END_ELEV` is a soft point at the physical end
      where the threshold is displaced (the CIFP pin is the landing
      threshold).
    - **Field elevation.** `APT_BASE.ELEV` is an upper bound.
    - Soft weight: 100 per (0.05 m)², against the curvature in K-bound units.
  - **F (§4.4)** = the trend fitted UNDER the same laws (least squares to the
    trend, no TDZE). This is the spec's R2 (b) text.
- **Columns.**
  - `|T−R1|`, `|T−R2|`: the max centreline difference in metres, over the
    runway.
  - `Δg`: the max difference in grade between the two profiles, in
    percentage points.
  - `dg`: a profile's own max change of grade, in pp per 100 m. K allows
    0.328 (C–F) or 1.094 (A/B).
- **Captures.**
  - KMSO and KTEX: fresh at 34e776966, 36 s / 2.8 GB and 35 s / 4.5 GB RSS.
  - KEGE: `frames/lkege3`. KASE: `frames/lpadshape`. KATL:
    `frames/lsolvecache`. KMCI: `frames/l2068d`. KASE's pickle predates 4
    PlanarMap fields; the warning names channels this arm does not read.

### 4.2 Does the published TDZE agree with the DEM, the trend and the chord?

Each cell gives max(profile over the TDZ) − TDZE, in metres. "pin" = TDZE −
CIFP pin; a TDZE at or under the pin means the TDZ peak is the threshold.

| runway end | DEM (class) | TDZE − pin | DEM | trend (today) | chord (R1) |
|---|---|---|---|---|---|
| KMSO 12 | 3DEP 10 m, 1961 | +2.50 | **+2.20** | **−1.47** | **−1.16** |
| KMSO 30 | | −0.12 | −2.28 | +0.12 | +0.12 |
| KTEX 09 | lidar inset (capture log) | −0.09 | −0.10 | +0.04 | **+4.28** |
| KTEX 27 | | +0.03 | −0.10 | −0.09 | −0.07 |
| KEGE 07 | 1 m | +5.91 | −0.16 | +0.49 | **+3.04** |
| KEGE 25 | | −0.09 | −0.09 | +0.09 | +0.09 |
| KASE 15 | not checked | +17.43 | +0.02 | +0.09 | +0.86 |
| KASE 33 | | +0.15 | −0.16 | −0.21 | −0.21 |
| KATL 09L / 27R | 1 m | −0.09 / +2.01 | −0.01 / −0.03 | +0.09 / −0.00 | +0.09 / **+1.13** |
| KATL 09R / 27L | | +0.06 / +4.24 | −0.13 / −0.06 | −0.06 / +0.14 | −0.10 / −0.08 |
| KATL 08L / 26R | | −0.12 / 0.00 | −0.03 / −0.03 | +0.12 / +0.03 | +0.12 / **+2.53** |
| KATL 10 / 28 | | +0.09 / −0.15 | −0.12 / −0.09 | −0.09 / +0.65 | −0.09 / +0.35 |
| KATL 08R / 26L | | −0.06 / +0.15 | −0.07 / −0.05 | +0.08 / +0.10 | +0.06 / **+2.48** |
| KMCI 01L / 19R | 1 m | +0.18 / +3.23 | −0.10 / −0.07 | −0.19 / +0.23 | −0.19 / −0.37 |
| KMCI 01R / 19L | | +0.12 / +4.94 | −0.08 / −0.16 | +0.17 / +0.27 | −0.12 / **−1.30** |
| KMCI 09 / 27 | | +0.24 / +0.03 | −0.09 / −0.14 | −0.13 / −0.03 | +0.91 / −0.03 |

**Reading:**
- The DEM agrees with the published TDZE within **−0.16 … +0.02 m** at all
  22 ends off KMSO. The DEM sits slightly UNDER the TDZE throughout,
  consistent with the TDZE being the crown and pavement top.
- The trend agrees within −0.21 … +0.65 m.
- The chord misses by up to **+4.28 m** (KTEX 09: the real runway sags under
  it).
- KMSO is the only runway where the DEM contradicts the TDZE.

NASR end elevations against the CIFP pins (non-displaced ends): within
−0.18 … +0.15 m. That is CIFP's whole-foot rounding (±0.15 m), so a NASR
threshold adds about 0.1 m of precision over the pin, no more.

### 4.3 The table asked for: T against R1 and against R2

| runway | code | R2 picks | \|T−R1\| m (at s) | \|T−R2\| m | Δg T vs R1 pp | Δg T vs R2 pp | dg T / R2 pp/100 m | T meets TDZE (m) |
|---|---|---|---|---|---|---|---|---|
| **KMSO 12/30** | 4E | chord (relief 5.67, dg 6.97) | **1.38** (769) | **1.38** | 0.19 | 0.19 | 0.327 / 0.000 | +0.05 / +0.12 |
| KTEX 09/27 | 4B | trend | 4.19 (928) | 1.59 | 1.01 | 0.54 | 0.112 / 0.338 | +0.10 / −0.11 |
| KEGE 07/25 | 4E | chord (dg 0.79 > 1.5 K) | 3.06 (869) | 3.06 | 0.51 | 0.51 | 0.255 / 0.000 | 0.00 / +0.09 |
| KASE 15/33 | 4B | trend | **infeasible** | — | — | — | — | — |
| KATL 09L/27R | 4F | trend | 1.44 (2052) | 3.38 | 0.13 | 0.63 | 0.018 / 0.213 | +0.09 / 0.00 |
| KATL 09R/27L | 4F | trend | 4.27 (979) | **3.98** | 1.04 | 1.04 | 0.327 / 0.402 | +0.05 / +0.05 |
| KATL 08L/26R | 4F | chord (dg 0.58) | 2.79 (1472) | 2.79 | 0.29 | 0.29 | 0.054 / 0.000 | +0.12 / +0.05 |
| KATL 10/28 | 4F | chord (dg 0.73) | 0.29 (861) | 0.29 | 0.07 | 0.07 | 0.025 / 0.000 | +0.02 / +0.16 |
| KATL 08R/26L | 4F | chord (dg 0.98) | 2.94 (1669) | 2.94 | 0.28 | 0.28 | 0.051 / 0.000 | +0.06 / 0.00 |
| KMCI 01L/19R | 4F | trend | 3.14 (1021) | 3.63 | 0.39 | 0.54 | 0.329 / 0.206 | +0.05 / +0.05 |
| KMCI 01R/19L | 4E | trend | 3.83 (1009) | 1.30 | 0.49 | 0.75 | 0.327 / 0.345 | +0.05 / +0.05 |
| KMCI 09/27 | 4E | trend | 1.03 (1312) | 0.84 | 0.10 | 0.13 | 0.020 / 0.134 | +0.01 / −0.03 |

- **Against R1 (the chord).** TDZE moves the profile by 0.29–4.27 m. The
  largest moves fall where §4.2 shows the chord missing a lidar-confirmed
  TDZE.
- **KMSO.** T rises at 0.33 % to the TDZE by s ≈ 770–914 m, then flattens.
  That is convex, the sign the 2026 ALP's crest violation implies, and the
  owner's dip site stands 1.38 m HIGHER than under the chord.
- **Against R2 where R2 keeps the trend (lidar).**
  - T departs from the trend by 0.84–3.98 m. Two points per runway end
    cannot carry a lidar profile.
  - T is the WORSE target there. It fits the TDZE (by construction), but the
    trend already fits the TDZE within 0.27 m (§4.2) AND follows the DEM
    between.
- **KASE 15/33 is INFEASIBLE under the law.** The published points need
  more than 2.0 %, the code-B cap, between the TDZ end and the RWY 33
  threshold:
  - TDZE 15 = 7,737.2 ft, at most 914 m past the RWY 15 threshold.
  - RWY 33 displaced threshold = 7,820.4 ft, 305 m from its end.
  - Over the ≤ 1,224 m between them that is ≥ 2.06 %.
  - Published data and the max-grade law disagree there. A TDZE feature
    would need the steep-runway yield (RULINGS 2026-10-26n) or a
    data-tolerance rule.

### 4.4 Arm F: R2 (b) as the spec words it (a constrained fit, not the chord)

The trend least-squares-fitted under K, the end zones and the max grade;
no TDZE. Measured on the five runways the literal gate sends to the chord.

| runway | \|F−chord\| m | \|F−trend\| m | \|F−T\| m | F dg pp/100 m | F over TDZ − TDZE (m) |
|---|---|---|---|---|---|
| KMSO 12/30 | 2.15 | 2.96 | 3.52 | 0.327 | **−2.50** / +0.12 |
| KEGE 07/25 | 2.59 | 0.84 | 0.71 | 0.327 | +0.48 / +0.09 |
| KATL 08L/26R | 5.81 | 0.44 | 3.31 | 0.329 | +0.12 / 0.00 |
| KATL 10/28 | 4.36 | 0.47 | 4.58 | 0.328 | −0.09 / +0.28 |
| KATL 08R/26L | **10.85** | 1.07 | 7.91 | 0.327 | +0.06 / −0.15 |

**Reading:**
- Where the DEM is lidar, the constrained fit stays within 0.44–1.07 m of
  the trend, holds K, and meets the published TDZE within −0.15 … +0.48 m
  WITHOUT using it. The chord on those runways is up to 10.85 m off
  (KATL 08R/26L).
- **So `lkmsofix` should implement (b) as the constrained fit, never the
  chord.**
- TDZE then matters only where R2 (a) fails, where the DEM does not read the
  runway (the KMSO class). There the constrained fit still follows the old
  gullies and is 2.50 m under the TDZE. TDZE soft points would move the
  fallback by 1.38 m, to the correct (convex) sign.

## 5. Recommendation and options (owner)

1. **US-only TDZE, Post 1.0 (recommended).**
   - Bundle a trimmed NASR runway-end table: 78 KB gzipped, refreshed per
     AIRAC.
   - Use it in two places:
     - (a) As soft points in the R1 fallback, the runway whose DEM fails
       R2 (a).
     - (b) As the R2 (c) contradiction test: the trend's TDZ max vs TDZE
       beyond a DEM-class tolerance, such as 0.5 m on lidar. §4.2 shows
       0.65 m is the worst on lidar today (KATL 28), so the bar needs a
       census first.
   - Cost: a new data source and refresh scope, a NASR↔apt.dat end join
     (designators; displaced thresholds), and the KASE-class infeasibility
     rule.
   - Gain on today's census: only KMSO-class runways move (1 of 28 in the
     lkmso census). The lidar runways are already within 0.5 m of TDZE
     once (b) is a constrained fit.
2. **Worldwide.** Do not pursue. TDZE exists only for precision runways,
   only in per-state AIP PDFs/HTML, under per-state terms, and no open
   dataset carries it. CIFP thresholds (already pinned) are the global
   ceiling.
3. **Don't pursue at all.** Defensible too. With R2 (b) as the constrained
   fit, the measured benefit is one runway class (DEM older than the
   airport, US only). That class can also be handled without new data by
   the RULINGS 2026-11-06a (2) "built up as FILL" reading, e.g. the chord,
   or the chord raised to field.

## 6. Unverified sources and open items

- **ARINC 424.** No field-level spec was read. The statement that ARINC 424
  has no TDZE rests on the Navigraph DFD `tbl_runways` column list and the
  X-Plane `RWY:` grammar, not on the ARINC 424 document.
- **ICAO / AIPs.**
  - The Doc 10066 accuracy figures (0.25 m PA / 0.5 m NPA) are from a
    EUROCONTROL comparison document, not the ICAO text.
  - The AD 2.12 column wording comes from search snippets of eAIP NL
    (EHTW) and the Bornholm AIP. The eAIP NL page refused fetch (403).
- **Licences.**
  - The NASR public-domain status was not re-read on the FAA page this
    round.
  - UK eAIP terms: not found. EAD Basic terms: from EUROCONTROL's general
    site terms, not an AIP-specific licence.
- **OurAirports.** The fill rate of `le_/he_elevation_ft` outside the US was
  NOT MEASURED. It needs the 4.09 MB `runways.csv` (download not taken
  without an owner yes).
- **KASE DEM class** was not checked (pickle `frames/lpadshape`).
- **Production cost.** The engine-solve cost of TDZE rows was NOT MEASURED;
  it needs an engine change (§3).
- **Unrelated doc bug.** `src/auto_patch_v2/airport/cifp.py:9` calls the
  second `RWY:` field "magnetic bearing". It is the runway GRADIENT
  (Navigraph DFD `runway_gradient`; KMSO `+0147` = 0.147 %, as the lkmso
  spec reads it). Not fixed here (read-only scout).

## 7. Reproduce

- Captures (from `Ortho4XP/`):

  ```
  venv/bin/python tools/v2_solve_replay.py --capture KMSO --out <dir>/KMSO.pkl
  ```

  The same for KTEX.
- NASR:
  `https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip`
  (`APT_BASE.csv`, `APT_RWY_END.csv`).
- Arm script (reconstruct from §4.1):
  - Per runway, the `_chords` pins and trend.
  - OSQP over x = z − chord at 10 m stations. Objective: Σ (Δ²x / b_K)²,
    plus 100 Σ ((a·x − d) / 0.05)² over the soft points.
  - Rows:
    - pins (eq)
    - |Δz| ≤ g·h (g = 0.8 % in the end zones)
    - |Δ²z| ≤ h² / (K·100)
    - Δ²z = 0 in the end zones
    - TDZ ≤ TDZE + 0.05
    - everything ≤ field + 0.05
  - The TDZE station is chosen by coordinate search over a 50 m grid.
  - Arm F swaps the TDZE rows for soft points on the trend at every
    station.

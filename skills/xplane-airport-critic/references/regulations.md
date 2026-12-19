# Airport regulations quick reference (for grading X-Plane sceneries)

Verified 2026-12-11 against primary texts unless marked `[unverified]`:
- **FAA AC 150/5340-1M Chg 1** *Standards for Airport Markings* (base 5/10/2019, Chg 1 12/23/2020; current, no -1N).
- **FAA AC 150/5340-18H** *Standards for Airport Sign Systems* (9/30/2024; replaces -18G).
- **FAA AC 150/5340-30J** *Design and Installation Details for Airport Visual Aids* (2/12/2018; current).
- **FAA AC 150/5300-13B Chg 1** *Airport Design* (8/16/2024, errata 2025-04-03).
- **ICAO Annex 14 Vol I, 9th ed. (July 2022) incl. Amdt 18** (read from the BAZL consolidated copy).

Conventions: FAA values are standards for federally funded / Part 139 airports. Grade a **US airport against
the FAA column**, everything else against **ICAO**. "shall" = Standard, "should" = Recommendation.
1 ft = 0.3048 m. apt.dat does not carry the design parameters (RDC, code number, approach minima): the
scripts INFER them (RDC from runway width, code number from runway length) and say so in each finding.

## 1. Runway markings

Which markings are required (FAA 5340-1M Table 2-1; ICAO §5.2):

| Marking | Visual | Non-precision (NPA) | Precision (PA) |
|---|---|---|---|
| Designator | req (ICAO §5.2.2.1) | req | req |
| Centerline | req (ICAO §5.2.3.1) | req | req |
| Threshold | FAA: only if serving AAC C/D or international; ICAO: shall on paved (§5.2.4.1) | req | req |
| Aiming point | FAA: if >= 4,200 ft (1,280 m) and C/D | FAA: if >= 4,200 ft instrument; ICAO §5.2.5.1 | req |
| Touchdown zone | - | ICAO Rec. §5.2.6.2 | req (FAA; ICAO §5.2.6.1) |
| Side stripe | when full width not usable | same | req |

| Item | FAA (5340-1M) | ICAO (Annex 14) |
|---|---|---|
| Colours | runway white; taxiway, holding, blast-pad chevrons yellow (§2.10) | runway white (§5.2.1.4); taxiway / stand yellow (§5.2.1.5) |
| Centerline stripe | 120 ft (36.5 m) stripe + 80 ft (24.3 m) gap (§2.4.5) | stripe+gap 50-75 m; stripe >= max(gap, 30 m) (§5.2.3.3) |
| Centerline width | PA 36 in (0.9 m); NPA 18 in (0.45 m); visual 12 in (0.3 m) | 0.9 m CAT II/III; 0.45 m NPA code 3/4 & CAT I; 0.3 m otherwise (§5.2.3.4) |
| Threshold stripes start | 20 ft (6 m) from threshold (§2.5) | 6 m (§5.2.4.3) |
| Threshold stripe size | 150 x 5.75 ft (45.7 x 1.75 m); centre gap doubled | >= 30 x ~1.8 m (§5.2.4.5) |
| Stripe count by width | 60 ft=4, 75 ft=6, 100 ft=8, 150 ft=12, 200 ft=16 (Table 2-2) | 18 m=4, 23 m=6, 30 m=8, 45 m=12, 60 m=16 (§5.2.4.4) |
| Designator digits | 60 ft (18.3 m) tall (§2.3) | >= 9 m [unverified] |
| Aiming point start | 1,020 ft (311 m) from threshold (§2.6.3) | by LDA (Table 5-1): <800 m 150 m; 800-1200 250 m; 1200-2400 300 m; >=2400 400 m |
| Aiming point bar | 150 ft (45.7 m) long if >= 4,200 ft, else 100 ft; width 30 ft (9.1 m) on 150 ft runways (§2.6.5) | 45-60 m long (LDA >= 1,200 m); 6-10 m wide |
| TDZ marks | pairs 3-2-2-1-1 bars at 500 ft (152 m) steps; bars 75 x 6 ft (§2.7) | pairs every 150 m; pairs by LDA: <900 m 1, ..., >=2400 m 6 (§5.2.6.3-4) |
| Side stripe | >= 36 in (0.9 m) on runways >= 100 ft (§2.8) | >= 0.9 m on runways >= 30 m (§5.2.7.5) |
| Displaced threshold | 10 ft (3.1 m) white bar; white arrows in displaced area; yellow chevrons on blast pad (§2.9-2.10) | >= 1.8 m stripe; arrows (§5.2.4.7-8) |

apt.dat: per end the row-100 markings code (1 visual, 2 NPA, 3 PA, 4/5 UK, 6/7 EASA); X-Plane paints them
procedurally. Compare the code with the approaches (CIFP `APPCH` I = ILS, R/L/V/N/P = non-precision).

## 2. Taxiway markings and holding positions

| Item | FAA (5340-1M) | ICAO |
|---|---|---|
| Taxiway CL width | 6 in (15 cm); 12 in for enhanced / low-vis (§4.2.5) | >= 15 cm continuous (§5.2.8.10) |
| Enhanced CL | 150 ft (45.7 m) before a Pattern A hold (§4.3.4) | up to 47 m before Pattern A (§5.2.8.5) |
| Taxiway edge | continuous = 2 x 6 in lines 6 in apart, never cross; dashed = same in 15 ft dashes / 25 ft gaps, pavement usable beyond (§4.4.5) | [not checked] |
| Runway hold (Pattern A) | 2 solid + 2 dashed yellow lines, 12 in each, **solid side faces the taxiway (hold side), dashed side the runway** (§3.3.4) | Pattern A (Fig 5-6) |
| ILS / POFZ hold (Pattern B) | "ladder": two 2 ft lines 4 ft apart with bars every 10 ft (§3.4.4.1) | Pattern B (§5.2.10.3) |
| Surface-painted holding sign | red with white inscription, holding side, on taxiways that lead to a runway (§4.5) | mandatory instruction marking (§5.2.16) |

**Runway CL to holding position.** FAA AC 150/5300-13B App G (visual / >=1 mi / >=3/4 mi / <3/4 mi):

| RDC | Visual | >= 1 mi | >= 3/4 mi | < 3/4 mi |
|---|---|---|---|---|
| A/B-I small (G-1) | 125 ft (38 m) | 125 | 125 | 175 ft (53 m) |
| A/B-I, A/B-II (G-2/G-4) | 200 ft (61 m) | 200 | 200 | 250 ft (76 m) |
| C/D/E-III, -IV (G-9/G-10) | 250 ft (76 m) | 250 | 250 | 250 |
| C/D/E-V (G-11) | 250 ft (76 m) | 250 | 250 | 280 ft (85 m) |
| C/D/E-VI (G-12) | 280 ft (85 m) | 280 | 280 | 280 |

FAA note 8 (larger RDCs): add 1 ft per 100 ft of airport elevation above sea level.

ICAO Annex 14 Table 3-2 (code number 1 / 2 / 3 / 4): non-instrument 30 / 40 / 55 / 75 m; non-precision
40 / 40 / 75 / 75 m; CAT I 60 / 60 / 90 / 90 m; CAT II/III - / - / 90 / 90 m; take-off 30 / 40 / 55 / 75 m.
Note: code 4 with a wide inner approach edge may need ~100 m; subtract 5 m per metre the hold sits below the threshold.

apt.dat: hold lines are row-120 (or pavement-edge) segments with line code 4/54 (runway hold) and 6/56 (ILS
hold). Measure perpendicular distance to the runway centreline (row-100 ends). The solid lines must face
the taxiway; X-Plane draws the pattern relative to node order [unverified: check visually].

## 3. Signs

FAA AC 150/5340-18H Table 1-1 / 2-1 (offset = usable pavement edge to near side of sign):

| Size | Legend | Max height | Offset |
|---|---|---|---|
| 1 | 12 in (30 cm) | 30 in (76 cm) | 10-20 ft (3-6 m) |
| 2 | 15 in (38 cm) | 36 in (91 cm) | 20-35 ft (6-10.5 m) |
| 3 | 18 in (46 cm) | 42 in (107 cm) | 35-60 ft (10.5-18 m) |
| 4 (distance remaining) | 40 in | 60 in | 50-75 ft (15-22.5 m) from runway edge |
| 5 (distance remaining) | 25 in | 42 in | 20-35 ft (6-10.5 m) from runway edge |

- Holding position signs: collocated with the Pattern A marking, sign face abeam the line, up to 10 ft (3 m)
  farther from the runway (§1.14.6); **left side** of the holding position (§1.5); both sides when the
  pavement is > 150 ft wide, the line is not straight, or a turn hides the left sign.
- Max distance taxiway CL to sign array centre: lighted location/direction 150 ft (45.7 m); lighted
  mandatory 125 ft (38 m); unlighted 60 ft (18.3 m) (§1.14.5).
- Consecutive signs >= 50 ft (15.2 m) apart (§1.14.7). Distance-remaining signs every 1,000 ft (§2.3).
- Location sign: black with yellow inscription + border; direction: yellow with black; mandatory: red with white.

ICAO Annex 14 Table 5-5: code 1/2 signs 5-11 m from taxiway edge, 3-10 m from runway edge; code 3/4 signs
11-21 m from taxiway edge, 8-15 m from runway edge. Information signs on the **left** where practicable
(§5.4.3.14); runway-holding position signs on **each side** of the hold marking (§5.4.2.9/.11). Red only
on mandatory instruction signs (§5.4.1.5).

apt.dat row 20: lat lon heading 0 size text; `{@R}` mandatory, `{@Y}` direction, `{@L}` location, `{@B}`
distance remaining.

## 4. Lighting

| Item | FAA AC 150/5340-30J | ICAO Annex 14 §5.3 |
|---|---|---|
| Runway edge: lateral | 2-10 ft (0.6-3 m) outside the edge (§2.3.1.2) | <= 3 m outside (§5.3.9.4) |
| Runway edge: spacing | <= 200 ft (61 m); last 2,000 ft (610 m) yellow on instrument runways | <= 60 m instrument, <= 100 m non-instrument (§5.3.9.6) |
| Threshold lights | 2-10 ft before threshold, 2 groups (§2.3.2.2) | <= 3 m outside the end (§5.3.10.4) |
| Runway CL lights | 50 ft (15 m); last 3,000 ft alternating red/white, last 1,000 ft red (§3.3.1) | ~15 m; same colour coding (§5.3.12) |
| TDZ lights | 3-light bars every 100 ft (30 m) to 3,000 ft (§3.3.2) | barrettes every 30 or 60 m to 900 m (§5.3.13) |
| Taxiway CL lights | straight 100 ft (30 m), 50 ft (15 m) below RVR 1,200 ft; tighter on curves (Table 4-1); green, alternating green/yellow on lead-offs (§4.3.2) | <= 30 m straight; <= 15 m curves (§5.3.17) |
| Taxiway edge lights | 2-10 ft outside edge; <= 200 ft (61 m) straight; blue (§2.5.3) | <= 60 m straight; blue (§5.3.18) |
| Runway guard lights (elevated) | each side at the hold line, 10-17 ft (3-5 m) from the taxiway edge (§4.4.5) | config A (§5.3.23) |
| Runway guard lights (in-pavement) / stop bar | 2 ft (0.6 m) on the holding side of the hold line, ~10 ft (3 m) spacing (§4.4.3, §4.5.2) | yellow / red every 3 m (§5.3.20, §5.3.23.9) |
| PAPI | **left side** (right only if impractical); inboard unit >= 50 ft (15 m) from the edge; units 20-30 ft (6-9 m) apart; D1 = TCH x cot(angle), e.g. 909 ft (277 m) for TCH 45 ft at 3 deg; 3 deg standard (§7.5.4) | 4 units (APAPI 2), left side; inner unit 15 m +/- 1 m from edge; 9 m spacing (§5.3.5.24-25) |

apt.dat: row 100 edge lights (0/2), CL lights (0/1), per-end approach lights, TDZ lights, REIL; row-120 node
light codes 101 green CL, 102 blue edge, 103/104 amber hold, 105 green/amber lead-off, 106 red boundary;
row 21 types 2/3 PAPI-4L/4R, 7/8 APAPI, 6 wig-wag. The row-21 point is treated as the **array centre**
(inner unit ~13.5 m inboard of it) [unverified X-Plane convention].

## 5. Safety areas

FAA AC 150/5300-13B App G (visual / >= 3/4 mi column):

| RDC | RSA width | RSA beyond end | ROFA width | ROFA beyond end |
|---|---|---|---|---|
| A/B-I small | 120 ft (37 m) | 240 ft (73 m) | 250 ft (76 m) | 240 ft |
| A/B-II | 150 ft (46 m) | 300 ft (91 m) | 500 ft (152 m) | 300 ft |
| C/D/E-III..VI | 500 ft (152 m) | 1,000 ft (305 m) | 800 ft (244 m) | 1,000 ft |

RSA: only fixed-by-function frangible objects (>3 in above grade must break at <= 3 in) (§3.10). ROFA: no
parked aircraft or vehicles; only fixed-by-function NAVAIDs (§3.12).

ICAO: runway strip extends 60 m beyond the end (code 2-4); strip half-width 140 m (code 3/4 instrument), 70 m
(code 1/2 instrument), 75/55/40/30 m non-instrument (§3.4); graded portion half-width 75 m (code 3/4) / 40 m
[unverified]; RESA >= 90 m beyond the strip (Rec. 240 m code 3/4) (§3.5).

FAA taxiway (Table 4-1, ADG I..VI): TOFA width 89 / 124 / 171 / 243 / 285 / 335 ft; taxiway CL to object
44.5 / 62 / 85.5 / 121.5 / 142.5 / 167.5 ft; taxilane CL to object 39.5 / 55 / 79 / 112 / 135 / 161 ft.

## 6. Stands and separations

| Code / ADG | ICAO wingspan | FAA ADG wingspan | ICAO stand clearance (§3.13.7) | FAA parking clearance |
|---|---|---|---|---|
| A / I | < 15 m | < 49 ft | 3 m | 10 ft (3 m) |
| B / II | 15-24 m | 49-79 ft | 3 m | 10 ft |
| C / III | 24-36 m | 79-118 ft | 4.5 m | 25 ft (7.6 m) |
| D / IV | 36-52 m | 118-171 ft | 7.5 m | 25 ft |
| E / V | 52-65 m | 171-214 ft | 7.5 m | 25 ft |
| F / VI | 65-80 m | 214-262 ft | 7.5 m | 25 ft |

ICAO Table 3-1: taxiway CL to object (A..F) 15.5 / 20 / 26 / 37 / 43.5 / 51 m; stand taxilane CL to object
12 / 16.5 / 22.5 / 33.5 / 40 / 47.5 m; taxiway CL to taxiway CL 23 / 32 / 44 / 63 / 76 / 91 m.

apt.dat: row 1301 width class (A-F) sets the wingspan of each row-1300 stand.

## 7. Gradients [unverified: from memory, not re-read]

| Item | FAA (AC 150/5300-13B) | ICAO (Annex 14 §3.1, §3.9, §3.13) |
|---|---|---|
| Runway longitudinal | max 1.5% (AAC C/D/E), 2.0% (A/B) | code 4: 1.25% (0.8% first/last quarter on precision runways); code 3: 1.5%; code 1/2: 2% |
| Runway transverse | 1.0-1.5% (C/D/E), 1.0-2.0% (A/B) | 1.5% code letter C-F, 2% A/B |
| Taxiway longitudinal | <= 1.5% (C/D/E), <= 2.0% (A/B) | 1.5% code letter C-F, 3% A/B |
| Apron | 0.5-1.0% (C/D/E); <= 2% (A/B) | stands <= 1% |

The scripts flag only what a pilot would notice: >= 3% (minor) / >= 6% (major) on pavement, 0.5 m steps.

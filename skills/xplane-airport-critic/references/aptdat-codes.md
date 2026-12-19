# X-Plane apt.dat 1200 quick reference

Source: developer.x-plane.com "apt.dat 12.00 file format specification" (rev. 20 Dec 2023) and the
X-Plane/xptools sources (`AptDefs.h`, `WED_Enums.h`) for enums the page omits. Decimal degrees, true
headings, metres unless stated.

## Airport and runways
- `1` land airport / `16` seaplane base / `17` heliport: `elev_ft 0 0 ICAO name`.
- `100` runway: width_m, surface, shoulder, smoothness, centreline lights (0/1), edge lights (0 none,
  2 MIRL), auto distance-remaining signs (0/1); then per end: designator, lat, lon, displaced threshold m,
  blast pad m, markings, approach lights, TDZ lights (0/1), REIL (0/1/2).
- Markings: 0 none, 1 visual, 2 non-precision, 3 precision, 4 UK NP, 5 UK P, 6 EASA NP, 7 EASA P.
- Approach lights: 0 none, 1 ALSF-I, 2 ALSF-II, 3 Calvert, 4 Calvert CAT II/III, 5 SSALR, 6 SSALF, 7 SALS,
  8 MALSR, 9 MALSF, 10 MALS, 11 ODALS, 12 RAIL.
- Surface: 1 asphalt, 2 concrete, 3 grass, 4 dirt, 5 gravel, 12 lakebed, 13 water, 14 snow, 15 transparent;
  XP12 shades 20-38 asphalts, 50-57 concretes.
- `101` water runway; `102` helipad: name lat lon heading length width surface ...

## Pavement, lines, boundary
- `110` pavement: surface smoothness texture_heading name — rings follow, outer first then holes.
- `120` linear feature: name.  `130` airport boundary: name.
- Nodes: `111` plain, `112` bezier (+ctl lat lon), `113`/`114` close loop, `115`/`116` end string;
  `lat lon [ctl_lat ctl_lon] [line] [light]`. A node's codes apply to the segment that FOLLOWS it.

| Line | Meaning |
|---|---|
| 1 | taxiway centreline (solid yellow) |
| 2 | broken yellow (misc boundary) |
| 3 | taxiway edge (double solid yellow) |
| 4 | **runway hold** (2 solid + 2 broken, Pattern A) |
| 5 | other hold (Pattern C) |
| 6 | **ILS hold** (Pattern B ladder) |
| 7 | ILS critical-area centreline (solid with broken each side) |
| 8 / 9 | wide broken single / double (dashed edge) |
| 20 / 21 / 22 | white solid / chequerboard / broken (roads) |
| 51-59 | 1-9 with black border |

| Light | Meaning |
|---|---|
| 101 | taxiway centreline, green, bidirectional |
| 102 | taxiway edge, blue |
| 103 | hold short, amber in-pavement, to the right of the string |
| 104 | hold short, flashing amber (in-pavement RGL) |
| 105 | lead-on/off, alternating green/amber |
| 106 | boundary, red |
| 107 / 108 | green / green-amber unidirectional [spec only] |

## Points
- `14` viewpoint; `15` legacy start; `18` beacon (type 1 civil land ... 4 military); `19` windsock (lit 0/1).
- `20` sign: `lat lon heading 0 size text`; size 1-3 taxiway, 4/5 distance remaining. Text: `{@Y}`
  direction (yellow), `{@R}` mandatory (red), `{@L}` location (black/yellow), `{@B}` distance remaining,
  `{@@}` back side, arrows `{^l}` `{^r}` `{^u}` ..., `_` space, `|` divider. Example `{@L}A1{@R}31R-13L`.
- `21` lighting object: `lat lon type heading glideslope runway`; type 1 VASI, 2 PAPI-4L, 3 PAPI-4R,
  4 shuttle PAPI, 5 tri-colour VASI, 6 runway guard (wig-wag), 7 APAPI-L, 8 APAPI-R.

## Parking, jetways, trucks
- `1300` start location: `lat lon heading gate|hangar|misc|tie_down equipment name`; equipment
  `heavy|jets|turboprops|props|helos|fighters` or `all`.
- `1301`: width class A-F, operation `none|general_aviation|airline|cargo|military`, airline codes.
- `1302` metadata `key value`: icao_code, faa_code, iata_code, datum_lat, datum_lon, region_code, country,
  city, transition_alt, transition_level, ...
- `1500` jetway: lat lon tunnel_heading style size - tunnel_length cabin_heading.
- `1400` truck parking (baggage_loader, baggage_train, crew_car, fuel_jets, pushback, gpu ...), `1401` truck
  destination.

## ATC taxi network
- `1200` header; `1201` node `lat lon dest|init|both|junc id name`; `1202` edge `a b twoway|oneway
  runway|taxiway_A..F name`; `1204` active zone on the previous edge `arrival|departure|ils RWY,RWY`;
  `1206` ground-vehicle edge.
- A hold line (type 4) should be crossed by a 1202 edge carrying a `departure`/`arrival` 1204 zone; a type-6
  line by an `ils` zone.

## DSF overlay (what the airport pack places)
- Objects (`.obj` OBJ8), autogen points (`.agp`: pieces placed from one anchor), facades (`.fac`),
  draped polygons (`.pol`: pavement and decals), lines (`.lin`: painted lines), strings (`.str`:
  light strings), forests (`.for`). Library paths (`lib/...`) resolve through every `library.txt`.

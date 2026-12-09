# YBBN (#2396): what is different about this bridge-over-road, and what general rule would absorb it — 2026-12-09

Scout lybbnwhy, read-only. Code read at `claude/beta12-int` f487b998a (worktree `lcutdeck`, HEAD
verified f487b998a; paths below under `Ortho4XP/src/auto_patch_v2/` unless noted). No build, no
replay. Evidence: pristine DSFs dumped with `Utils/mac/DSFTool --dsf2text` from the `.anchor_bak`
files (lbuild12 frames for YBBN/KATL/CYYZ; the owner's installed packs for LGAV, KBNA, EGLL, KDEN,
KLAX, KPHX, EDDF), the lbuild12 provenance files, and lane lybbnf's evidence
`/Users/noah/XPTerrainBuilderData/.harness/frames/lybbnf/lybbnf_YBBN_evidence/` (new_gate.log,
new_replay.log). Specs: `docs/specs/ybbn-trench-review-20261208.md`, `-20261209.md`; RULINGS
2026-12-08v/x/y, 2026-12-09f, 2026-10-27c, 2026-11-16y.

## 0. Short answer

It is not one bridge over a road. It is a 239 m CUT-AND-COVER LID: four hard-deck slabs laid end to
end ALONG the road (not across it), louvred roofs over the three gaps between them, and the airport's
pavement drawn over the whole lid — slabs and gaps alike. Every ordinary path asks one of three
questions this lid answers "no" to: (a) does pavement run ACROSS the deck with the road open on the
other two sides (it is ringed by pavement on all four); (b) does the pack state the cut — walls,
floor, portal (it states none); (c) is the deck authored high over its zero like a bridge (1.5–2.5 m,
under the 4.2 m overpass bar). On top of that the pack authored the lid with absolute-height
(`OBJECT_MSL`) rows built around their origin — the only deck/tunnel structure among ten surveyed
packs written that way — so the object stage's ordinary seating never sees them. The three misses
left after round 3 are NOT the lid's uniqueness, though; two are general gaps the lid exposed (an
end line picked on a wall top; a roof that rests on the ledge like its slabs but is judged without
the slabs' rest band) and one is unlocated.

## 1. The comparison table

"Kind" = pristine DSF row type (`.anchor_bak` dump). "Gates" = what judges it at integration.

| case (where) | who authors the deck | row kind / origin-built | roof / gaps | plates | road under (OSM) | code path | gates that read it |
|---|---|---|---|---|---|---|---|
| **YBBN lid** (Airport Dr tunnel, taxiways Y/Z + perimeter road) | pack: `YBBN_Tunnel_001a` (4 hard-deck slabs), `002a` roof, 8 barriers | **`OBJECT_MSL`, all 10 rows origin-built** (the pack's only MSL rows: 10 of 13,666) | louvred roof over 3 gaps 27–36 m; pavement draped over gaps | 4 in series (13 / 61.5 / 61.5 / 13 m along the road) | `-883` unclassified tunnel, `-881` service tunnel, 239 m covered; perimeter service roads `-1`/`-2340` on the end slabs | `planar/pack_deck_trench` → `floor_decks._trench_decks` (DECK_TRENCH) → `constraints/edge_deck` → `airport/trench_bands` + `airport/trench_rows` (outside the unit loop) | drawn gate `deck_trench` row (`tools/drawn_deck_trench.py` T1/T2/T3/T5/P2), roads (`drawn_site_roads`), verify `deck_end_flush` |
| KBNA taxiway-L bridge | pack hard deck | `OBJECT` (KBNA's 36 bridge-named MSL rows are lights/markings: `elevated_edge_twy_B`, `elevated_rwy_thr_RR`, `inset_centerline_twy_GG`) | none | 2 pieces of one object | dual carriageway, mapped | `planar/deck_bridge` (class-A witness) + `deck_bores` (engine digs) → unit loop | drawn gate site rows, `deck_end_flush` |
| KIAH taxiway bridges | pack hard deck | `OBJECT` (not dumped here; inferred: KIAH pack not surveyed) | none | 1 each | trunk / primary under aeroway `bridge=yes` ways -41/-414 | `deck_bridge` + `deck_bores` (`planar/deck_bores.py` doc) | as KBNA |
| KPHX Sky Harbor Blvd | **engine** (generated deck; the pack's "faked cut" pit objects are hidden) | engine writes `OBJECT_MSL` at the solved zero (`airport/generated_pack.py:16,133`) — never a pack row | none | 1 per taxi route | `-3936` `building_passage`, 65 m covered | `planar/deck_generated` + `deck_gen_cover` + `deck_airside` (stage-1 withholds the deck) + `constraints/deck_floor_follow` (floor follows the solved deck) | `deck_end_flush`, drawn gate |
| LGAV `Trench_00` | pack hard deck in the same frame as the pack's cut SHELL | `OBJECT` (LGAV's 35 MSL rows: none bridge/tunnel/deck-named) | the shell is the tunnel (walls + roof) | 2 pieces 1.6 km apart | motorway in the pack's shell | `planar/floor_decks` (SHELL) → `edge_deck._floor_deck_rows` → `airport/cut_deck_seat` | drawn gate object-floor rows |
| CYYZ `Tx_A` | pack: two 8 m walls only, apron + service road drawn between | `OBJECT` (CYYZ's 168 MSL rows are cars/vehicles) | **no roof, no deck** | 0 | mapped tunnel ending at a wall notch | `airport/walled_trench` (cut to the pack's walls; floor from wall feet) | drawn gate (provenance `why: object_floor` for `..._Tx_A.obj`) |
| EGLL `Tunnel/2.obj`, `10.obj` | pack tunnel/portal objects (walls + roof as one) | `OBJECT` (EGLL: 0 MSL rows) | object's own | — | mapped tunnel | `object_floor` (written whole at its zero, `floor_decks.py:78-80`), `trench_objects` (wing-wall feet) | drawn gate object-floor rows |
| KATL I-285 under 10/28 + service-road bridge | pack portal frames (walls 0..20 m + roof) and a 312 m curved road deck | `OBJECT` (KATL: 0 MSL rows) | roof of the portal | 1 | motorway in a lidar cut | `airport/cut_portal` + `airport/cut_bridge` | drawn gate; provenance `lifted_feet` / `frame_rider` |
| KORD / KRDU multi-bridge frames | pack walled multi-bridge frame, HIDDEN; engine decks take over | engine `OBJECT_MSL` | — | ≥2 bridges apart along one trench | mapped tunnel/roads | `planar/deck_takeover` → `deck_generated` | as generated |
| KLAX `Road_Bridge` (service road over Sepulveda) | pack hard deck carrying a ROAD | `OBJECT` (KLAX's 91 bridge-named MSL rows are `Misc/Bridge_Light.obj`) | none | 1 | Sepulveda (mapped) | `planar/overpass_deck` (road deck, seated on the road beneath) | drawn gate |
| KDEN upper decks | pack | `OBJECT` (0 bridge/deck MSL rows of 126 MSL) | — | — | mapped bridges + train trench | `overpass_deck`, `cut_portal` | drawn gate |

Provenance cross-check (lbuild12 written packs, `why` of every `msl_seats` row): `object_floor_frame`
appears ONLY at YBBN (10 rows); KATL / CYYZ / HECA / EGPB / KTEX use `group`, `object_floor`,
`lifted_feet`, `frame_rider`, `geometry_feet`.

Not surveyed (not in reach without a replay): KIAH, EDDF and LFPG row kinds for their specific deck
rows (EDDF tile `+50+008` has 0 MSL rows overall, so its decks are `OBJECT`).

## 2. What specifically makes YBBN different (each with code and evidence)

**F1 — The airport's pavement surrounds every slab, so the bridge witness says "nothing passes
under".** The class-A witness (owner 10-27c) needs two separate pavement contacts FACING each other
across the deck; "a ring wholly surrounded by pavement (nothing passes under it) [is] not"
(`airport/airside_deck_seat.py:228-233`, code `:254-257`). At YBBN the pack drapes taxiway pavement
over the gaps (`dsf:pol3223`/`pol3226`, RULINGS 12-08v), so each slab is ringed. The assumption "ringed ⇒
nothing under" is false here: two mapped tunnel ways run under every slab. Every ordinary pack-deck
path is gated on this witness: `planar/deck_bridge` (via `facing_contacts`), `floor_decks`
(`floor_decks.py:98-103`). Hence the special `pack_deck_trench` witness (two or more slabs a mapped
bore runs through, `planar/pack_deck_trench.py:14-22`).

**F2 — It is a tunnel by the generated-deck law.** Covered length 239 m against `[deck_gen]
max_cover_m = 100` (`law/structures.toml:1833`: "a road covered longer than this is a tunnel"), and
"the pack always wins" (`planar/deck_pack_cover.py` (a) hard deck). So the KPHX-style generated deck
cannot take it either.

**F3 — The pack states no cut.** No walls, no floor, no portal: `002a` has "no floor and no wall
that reaches one" (12-08 spec §1.1). Every other pack case either states the cut (LGAV shell,
CYYZ walls, EGLL tunnel, KATL portals) or is a bridge whose cut the engine bores across a road open
on two sides (KBNA, KIAH). And the slabs are authored only 1.5-2.5 m over their zero, under
`[bridge] clearance_minimum_m` 4.2, so the road-overpass witness refuses too
(`planar/overpass_deck.py:33-37`). The engine has to invent the floor: `pack_deck_trench.py:409-416`
sizes it once, at planar time, from the LOWEST end-line DEM ground less slab less 5.0 m.

**F4 — Absolute-height rows built around their origin, and the deck inherits the roof's guard.**
The ten frame rows are the pack's only `OBJECT_MSL` rows. The Q54 guard is per ORIGIN SET, keyed
on position + heading only (`airport/obj8.py:1354`, `airport/msl_feet.py:182-184`); a set is
guarded if any member reaches more than `split_tol_m` 0.3 m (`law/structures.toml:1049`) below the
origin with the origin inside its plan (`msl_feet.py:156-179`). `001a` alone (y 0.49..2.47) would
NOT be guarded — it would be read at a +0.49 m lift and partitioned like any row — but it shares the
origin with `002a`, whose slats/kerbs reach y −1.17, so both become `origin_built`
(`msl_feet.py:164-166`); the barriers (y −0.47) are guarded on their own. The partition then skips
all ten (`airport/pack_partition.py:749-755`), so no rebake unit holds them, which is why the
round-2 band cut (unit loop only) never ran and round 3 had to add a second writer
(`airport/trench_rows.py`, 189 lines). Note the partition already exempts DECK FAMILY resources
from its other drop (multi-anchor, `pack_partition.py:770-777`) but not from this one.

**F5 — Two of the four slabs carry a SERVICE ROAD, and their end lines sit on the trench's own wall
tops.** Plates 1 and 4 carry the perimeter roads `-1`/`-2340` (family `road`). End-line stations
seat on "the nearest map vertex OFF the cut", where off-the-cut means ANY incident face is not a
structure (`constraints/deck_lines.py:142-144`). A vertex shared by the trench wall
(`retaining_wall`, `structure = true`, `law/precedence.toml:88`) and the road face qualifies. In
lybbnf's replay every station of the relaxed clearance rows is exactly such a vertex: plate 4 SE
`v9558`/`v15933`/`v15985` roles `retaining_wall, service_road`, solved −0.37..−0.29 against DEM
0.72..0.87 (row violated 2.22 m, `new_replay.log:227-232`); plate 1 SE `v7286`/`v7287`/`v7718` the
same roles, violated 0.14 m (`new_replay.log:364-369`); the pad read names the face
`object_floor_wall:YBBN_Tunnel_001a.obj@deck_trench` (`why.log:82-83`). The north road also
curves out right past plate 4's SE side (ramp fences fan to x −31, 12-08 spec §1.1) and the ramp
toe is placed at the outermost plate's edge (12-08y), so the wall and ramp meet that end line. On a
taxi slab the station vertices are airside and held by the airside solve; on a road slab they
yield to the wall/ramp rows.

**F6 — The floor does not follow the solved deck.** The generated-deck path drops each floor pin to
"the deeper of the planar floor and the deck's underside less the road's clearance" after stage 1
(`constraints/deck_floor_follow.py:20-23`), so clearance holds by construction; a pack hard deck's
floor "is the object's own and stays" (`:25`). YBBN's pack has no floor of its own, but the
trench is treated as if it had: floor fixed from the DEM (F3), defended only by the one-sided 3b
clearance row, which the hard set relaxed at plate 4 (F5).

**F7 — The roof is a separate object that rests where the slabs rest.** `002a`'s slats span the
full 37 m slab width at the slab-underside level (slat bottom 3.11 vs underside 3.10 MSL, 12-08 spec
§1.1), so their ends lie on the 1.6 m ledge between the plate side and the cut. The slabs' T2 is
judged off that rest band (`tools/drawn_deck_trench.py:612-640`, spec P4); the roof's T2 is not
— it counts every roof vertex inside the plates' convex hull (gaps included) with the ground over
it (`drawn_deck_trench.py:684-691`, `_through` 694-718). No other case has a roof that is a
separate object riding a deck.

## 3. The three remaining misses, mapped to a general refinement

| miss (lybbnf `new_gate.log`) | cause (F#) | general rule refinement (no airport code) | expected effect | confidence |
|---|---|---|---|---|
| Plate 4 underside 3.99 m vs bar 4.7 (`T2 plate 4/4`), clearance row relaxed | F5 (+ F6) | **R1.** End-line stations of a floor deck seat on vertices NONE of whose incident faces is a structure face (strict "off the cut"); fall back to today's any-face rule only where no such vertex lies within `2 × abutment_sample_step_m` (`deck_lines.floor_end_lines`, `:142-144`). Backstop **R2**: a floor the pack does not state follows the solved deck the way `deck_floor_follow` does for generated decks (floor = min(planar floor, solved underside − clearance)), instead of a one-sided row the hard set may relax. | R1: plate 4 SE line seats on road ground (DEM ~0.8 → clearance ~4.8–4.9; the floor was sized for 0.819) and plate 1 SE's 0.14 m relax goes; R2: clearance ≥ 5.0 − slack by construction, floor ~0.7 m deeper, each ramp ~14 m longer at 5 %. | R1 cause: measured (row inputs). R1 effect: NOT measured. R2: reasoned. |
| Roof ground-over +1.64 at 175 vertices (`T2 roof dsf:obj13665`) | F7 | **R3.** A roof member riding a deck rests where its deck rests: the T2 roof read takes the plates' rest band (vertices within `wall_gap_m + wall_face_max_thickness_m` of the end-line sides are judged "never over the top", not "never over the underside"), and is restricted to roof vertices over a plate or over the cut — never the ledge in the gaps. Gate change in `tools/drawn_deck_trench._t2`. | removes the FAIL if the 175 vertices are slat/kerb ends on the ledge. | HYPOTHESIS: the vertices were not located (needs their coordinates from one `--plan` gate run on the lybbnf products). If they lie over the cut, it is a real seat defect, not an instrument one. |
| Plate 3 SE +0.24 at 2 of 13 stations (pavement bar 0.05) | unlocated; likely F1's gap pavement | **R4 (candidate).** Where an end line's station meets the gap's cover pavement (12-08y: "the roof's cover, never airside"), the cover face's edge vertices within the rest band are held flush to the plate's end line (`deck_end_flush` rows extended to them), or T3 stops one weld short of a cover face. | would remove it only if the two stations are corner stations on the gap cover. | NOT VERIFIED. The 12-09 spec already flagged one station at 0.767 (+0.229) "not located". Needs the two stations' coordinates and face roles. |

## 4. Is there a simpler route — the pack's slabs as ordinary bridges?

Two candidates, each costed:

**S1. Ordinary pack-hard-deck-bridge path per slab** (`deck_bridge` + `deck_bores` + unit-loop
seating). Needs two general rules: (i) widen the class-A witness — a ring wholly surrounded by
pavement IS a deck when a mapped tunnel way runs through it, its end lines the sides along the bore
(what `pack_deck_trench.side_stations` does today); (ii) R5: the Q54 guard never covers a HARD-DECK
member — a hard deck is seated by its deck (owner 12-08x (2)), so it is read at its own lift and
joins the units like any deck family row (as `pack_partition.py:770-777` already does for the
multi-anchor drop); riders of its origin set ride it. Cost: this is exactly owner 12-08v **option 2**
("trench only under the four hard plates … the gaps held at grade over a covered bore"), which the
owner declined for option 1 (full trench). The gaps would stay buried and the louvred roof would
sit over unexcavated ground. Not lawful without a new owner ruling.

**S2. Takeover** (KORD/KRDU precedent, `planar/deck_takeover`: hide the pack frame, generate our
decks). Refused by F2 (239 m > 100 m, a tunnel) and it hides the louvred roof the owner asked for
(12-08y (1)). Not viable.

**What is simpler and lawful:** keep the full-length trench (planar half: `pack_deck_trench`,
`deck_trench_runout`, the DECK_TRENCH arm of `floor_decks`, `edge_deck` rows) — that is the owner's
choice and has no ordinary equivalent — but retire the private object-stage writer by R5: once the
deck and roof are unit members, the unit loop's existing `_trench_bands` cut (lybbne's design) seats
them, and `airport/trench_rows.py` (189 lines) plus the `row_seats` exception go. Cost: a consumer
census of every `OBJECT_MSL` origin set that holds a hard deck across the certified packs (Q54's
scope: KBNA and KLAX each carry 1,154 MSL rows, CYYZ 168, KDEN 126, LGAV 35 — none of their
bridge-named MSL rows are decks, but the census must read the hard-deck flag, not names), the latent
defects D2/D3 of the 12-09 spec §2.4 become live on the member path and need their twins, and
YBBN's band seats must be re-shown in replay (P2 parity is 0.051 worst today). It removes none of
the three remaining misses; it is a simplification, best after Beta 12.

## 5. Recommendation (for the master)

1. R1 first (one general change in `constraints/deck_lines.floor_end_lines`; every floor deck
   reads it, so census LGAV's pieces too). Expected to close plate 4 and plate 1's relax; measure in
   the PLAN-form replay of the 12-09 spec §4.
2. Locate the roof's 175 vertices and plate 3's two stations from one `drawn_gate.py YBBN --predict
   … --plan …` run on a fresh lybbnf replay (one replay, machine admission; ~70 s gate + ~170 s
   planar). Then R3 / R4 or a real seat fix, by what they show.
3. R2 only if R1 does not hold plate 4 (it changes floor depth and ramp length: owner-visible).
4. R5 (retire `trench_rows`) as post-Beta-12 cleanup, census first.

## 6. Not verified here

- No build, no replay. Every "expected effect" above is reasoned from code and lybbnf's logs.
- KIAH, LFPG, EDDF deck rows' kinds not dumped individually; EDDF tile has 0 MSL rows overall.
- The installed packs read for LGAV/KBNA/EGLL/KDEN/KLAX/KPHX/EDDF are the owner's current installs'
  `.anchor_bak` (pristine as backed up by the app); their pack versions were not checked against the
  certified builds.
- The roof's 175 vertices and plate 3 SE's two stations were not located (lybbnf scratch is gone:
  `/private/tmp/claude-501/s/418357173067/scratchpad/new` no longer exists).
- What exactly pulls plate 4's SE line to −0.33 (wall row vs ramp row vs road row) is inferred from
  the station roles, not from `hard_feasibility.by_head`.

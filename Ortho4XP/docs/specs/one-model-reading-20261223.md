# One reading of each model, one map for every pack (lane lmodels, 2026-12-23)

RULINGS 2026-12-22h step 3; basis: the census in the mapfree report. The map is
`geom/authored_ground.Ground`, made from the author's file where the pack
ships one and from its models alone where it does not. Everything after
`airport/load` reads that one value and does not know which it was, but for
`Ground.stated` (False: no height of ground is the author's; all are ours).

## The record per model

One file is read once (`airport/pack_models`, the readers moved out of
`authored_links`); a placement is that reading at its row's position.

| Field | Filled by (existing) | Read by |
|---|---|---|
| parts, class (body, sheet, fence, railing) | `obj8.solid_components`, `outline_nodes._classes` | `_Parts.joins`, riders |
| level faces (floors, roofs) | `authored_links._levels` | votes: are two models drawn at one zero |
| underside, what stands on the level | `underside_grid._points`, `undersides_of` | pads, what our ground stays under (`Ground.limits`) |
| deck to drive on, its ends | `authored_ground.bridged` (lane ldeck) | abutments, C4 contacts |
| upright wall | `outline_walls.is_wall` through `_stood_walls` (lane lwall) | pad ends at a wall; which side is low is read off the ground either side |
| level it stands on | `Placed.level`: the row where the pack fixes it, else what it was drawn with, else a level stated near it that the survey bears out, else our ground (`_Heights`) | pads, groups, seats |
| connections | `Tie`: `touch`, `fit`, `ride`; new `joint` | groups, G10 |

A `joint` is two models that touch if both stand on one level, that do NOT
show it (fewer than 0.9 level faces a place agree), with a storey or more
between the ground at their feet. Each then keeps its own ground; the pair is logged
and checked, never made rigid. Every other touching pair is rigid, as with a file:
nothing bends (owner 04:11Z).

## With no file

1. Rows at a fixed height state their heights exactly and are read as with a file.
2. A row over the ground: `_Heights` as with a file (steps 2 and 3 of its doc need
   only the fixed rows). With no fixed row near, all touching ones are laid on one
   level, joints parted, and each set stands on our survey, then on our solved ground.
3. A set on one level and one patch of ground is an ordinary building pad of ours,
   at the level its frontage gives it. A set on several is pinned at its own
   relative heights and takes one shift (`constraints/authored_ground.shifts`).
4. No terrace, cut or ramp of the author's exists: our grading makes them (22g).

## Replaced, and when deleted

- NOT DONE (checked 2026-12-23, lane lnofile): three parsers of a model's solid
  faces (`pack_models._read`, `authored_ground._solid`, `underside_grid._points`)
  were to become one; each still parses the file itself.
- When an airport passes on this path: `[placement] map_from_models` becomes its
  default; when all do, the switch, `outline_groups`, `touch_graph`, `group_frame`,
  `group_blocks`, `rigid_groups`, `bridge_class`/`witness`, `deck_stack`, `wall_class`
  and the old rebake path go (22h step 4; never before this passes).

## Not read yet: kept on the old path or on our ground, each counted in the log

`.agp` rows, library objects, moving parts (read at rest), forests, facades (our
building pads), rail as one line, tunnels and portals, door wells, modelled ramps.

## Conflicts settled

- 12-22e (1) links bend, against 04:11Z: they do not, yet.
- 12-13a one plan outline is one group, against 12-22d only a physical touch: 12-22d.
- 12-19c a retaining wall on the ground it holds: kept for walls that touch nothing;
  one inside a complex moves with the complex.

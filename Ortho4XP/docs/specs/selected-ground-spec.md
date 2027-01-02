# Selected ground: lidar points where the ground is sharp

Owner, 2026-12-23: "Could we add highly detailed cliff edges, and the gullies,
but then use less detail where it's not visible anyway?" Billings test tile the
same day: "Looks good! Definitely an improvement".

**Rule.** Inside the box of an airport inset finer than half the working
raster, the open ground's vertices are chosen from the inset, so that the
drawn surface is within 0.75 m of it. Gentle ground stays coarse.

Code: `src/O4_Selected_Ground.py`, called from `O4_Mesh_Utils.build_mesh`
(after Triangle4XP's first run) and `post_process_nodes_altitudes` (before any
levelling). Mesh step only; step 1 and its products are unchanged.

## What holds

- No point stands in or within 1.4 lattice steps (4 m) of a pavement, road,
  water or wall line, and no vertex of such a triangle is given a height here.
- Beside them the open ground starts at the edge's height and eases to the
  lidar over 15 m, never steeper than 1:4. A difference over 3.75 m is a wall
  or a cut's bank: the ease fades out by 7.5 m and the lidar runs up to it.
- Between two held edges the offsets of both count, the nearer one more: the
  nearer edge's alone jumped 2 m halfway across a bank (KBIL).
- The slopes a vertex is shaded by are smoothed over 3 m (one lattice step on
  the sharp ground), its height is not:
  finer ones drew every triangle as a crease (KBIL's rims, Kilauea).
- At the box's edge (60 m) and at raster nodes no lidar within one posting
  explains (terrain cuts) the ground is the working raster.
- Water keeps its own law. An inland pond's level is the average of its mesh
  vertices, so a new mesh can move it a little, with the shore vertices it owns.
- A box takes at most 4,500 points per km2 (76,500 at least); past that its
  tolerance grows. The density is the one X-Plane was timed at.

## The rest of the tile

Owner, 2026-12-23: "a step that analyzes the whole tile like this and considers
targeted spots to increase detail"; 2026-12-24, on the Na Pali tile: "looks
great now, implement this in the app so it works everywhere".

- The whole tile is cut into 6 x 6 overlapping boxes, each on a lattice at the
  spacing its elevation data honestly has. Points go where the surface misses
  the working raster by more than 0.75 m within 1 km of an airport boundary,
  rising to 3.4 m at 5 km (scaled by `curvature_tol` / 2).
- Never more points than the even mesh had: the first Triangle4XP run uses the
  even weights, and the fit takes at most what that run added, raising the
  allowance until it fits. So `coast_curv_tol` sets how many points there are,
  not where they go.
- Airport boundaries and inset boxes are closed to it, and an airport's own
  weight cells keep their weight: finished airport ground is not touched.
- Knife-edge ridges are weathered one lattice step round where the ground falls away 20 to 32
  degrees or more on both sides, only where the data is 12 m or finer, fading
  out over 45 m beside roads, held lines and closed ground. The lidar is right
  there, but a photo and plants cannot carry an edge that sharp (Na Pali).
- A flat tile's even mesh has few vertices: the start points are then set
  farther apart, at most half of the tile's points, and the tolerance stops
  rising once it saves none.
- Not run with text mesh files; the even mesh is then used as before.

## Sharp ground: 1 m data only where it shows

`O4_Sharp_Ground` picks, `O4_Elevation_Level` fetches, `O4_Selected_Ground`
fits. Owner, 2026-12-24: "identify which areas are most likely to benefit from
lidar from the rough data and only download what we need"; 2026-12-25: "table
rock should get it around those cliff edges".

- The 90 m base only says which 0.1 degree cells hold any steep ground (5 ha
  over 20 degrees); it flattens a cliff too much to say more. Those cells are
  read at 10 m, the approach rings' own files.
- Blocks of 250 m with 1,000 m2 over 50 degrees in the 10 m data, knife edges
  (the ridge rule above) not counted, are fetched at 1 m with 100 m around
  them, at most 400 a tile and 100 more (below). The log says how many were left out. At 250, which it
  was until 2026-12-26, the lone rocks and blunt tops below cost the Monterey
  tile 51 blocks within 1 km of the sea; at 400 five measured tiles keep all
  but one of the blocks they had.
- First come the blocks in the 0.1 degree cells the approach rings read at 10 m
  (within 10 km of an airport), where cliffs are seen from low down: on the
  Billings tile the canyon at the south edge took all 250 places and the 55
  blocks of the rims by the airport got none.
- Of each group, first come those with the most steep ground within 30 m of gentle
  ground (under 15 degrees): a mesa's rim, a gully's lip. The Medford tile has
  1,316 steep blocks, nearly all mountainsides; by steepness alone Table Rocks
  got 4 of their 25, by this 22. It orders and does not refuse: as a refusal
  it would drop 15 of the 26 blocks of the Billings rims by the airport.
- Steep ground that stands alone (nine tenths of all within 1 km lies within
  the block and its neighbours) ranks as if it were all at gentle ground:
  Pilot Rock has none at its foot and came 256th, after pieces of long
  mountainsides; by this 46th, and Table Rocks and the rims keep every block.
- After those 400 come the 100 blocks with the most steep ground among the rest,
  wherever they are (owner, 2026-12-29: "we don't seem to have detail at
  Multnomah falls"). The wall there is the 16th of the Portland tile's 3,511 by
  its cliff and came 1,188th: no airport within 10 km, no gentle ground beside
  it at 10 m, more cliffs next to it. No block that had a place loses it.
- The 10 m data read to pick them goes into the working raster over the rings, in
  and 300 m around every steep block, taken or not, handing back over those
  300 m. The mesh's points may gather there on a 10 m lattice, but it adds none:
  counted in the weights that say how many points a tile has, it took the
  Portland tile from 3.82 M triangles to 5.5 M. Until 2026-12-29 it was only looked at:
  ground that got no 1 m data kept the 90 m base, which below the falls stood
  94 m over the 10 m data. Not the
  whole 0.1 degree cells: the steep blocks are a tenth of that tile.
- An airport's own elevation, whatever its class, is laid after all of this. The
  10 m data stays off a coastline band finer than itself, and both layers off
  an airport left on the base raster its custom patch was made for.
- The 1 m cells are the coastline band's own files, holding only the area
  asked for. A source is used only if it can read a part of a cell.
- Laid into the working raster over the rings, and fitted inside the area like
  an airport's lidar, but on a 1.5 m lattice. Not inside an airport's own
  lidar. Owner, 2026-12-30, Smith Rock: "it still looks TOO smooth. Like clearly
  less than real resolution". On its steep ground the lidar's height varies by
  0.25, 0.58 and 1.20 m rms at 3, 6 and 12 m across; averaged onto 3 m, as it
  was, by 0.17, 0.45 and 1.08; onto 1.5 m by 0.21, 0.51 and 1.14. A 1 m lattice
  gives no more.
- All the sharp ground of a tile shares one budget, 6,750 points a km2, fitted to
  one tolerance. With a budget for each box (4,500 a km2) the roughest cliff had
  the loosest fit, up to 9 m off on the Redmond tile. Built, that tile's steep
  rock at Smith Rock is off its lidar by 0.54 m (median; before 1.36) and has
  1.69 M triangles (1.46), the mesh step 133 s (129).
- One range (sharp ground with no gap over 500 m) takes at most 140,000 points of
  that budget, or 4,500 a km2 when that is more. The rim of Crater Lake had taken
  275,000 of the Medford tile's 513,000; at 150,000 its walls are off by 0.64 m
  (median; 0.35) and look the same from 700 m. Pilot Rock and Smith Rock (120,000
  with the walls round it) keep every point; the canyons of north Kauai go from
  352,000 to 263,000.
- What the lidar measured is not weathered: "we don't want any erosion, since the
  lidar already captures that. We just need to smooth the knife edge ridges ...
  that are lost in the elevation resolution" (owner, 2026-12-30). Only its
  holes are, 10 m round, as coarse as the data their shape comes from (Na Pali:
  18 % of the ridges). Photos agree: the skyline of
  Smith Rock from two geotagged photos, camera fitted, is missed by a median
  2.1 and 4.9 px with none, 2.7 and 5.5 with 3 m, 5.1 and 9.5 with 8 m (photos
  960 px wide).
- Weathered (`_weathered`; owner, same day: "an erosion model so they more
  accurately represent how the rock would have been eroded by weather"): rock is
  lost where it stands out into the air, the surface drawing back along its
  normal at its own curvature (mean curvature flow, losses only).
- Until then the rest of the tile was smoothed four times as strongly, set on Na
  Pali. What that hid was the lidar's holes: 24 % of the land there, 37 % of the
  steep land, has no 1 m return, and a hole was a smooth sheet or the bare 10 m
  data, a median 15 m off at its edge. A hole now takes the shape of the ground
  underneath, moved to meet the lidar (`O4_Layer_Shore_Fill`), and is fitted like
  the rest. Holes cut where the lidar is known: off by a median 5 to 6 m, the
  sheet by 17 to 21 m.
- Its cliffs get photos as sharp as an airport's: with `steep_imagery` on, a
  `cover_zl` texture square with 1 ha of face over 50 degrees in it or within
  100 m of it is upgraded (owner, 2026-12-30: "just higher imagery on the feature
  itself, and maybe 100m along the base"). At Medford, ZL19, that is 244 new
  squares where every square the area touches is 529, with 96 % of the cliff in
  them. Leaving out a photo under the rock texture saves nothing: solid rock
  covers at most 26 % of a square.
- Off with `steep_elevation` off, a custom elevation file or a finer level for
  the whole tile. The two switches are on in the Sharper preset, off in the
  others (owner, 2026-12-30); a config from before them keeps what it had
  (`O4_Cfg_Migrations`).

## Rock on near-vertical walls

`O4_Cliff_DSF`, `O4_Cliff_Texture`. Owner, 2026-12-24: "the single image
source, plus a higher quality, color matched cliff texture used more sparingly
for the steepest, near vertical walls".

- Faces of 70 to 78 degrees and up, never airport ground, on a cliff with
  4,000 m2 of them at least. Pieces within 60 m of each other are one cliff:
  gullies and ledges cut Billings' rim into 110 pieces, and only one was large
  enough alone (owner, 2026-12-25: "we would want cliff textures because
  there's steep cliffs"). Na Pali and Palermo gain 4 % and 0.03 %.
- X-Plane's own picture of steep rock for the climate of the ground under each
  face (its landclass names one: bare cracked rock at Smith Rock and Billings,
  wet crags at Na Pali), 600 m a repeat, in at most three colours taken from
  the tile's own photo round those faces, blended on each face. Until
  2026-12-29 it was one picture a tile, chosen by how green the faces were:
  the trees round Redmond gave Smith Rock's dry walls a mossy rock.
  A face in shadow is drawn grey, without the sky's blue.
- The picture's own cracks are shaded as relief, a normal map made from its light
  and dark: they are 1 to 5 m wide, on a face an elevation from above sees edge
  on. No points; the Redmond tile's seven files are 16 MB.
- Rocks in the sea the photo does not show (#2358) are drawn as before.

## Photo shadow beside a cliff

`O4_Cliff_Shade`, `O4_Cliff_Sun`. Owner, 2026-12-24, on Na Pali and Palermo
(#2102): "find a rule that distinguishes the two cases".

- The shape of the ground under the shadow decides, per cliff. In 400 m
  squares, slopes that all point one way are smooth ground; slopes that cancel
  out are ribs and gullies. At most 8 % cancelled counts as smooth.
- The gentle ground in shadow must be a sixth to three times the cliff's steep
  area: less is no shadow to speak of, more is a mountain's shadow.
- Smooth: the shadow only hides the ground. The cliff is drawn in the
  landclass's textures by slope from 58 to 68 degrees and carried across the
  shadow until the photo is lit again.
- Ribbed: the shadow draws the ribs ("they obscure the deep shadows", owner,
  2026-12-23), so the photo stays and only near-vertical walls get rock.
- Cancelled share, half of the carried ground below it: Palermo 0.04,
  Billings 0.21, Monterey 0.25, Na Pali 0.40.

## Not covered

Runs that refine (`iterate`) or use text exchange files mesh as before.

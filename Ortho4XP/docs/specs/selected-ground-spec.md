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
- The slopes a vertex is shaded by are smoothed over 3 m, its height is not:
  finer ones drew every triangle as a crease (KBIL's rims, Kilauea).
- At the box's edge (60 m) and at raster nodes no lidar within one posting
  explains (terrain cuts) the ground is the working raster.
- Water keeps its own law. An inland pond's level is the average of its mesh
  vertices, so a new mesh can move it a little, with the shore vertices it owns.
- A box takes at most 4,500 points per km2 (76,500 at least); past that its
  tolerance grows. The density is the one X-Plane was timed at.

## Not covered

Runs that refine (`iterate`) or use text exchange files mesh as before.

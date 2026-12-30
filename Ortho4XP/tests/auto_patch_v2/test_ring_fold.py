"""ISSUE #1275 — no emitted face ring is a bow-tie, and none ships silently.

KMCI's terminal + garage pad (``building26/b0``, ``b1``) and the plateau
aprons it fronts shipped self-intersecting (segment i crossing segment i+2
on their shared edge, 39.2996647, -94.7192985 and 39.3000385, -94.7224811);
``O4_Vector_Map.include_patches`` dropped the rings at verbosity 2 and the
mesh kept the raw DEM under them, a +5.8 m ridge across the gate apron.

THE MINT, measured on the KMCI capture: the planar map's faces are all
valid (0 of 2,642 invalid); ``emit.osm_adapter.merge_sub_spacing`` folded
them — collapsing a sub-spacing pair moves a ring edge onto the survivor,
and the moved edge crossed the ring two segments back.  The twins below
hold the three answers: the merge refuses a folding pair, the emitted
patch's closed ways are all polygons the mesh keeps, and the verify stage
fails the airport on a folded ring.
"""
from __future__ import annotations

import dataclasses as dc
import math
import xml.etree.ElementTree as ET

import pytest
import shapely
from shapely.geometry import LineString, Polygon, box

from auto_patch_v2.emit.osm_adapter import WeldReport, merge_sub_spacing, render_patch
from auto_patch_v2.emit.ring_fold import (
    FAMILY_RING_FOLD,
    _without_crossings,
    _without_lone_points,
    folded,
    ring_folds,
    ring_is_simple,
    written_at,
)
from auto_patch_v2.emit.surface import (
    GradedSurface,
    SurfaceBreakline,
    SurfaceFace,
    SurfaceVertex,
)
from auto_patch_v2.law import Law
from auto_patch_v2.model.frame import Frame

M_LAT = 111_320.0
ORIGIN = (39.2996, -94.7229)

#: THE KMCI HOOK in metres: the ring runs A -> B -> C (a 1 m step out and
#: up, as building26's edge does) and back down past B to D, with E 0.4 m
#: west of D.  D -> E is a sub-spacing pair; E survives (the lower
#: coordinate), and the edge C -> E crosses A -> B: the bow-tie.
HOOK = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (1.2, -5.0), (0.8, -5.0),
        (0.0, -10.0), (-20.0, -10.0), (-20.0, 20.0)]
D, E = 3, 4


@pytest.fixture
def law():
    return Law.for_airport("KMCI")


def _ll(x: float, y: float) -> tuple[float, float]:
    k = M_LAT * math.cos(math.radians(ORIGIN[0]))
    return (ORIGIN[0] + y / M_LAT, ORIGIN[1] + x / k)


def _surface(pts, role="building", ref="building26/b1") -> GradedSurface:
    verts = tuple(SurfaceVertex(i, _ll(*p), 304.89) for i, p in enumerate(pts))
    return GradedSurface(icao="TEST", ruleset="faa", origin=ORIGIN,
                         crs="+proj=tmerc +lat_0=39.2996 +lon_0=-94.7229",
                         identity_dp=11, vertices=verts,
                         faces=(SurfaceFace(1, role, ref, tuple(range(len(pts))), (),
                                            "airside"),),
                         breaklines=(), provenance={})


def test_the_hook_is_simple_and_its_merge_folds_it():
    """The fixture IS the class: the ring as the planar map hands it over
    is simple; the sub-spacing merge alone makes the bow-tie."""
    assert ring_is_simple(HOOK)
    assert math.dist(HOOK[D], HOOK[E]) < 0.5
    pxy = dict(enumerate(HOOK))
    assert folded([list(range(len(HOOK)))], {D: E}, pxy) == [0]
    assert folded([list(range(len(HOOK)))], {}, pxy) == []


def test_the_merge_refuses_a_pair_that_folds_a_ring(law):
    """A MERGE NEVER FOLDS A RING: the pair stays as written, the refusal
    is counted, and the ring the patch carries is simple."""
    rep = WeldReport()
    out = merge_sub_spacing(_surface(HOOK), law, rep)
    assert rep.fold_refused == 1
    assert rep.merged == 0
    assert len(out.faces[0].ring) == len(HOOK)
    assert ring_folds(out) == []


def test_a_pair_that_folds_nothing_still_merges(law):
    """The refusal reads the fold, not the pair: the same 0.4 m pair on a
    straight run of the ring merges as before."""
    pts = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (5.2, 10.0), (4.8, 10.0),
           (0.0, 10.0)]
    rep = WeldReport()
    out = merge_sub_spacing(_surface(pts), law, rep)
    assert rep.merged == 1 and rep.fold_refused == 0
    assert len(out.faces[0].ring) == len(pts) - 1


def _closed_ways(text: str) -> dict[str, list[tuple[float, float]]]:
    root = ET.fromstring(text)
    nodes = {n.get("id"): (float(n.get("lon")), float(n.get("lat")))
             for n in root.iter("node")}
    out = {}
    for w in root.iter("way"):
        refs = [nd.get("ref") for nd in w.iter("nd")]
        if len(refs) >= 4 and refs[0] == refs[-1]:
            out[w.get("id")] = [nodes[r] for r in refs]
    return out


def test_every_closed_way_of_the_emitted_patch_is_a_polygon_the_mesh_keeps(law):
    """THE TWIN OVER THE EMIT: the merge then the writer, read back the way
    ``include_patches`` reads a patch (``Polygon(way).is_valid and
    .area``) — no closed way would be dropped."""
    surf = merge_sub_spacing(_surface(HOOK), law, WeldReport())
    text, _ways, _nodes = render_patch(surf, law)
    ways = _closed_ways(text)
    assert ways
    for wid, pts in ways.items():
        pg = Polygon(pts)
        assert pg.is_valid and pg.area > 0.0, f"way {wid} would be dropped"


def test_ring_folds_names_a_bowtie_face():
    """The emit-stage reading: one row per non-simple ring, naming it."""
    bow = [(0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0)]
    rows = ring_folds(_surface(bow))
    assert len(rows) == 1
    assert "building26/b1" in rows[0]["way_a"]


def test_a_ring_is_read_at_the_decimals_the_patch_writes():
    """KPHX's floor 1.141: a spike 0.2 m long and 0.02 mm wide crosses itself
    in the file alone, and the floor's interior kept the raw DEM."""
    from types import SimpleNamespace as N
    ring = [(-111.9936, 33.4346), (-111.9931363244, 33.43469601968),
            (-111.99313669441, 33.434707289898), (-111.99313859169, 33.4347072901),
            (-111.99313632268, 33.43470728986), (-111.99313858805, 33.43473118287),
            (-111.9936, 33.4347)]
    assert ring_is_simple(ring)
    f = N(role="tunnel_trench", ref="r", id=1, ring=tuple(range(len(ring))), holes=())
    s = N(identity_dp=11, faces=(f,),
          vertices=[N(id=i, ll=(la, lo)) for i, (lo, la) in enumerate(ring)])
    assert len(ring_folds(s)) == 1
    s.faces[0].ring = (0, 1, 2, 5, 6)
    assert ring_folds(s) == []


def test_verify_fails_the_airport_on_a_folded_ring():
    """An invalid ring never ships silently: the verify stage turns the
    emit stage's ``ring_folds`` into a DEFECT, which the app driver and the
    harness both fail the airport on."""
    from auto_patch_v2.pipeline.verify_stage import Verdict, install
    v = Verdict(rows={}, defects={}, under_floor={},
                preference={"over_preference": 0, "rows": 0, "max_grade": 0.0},
                census_s=0.0, wall_s={})
    report = {"ring_folds": [{"way_a": "building building26/b1 face 344",
                              "reading": "ring is not a simple ring",
                              "magnitude_m": 0.0, "site_ll": []}]}
    install("TEST", v, False, report, {}, lambda _m: None, 0.0)
    assert report["verify"]["defects"] == {FAMILY_RING_FOLD: 1}
    clean: dict = {"ring_folds": []}
    install("TEST", v, False, clean, {}, lambda _m: None, 0.0)
    assert clean["verify"]["defects"] == {}


def test_include_patches_names_a_dropped_ring_at_verbosity_zero(monkeypatch):
    """The mesh's last line of defence is LOUD: a patch ring it cannot take
    is an ERROR naming the patch file and the way, never a verbosity-2
    "Skipping invalid patch polygon." (#1275)."""
    import O4_UI_Utils as UI
    import O4_Vector_Map as VM
    said: list[str] = []
    monkeypatch.setattr(UI, "loud_warning", lambda *a: said.append(" ".join(map(str, a))))
    dt = {"w": {"-10349": {"role": "building", "ref": "building26/b1"}}}
    row = VM._say_dropped_patch_ring("KMCI_auto.patch.osm", "-10349", dt, "not a valid polygon",
                                     (-94.7, 39.3))
    assert len(said) == 1
    assert "ERROR" in said[0] and "KMCI_auto.patch.osm" in said[0]
    assert "-10349" in said[0] and "building26/b1" in said[0]
    assert (row["code"], row["airport"]) == ("patch_ring_dropped", "KMCI")
    assert "building building26/b1 at 39.3000000,-94.7000000" in row["detail"]


# --- issue #1606: a SHORE WELD move never folds a ring -----------------------

#: THE KRNT SLIVER in metres (runway 3's zone-2 strip, 47.5005308,
#: -122.2164140): the ring's far edge S0 -> S1 runs 0.2 m off the shore and
#: snaps onto the water's two vertices; the spike R stands 0.3 m off the
#: same water edge, mid-edge, and the weld projects it onto that edge —
#: onto the ring's own snapped far edge: a self-touch the mesh drops.
SLIVER = [(0.0, 1.2), (20.0, 1.2), (20.0, -10.0), (11.0, -10.0), (10.0, 0.7),
          (9.0, -10.0), (0.0, -10.0)]
R = 4
SHORE = ((0.0, 1.0), (20.0, 1.0))


def _weld(pts):
    from auto_patch_v2.emit.osm_adapter import weld_to_shore
    rep = WeldReport()
    out = weld_to_shore(_surface(pts, role="graded_strip",
                                 ref="adjacent_ground:runway:3:zone2#9"),
                        Law.for_airport("KMCI"),
                        [(_ll(*SHORE[0]), _ll(*SHORE[1]))], rep)
    return out, rep


def test_the_weld_alone_folds_the_sliver(monkeypatch):
    """The fixture IS the class: with the refusal off, the weld's snap +
    projection turn the simple sliver into a ring the mesh drops."""
    import auto_patch_v2.emit.osm_adapter as oa
    assert ring_is_simple(SLIVER)
    monkeypatch.setattr(oa, "refuse_moves_that_fold", lambda *a, **k: [])
    out, rep = _weld(SLIVER)
    assert rep.snapped == 2 and rep.projected == 1
    assert len(ring_folds(out)) == 1


def test_the_weld_refuses_the_move_that_folds_a_ring():
    """A WELD MOVE NEVER FOLDS A RING: the projection is refused, R keeps
    its coordinate and is counted left beside the shore; the snaps stand."""
    out, rep = _weld(SLIVER)
    assert ring_folds(out) == []
    assert rep.weld_refused == 1
    assert rep.snapped == 2 and rep.projected == 0 and rep.stranded == 1
    vll = {v.id: v.ll for v in out.vertices}
    assert vll[R] == _ll(*SLIVER[R])
    assert vll[0] == _ll(*SHORE[0])


def test_a_projection_that_folds_nothing_still_lands():
    """The refusal reads the fold, not the move: with the far edge 3 m off
    the shore the same spike is projected onto the water edge as before."""
    pts = [(0.0, 3.0), (20.0, 3.0)] + SLIVER[2:]
    out, rep = _weld(pts)
    assert rep.weld_refused == 0 and rep.projected == 1
    assert ring_folds(out) == []


# ── the last tidying (``ring_fold.tidied``) ──────────────────
LAW, FRAME = Law.for_airport("XXXX"), Frame("XXXX", (45.41, 7.41), 11)
TO_XY, TO_LL = FRAME.transformers()
FLOOR, WALL = "object_floor:ag1.0", "object_floor_wall:ag1.0@0"


def _drawing(faces, rims):
    """``faces``: ``(role, ref, polygon, height)``; ``rims``: ``(ref, points, height)``."""
    ids, verts = {}, []

    def ring(pts, z):
        out = []
        for p in pts:
            key = (round(p[0], 6), round(p[1], 6))
            if key not in ids:
                ids[key] = len(ids)
                verts.append(SurfaceVertex(ids[key], TO_LL(*p), z))
            out.append(ids[key])
        return tuple(out)
    fs = tuple(SurfaceFace(k, role, ref, ring(g.exterior.coords[:-1], z),
                           tuple(ring(h.coords[:-1], z) for h in g.interiors), "groundside")
               for k, (role, ref, g, z) in enumerate(faces))
    bs = tuple(SurfaceBreakline(k, "structure_rim", ref, ring(pts, z))
               for k, (ref, pts, z) in enumerate(rims))
    return GradedSurface("XXXX", "icao", FRAME.origin, FRAME.crs, FRAME.identity_dp,
                         tuple(verts), fs, bs, {})


@pytest.mark.parametrize("role, up, moved", [
    ("groundside_pavement", 5.0, True), ("groundside_pavement", -5.0, True),
    ("groundside_pavement", 0.15, False), ("apron", 5.0, False)])
def test_no_point_is_left_standing_alone(role, up, moved):
    """KPHX 33.435737,-111.992609: one point of a bank 5.4 m over all it is drawn to, a
    spike through a bridge's deck; aircraft pavement keeps its height."""
    surf = _drawing([(role, "a", box(0, 0, 5, 5), 0.0), (role, "b", box(5, 0, 10, 5), 0.0),
                     (role, "c", box(0, 5, 5, 10), 0.0), (role, "d", box(5, 5, 10, 10), 0.0)], [])
    surf = dc.replace(surf, vertices=tuple(
        dc.replace(v, z=up) if math.dist(TO_XY(v.ll[1], v.ll[0]), (5, 5)) < 0.1 else v
        for v in surf.vertices))
    got, said = _without_lone_points(surf, LAW)
    assert max(abs(v.z) for v in got.vertices) == pytest.approx(0.0 if moved else abs(up))
    assert len(said) == moved and (moved or got is surf)


def _crossings(surf):
    """The places where two lines of ``surf`` meet in plan more than 0.3 m apart in height."""
    v = {q.id: (*TO_XY(q.ll[1], q.ll[0]), q.z) for q in surf.vertices}
    edges = sorted({tuple(sorted(e)) for r in [
        *(r for f in surf.faces for r in ((*f.ring, f.ring[0]), *((*h, h[0]) for h in f.holes))),
        *(b.vertices for b in surf.breaklines)] for e in zip(r, r[1:], strict=False)})
    lines, out = [LineString([v[a], v[b]]) for a, b in edges], []
    for i, a in enumerate(lines):
        for b in lines[:i]:
            if a.dwithin(b, 1e-3):
                p = (a.intersection(b) if a.intersects(b) else shapely.shortest_line(a, b)).centroid
                za, zb = (g.coords[0][2] + (g.coords[1][2] - g.coords[0][2]) * g.project(p)
                          / g.length for g in (a, b))
                out += [p] if abs(za - zb) > 0.3 else []
    return out


@pytest.mark.parametrize("faces, rims, said", [
    # a rim that stands in front of a level's own edge, and runs across it
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 0.0)], [(WALL, [(2, 5), (10, 12), (15, 12)], 4.0)],
     "rim edges not drawn"),
    # two rims across each other: the lower one stays
    ([], [(WALL, [(0, 0), (10, 0), (20, 1)], 4.0), (WALL, [(5, -5), (5, 5), (6, 9)], 0.0)],
     "rim edges not drawn"),
    # a slope that ends on the edge of a pad of another level
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 4.0),
      ("graded_strip", "fall_skirt:1", Polygon([(8, 0), (12, -4), (4, -4)]), 1.0)], [],
     "points shared by two levels"),
    # two levels across each other
    ([("object_pad", FLOOR, box(0, 0, 20, 10), 4.0),
      ("apron", "a", Polygon([(8, 0.02), (12, -4), (4, -4)]), 1.0)], [],
     "points shared by two levels")])
def test_no_two_lines_cross_a_step_apart(faces, rims, said):
    """KPHX 33.436037,-112.010616: the mesh drew a cone 4.7 m high where two lines cross."""
    surf = _drawing(faces, rims)
    got, did = _without_crossings(surf, LAW)
    assert _crossings(surf) and did[said] and not did["LINES STILL CROSS"]
    assert not _crossings(got) and not ring_folds(got)
    z = {v.id: v.z for v in surf.vertices}
    paved = {i for f in surf.faces if f.role == "apron" for i in f.ring}
    assert all(v.z == z[v.id] for v in got.vertices if v.id in paved)
    assert _without_crossings(got, LAW)[0] is got


def test_a_rim_that_runs_back_along_itself_is_written_open():
    """KPHX 33.434830,-112.008853: a closed rim whose last edge lies a micron off its own
    corners is a ring in metres and none as it is written; the mesh dropped all of it."""
    back = [(0, 10), (0, 9), (1e-7, 5), (-3, 5), (-3, 0), (0, 0), (0, 10)]
    surf = _drawing([], [(WALL, back, 4.0)])
    ll = {v.id: v.ll for v in surf.vertices}
    assert not ring_is_simple(written_at([ll[i] for i in surf.breaklines[0].vertices[:-1]], surf))
    got, did = _without_crossings(surf, LAW)
    assert did["rims opened"] == 1
    assert all(b.vertices[0] != b.vertices[-1] for b in got.breaklines)

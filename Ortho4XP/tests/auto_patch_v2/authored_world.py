"""The made-up airport of the authored-ground format (schema 2), built end to
end on a flat DEM: the converter's own sample (``fixtures/authored2/TEST``),
with the DEM, the roads and the file edits a test names."""
from __future__ import annotations

import dataclasses as dc
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from auto_patch_v2.airport.load import Inputs, load_with_report
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.pipeline.build import Config
from auto_patch_v2.pipeline.build import build as run_build

FIX = Path(__file__).resolve().parent / "fixtures" / "authored2" / "TEST"
ICAO = "TEST"
#: the field elevation (330 ft)
FIELD = 100.584
DSF = Path("Earth nav data") / "+10+020" / "+10+020.dsf"


class Dem:
    """``FIELD`` everywhere, ``boxes`` ``(x0, y0, x1, y1, rise)`` on top and
    ``tilt`` metres per metre east of ``x0``."""

    provenance = {"base": "synthetic"}

    def __init__(self, boxes=(), tilt=(0.0, 0.0)):
        self.boxes, self.tilt = tuple(boxes), tilt

    def z_many(self, xs, ys):
        x, y = np.asarray(xs, float), np.asarray(ys, float)
        z = FIELD + self.tilt[0] * (x - self.tilt[1])
        for x0, y0, x1, y1, rise in self.boxes:
            z = z + rise * ((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1))
        return z

    def z(self, x, y):
        return float(self.z_many([x], [y])[0])

    def bounds(self):
        return (-9000.0, -9000.0, 9000.0, 9000.0)


@dc.dataclass
class World:
    res: object
    doc: dict
    root: Path
    lines: list
    airport: object
    out: Path

    @property
    def pm(self):
        return self.res.planar

    @property
    def z(self):
        return self.res.solution.z

    def at(self, kind, structure, k=0):
        """The ``k``-th shape of ``kind`` of ``structure``."""
        g = self.airport.authored_ground
        return [s for s in g.of(kind) if s.structure == structure][k]

    def on(self, line, roles, near=0.6):
        """``{vertex: z}`` of the vertices within ``near`` of ``line`` that a
        face of ``roles`` carries."""
        import shapely
        return {v: float(self.z[v]) for v, vx in self.pm.vertices.items()
                if shapely.Point(vx.xy).distance(line) <= near
                and any(self.pm.faces[f].role in roles for f in vx.incident_faces)}


def document() -> dict:
    return json.loads((FIX / "msfs_terrain.geojson").read_text(encoding="utf-8"))


def outlined() -> dict:
    """The sample as the converter writes it now: each shape with the one its author
    drew, and the outline of the model it stands at a height."""
    doc = document()
    # (its second structure meets the apron: the first, a bridge with no model of the
    # pack near, is none of his complex)
    doc["features"].append({"type": "Feature", "properties": {
        "kind": "contact", "structure": 2, "meets": "airside"}, "geometry": {
            "type": "LineString", "coordinates": [[20.001121033, y, 102.0] for y in (
                10.0001, 10.0005)]}})
    for k, f in enumerate(doc["features"]):
        f["properties"]["author_shape"] = k
    w, s, e, n = 20.0002, 10.0001, 20.0008, 10.0005
    doc["model_outlines"] = [{"tile": DSF.as_posix(), "rows": [1, 1], "outline": [
        [[w, s], [e, s], [e, n], [w, n], [w, s]]]}]
    return doc


def models(p: Path) -> None:
    """A hall for each of the models the sample's DSF places in the pack ``p``."""
    from test_underside_grid import model
    (p / "objects").mkdir()
    for i in range(6):
        model(p / "objects" / f"m{i}.obj", (0, 0, 30, 20, 8.0, "walls"), (0, 0, 30, 20, 4.0))


def pack(root: Path, doc: "dict | None", apt: "str | None" = None) -> Path:
    """A pack of the sample under ``root`` with ``doc`` as its file (the one there is,
    for the build of the airport's next tile)."""
    p = root / "Custom Scenery" / "Made up"
    if p.exists():
        return p
    (p / DSF).parent.mkdir(parents=True)
    shutil.copyfile(FIX / DSF, p / DSF)
    text = (FIX / "Earth nav data" / "apt.dat").read_text(encoding="utf-8")
    (p / "Earth nav data" / "apt.dat").write_text(apt or text, encoding="utf-8", newline="\n")
    if doc is not None:
        (p / "msfs_terrain.geojson").write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    return p


def build(tmp: Path, monkeypatch, *, doc="sample", dem=None, roads=True, apt=None,
          buildings=(), south=9.9989603, cache: "Path | None" = None, verify=True,
          drawn=None, records=False, placed=()) -> World:
    """Build the airport in ``tmp`` (module doc).  ``dem``: ``to_xy -> Dem``;
    ``buildings``: ``to_xy -> the extra footprints``; ``roads``: ``to_xy ->
    the ways`` in place of :func:`_roads`, ``south``: that one's;
    ``drawn``: ``to_xy -> the undersides our ground stays under``; ``records``: the
    build keeps its stages' records in ``cache`` as the app does; ``placed``: more rows
    of the pack's DSF, ``(file, kind, lon, lat, metres, heading)``."""
    doc = document() if doc == "sample" else doc
    p = pack(tmp, doc, apt)
    dump = tmp / "+10+020.dsf.text"
    text = (FIX / "+10+020.dsf.fixture.text").read_text(encoding="utf-8")
    defs = sorted({q[0] for q in placed})
    text = text.replace("OBJECT 0 ", "".join(f"OBJECT_DEF {d}\n" for d in defs) + "OBJECT 0 ")
    dump.write_text(text.replace("# Result", "".join(
        f"{kind} {6 + defs.index(d)} {lon} {lat} {z} {hdg}".rstrip() + "\n"
        for d, kind, lon, lat, z, hdg in placed) + "# Result"), encoding="utf-8", newline="\n")
    got: dict = {}

    def loaded(icao, inputs, law=None, **how):
        a, rep = load_with_report(icao, inputs, law, **how)
        to_xy = a.frame.transformers()[0]
        a = dc.replace(a, dem=dem(to_xy) if dem else Dem(box(to_xy)))
        if roads:
            a = dc.replace(a, osm_ways=a.osm_ways + tuple(
                roads(to_xy) if callable(roads) else _roads(to_xy, south)))
        if buildings:
            a = dc.replace(a, buildings=a.buildings + tuple(buildings(to_xy)))
        if drawn:
            g = a.authored_ground
            a = dc.replace(a, authored_ground=dc.replace(
                g, shapes=g.shapes + tuple(drawn(to_xy))))
        got["airport"] = a
        return a, rep
    monkeypatch.setattr(sys.modules[run_build.__module__], "load_with_report", loaded)
    lines: list[str] = []
    inputs = Inputs(xplane_root=str(tmp), cifp_dir=str(tmp / "cifp"), osm_root=str(tmp / "osm"),
                    elevation_root="", mod_cache_root=str(cache or tmp / "mod"),
                    dem_frame="authored", dsf_dump_path={(10, 20): str(dump)})
    res = run_build(ICAO, inputs, tmp / "out", Config(verify=verify, stage_cache=records),
                    out=lines.append)
    return World(res, doc, p, lines, got["airport"], tmp / "out")


def box(to_xy, north=10.0008):
    """The ground round structure 2 stands 1.000 m over the field."""
    x0, y0 = to_xy(20.0001, 9.9993)
    x1, y1 = to_xy(20.0012, north)
    return ((x0, y0, x1, y1, 1.0),)


def _roads(to_xy, south):
    """A service road up to either end of structure 1's ground (``south``: the
    south end's latitude); the north one turns off along the runway's strip."""
    lon = 0.5 * (20.0019595 + 20.0022330)
    for k, at in enumerate((((lon, 9.9960), (lon, south)),
                            ((lon, 10.0019438), (lon, 10.00198), (20.0060, 10.00198)))):
        pts = tuple(tuple(map(float, to_xy(*p))) for p in at)
        yield OsmWay(-10 - k, "airport_small_roads", pts, False, {"highway": "service"})


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def old_path(law):
    """``law`` with a pack that ships no ground on the path of before
    (``[placement] ground_from_models`` off)."""
    t = law.tables
    return dc.replace(law, tables=dc.replace(
        t, structures=dc.replace(t.structures, placement=dc.replace(
            t.structures.placement, ground_from_models=False))))

"""A PORTAL IN A CUT: a pack frame whose walls stand from a mapped road's
floor up to the ground over its bore (#2120 R2 Part P; spec
``sim-review/2120-R2.md`` §3; owner RULINGS 2026-11-16d / 16l / 16n /
16s / 16t).

Some packs author a covered road's portals as ONE frame each: walls from
the road floor up to a roof at the level of the ground the bore runs
under, the frame's zero at the road.  Every other portal reader asks for
geometry UNDER the zero (``portal_objects`` a roof the ground covers,
``trench_objects`` a trench below grade, ``covered_ground._mouth_walls``
a solid reaching the mouth depth under the zero) -- such a frame has none,
so it was read as a building: a pad minted over its plan and its zero
seated by its feet on whatever ground lay under it, the roof standing
~20 m over the cover.  MEASURED KATL (Orbx 2026-11, I-285 under runway
10/28): four frames, walls y 0..20.0 with a 0.5 m parapet to 20.5, a roof
at y 20.0 of 3,783-12,559 m2; the lidar reads the motorway floor 282-293
under them and the bank 297.5-301.3 beside the cut.

THE WITNESS (airport-level inputs only, so the pre-classification shade
and the planar reader read the same frames): a placement is a PORTAL IN A
CUT when

1. its plan's hull crosses a mapped bore's axis (``deck_signature.
   is_tunnel_way`` under ``[tunnel] admitted_values``);
2. its static solid stands at least ``[tunnel] mouth_depth_m`` tall, ON
   its zero: nothing under it (or floating over it) by
   ``[tunnel.object] shell_floor_min_m`` -- the walls stand on the road; a
   frame with geometry under its zero is the trench / shell / portal
   readers' (``trench_objects``, ``tunnel_objects``, ``portal_objects``);
3. the DEM under that axis inside the hull -- all of it -- stands at least
   the mouth depth under the highest DEM within ``[tunnel]
   covered_rim_search_m`` of it: the frame stands IN the cut the airport's
   ground shows (with a DEM that cannot see it there is no cut to stand
   in, and nothing is admitted);
4. it is ROOFED over the bore: the near-horizontal faces at the top of
   its tallest component (``[tunnel.object] plate_normal_y_min``, within
   ``plate_bin_m``, ``plate_min_area_m2`` of them) stand over at least half
   the axis inside its hull -- the cover deck a portal carries, the plate
   its seat puts on the cover (``airport/cut_portal_seat``);
5. less than half its plan lies over the airport's paved surfaces (a hard
   structure an aircraft uses is never a portal: ``Airport.pavements`` and
   the runways, the apt.dat surfaces the airport loaded); and
6. it is no deck: neither an ``ATTR_hard_deck`` frame nor a geometry deck
   the signature accepted (``PlacedObject.deck_kind`` "flag"/"signature").

MEASURED (census over every registered capture, lane lkatlP): tests 1, 2's
height, 5 and 6 alone admit 138 frames at 20 airports -- terminals,
car parks, streetlights over rail bores; the axis read whole (3) leaves 14,
standing on the zero 6 (KATL's four, an EFHK infrastructure block, KDEN's
train-trench walls), and the roof over the bore (4: KATL 89-100 % of the
axis, the other two 0 %) KATL's four.

Its DEPTH is the cut's (the cover level less the floor under the axis)
capped by its own solid's height: the step the mouth wall declares.

Nothing here names a pack, a resource or an airport; every number is a
``structures.toml`` key.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union


__all__ = ["CutPortal", "plan_rings", "log_lines"]

#: sampling step along a bore axis inside a frame's hull (metres): the
#: DEM's own metre posting -- the floor is the lowest of these
_STEP_M = 1.0


@_dc.dataclass(frozen=True)
class CutPortal:
    """One pack frame read as a portal in a cut, in the airport frame."""

    object_id: str
    resource: str
    #: the placed plan of its static solids (frame metres)
    plan: _t.Any
    #: the top of its TALLEST static component (the headwall / roof the
    #: cover meets); the solid above it (a parapet) stands proud of it
    top_y: float
    #: the static solid's bottom and top over its zero
    bottom_y: float
    solid_top_y: float
    #: the mapped bores whose axes cross its hull (way ids)
    bores: tuple[int, ...]
    #: the lowest DEM under those axes inside the hull, and the highest DEM
    #: within ``covered_rim_search_m`` of them (the cover's level)
    floor_z: float
    cover_z: float

    @property
    def depth_m(self) -> float:
        """The cut's depth here, capped by the frame's own solid."""
        return min(self.cover_z - self.floor_z, self.top_y - self.bottom_y)


def _paved(airport):
    """The airport's paved surfaces as one polygon (apt.dat 110 rows and the
    runways' own rectangles); empty when it has none."""
    polys = []
    for p in getattr(airport, "pavements", ()) or ():
        try:
            g = Polygon(p.outer, [h for h in p.holes if len(h) >= 3])
        except (ValueError, TypeError):
            continue
        polys.append(g if g.is_valid else g.buffer(0))
    for r in getattr(airport, "runways", ()) or ():
        a, b = r.ends[0].xy, r.ends[1].xy
        polys.append(LineString([a, b]).buffer(0.5 * float(r.width_m), cap_style="flat"))
    polys = [g for g in polys if not g.is_empty]
    return unary_union(polys) if polys else Polygon()


def plan_rings(portals: _t.Sequence[CutPortal]) -> tuple[tuple, ...]:
    """The outer ring of every part of the portals' plans (frame metres,
    open): the zones' keep-outs (``planar/build``, RULINGS 2026-12-09g (2):
    under a portal the ground is the cut's)."""
    out = []
    for p in portals:
        g = p.plan
        if g is None or g.is_empty:
            continue
        for part in getattr(g, "geoms", (g,)):
            if part.geom_type == "Polygon" and not part.is_empty:
                out.append(tuple(tuple(q) for q in part.exterior.coords)[:-1])
    return tuple(out)


def log_lines(icao: str, portals: _t.Sequence[CutPortal]) -> list[str]:
    """One line per portal read (the build log)."""
    return [f"[{icao}] portal in a cut {p.object_id} ({p.resource.rsplit('/', 1)[-1]}): "
            f"bores {list(p.bores)}, floor {p.floor_z:.2f}, cover {p.cover_z:.2f}, "
            f"top y {p.top_y:+.2f} (solid {p.bottom_y:+.2f}..{p.solid_top_y:+.2f}), "
            f"depth {p.depth_m:.2f} m, plan {p.plan.area:,.0f} m2" for p in portals]

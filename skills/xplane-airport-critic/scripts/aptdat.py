"""apt.dat (850..1200) reader: the rows a review needs, flattened.

``read(path, icao=None)`` returns ``{icao: Airport}``.  Bezier nodes are
flattened (``geo.flatten_nodes``); every linear feature keeps a per-segment
``(line_code, light_code)`` so a check can ask "which segments are runway
hold lines" without re-reading the node rules.
"""

from __future__ import annotations

import dataclasses as dc

import geo
import numpy as np


@dc.dataclass
class RunwayEnd:
    name: str
    lat: float
    lon: float
    displaced_m: float
    blast_m: float
    markings: int
    approach_lights: int
    tdz_lights: int
    reil: int


@dc.dataclass
class Runway:
    width_m: float
    surface: int
    shoulder: int
    centre_lights: int
    edge_lights: int
    dist_signs: int
    ends: tuple

    @property
    def length_m(self) -> float:
        f = geo.Frame(self.ends[0].lat, self.ends[0].lon)
        return float(np.linalg.norm(f.en(self.ends[1].lat, self.ends[1].lon)))

    def heading(self, i: int = 0) -> float:
        """True heading flown from end ``i`` towards the other end."""
        a, b = self.ends[i], self.ends[1 - i]
        f = geo.Frame(a.lat, a.lon)
        return geo.heading_of(f.en(b.lat, b.lon))

    @property
    def name(self) -> str:
        return f"{self.ends[0].name}/{self.ends[1].name}"

    @property
    def precision(self) -> bool:
        return any(e.markings in (3, 5, 7) for e in self.ends)

    @property
    def instrument(self) -> bool:
        return any(e.markings in (2, 3, 4, 5, 6, 7) for e in self.ends)


@dc.dataclass
class Pavement:
    kind: str  # "pavement" | "line" | "boundary"
    surface: int
    name: str
    rings: list  # list of lists of (lat, lon, line, light)
    closed: list  # per ring


@dc.dataclass
class Point:
    row: int
    lat: float
    lon: float
    heading: float
    fields: list
    text: str = ""


@dc.dataclass
class Stand:
    lat: float
    lon: float
    heading: float
    kind: str
    equipment: str
    name: str
    width_class: str = ""
    operation: str = ""
    airlines: str = ""


@dc.dataclass
class Airport:
    icao: str
    name: str
    elev_ft: float
    kind: int
    runways: list = dc.field(default_factory=list)
    helipads: list = dc.field(default_factory=list)
    pavements: list = dc.field(default_factory=list)
    lines: list = dc.field(default_factory=list)
    boundaries: list = dc.field(default_factory=list)
    signs: list = dc.field(default_factory=list)
    light_objects: list = dc.field(default_factory=list)
    stands: list = dc.field(default_factory=list)
    jetways: list = dc.field(default_factory=list)
    beacons: list = dc.field(default_factory=list)
    windsocks: list = dc.field(default_factory=list)
    taxi_nodes: dict = dc.field(default_factory=dict)
    taxi_edges: list = dc.field(default_factory=list)
    meta: dict = dc.field(default_factory=dict)

    def centre(self) -> tuple[float, float]:
        if "datum_lat" in self.meta and "datum_lon" in self.meta:
            try:
                return float(self.meta["datum_lat"]), float(self.meta["datum_lon"])
            except ValueError:
                pass
        pts = [(e.lat, e.lon) for r in self.runways for e in r.ends]
        pts += [(n[0], n[1]) for p in self.pavements for ring in p.rings for n in ring]
        if not pts:
            return 0.0, 0.0
        a = np.array(pts)
        return float(a[:, 0].mean()), float(a[:, 1].mean())

    @property
    def is_faa(self) -> bool:
        """Grade against FAA ACs (US airports) rather than ICAO Annex 14."""
        rc = str(self.meta.get("region_code", "")).upper()
        if rc:
            return rc in ("K1", "K2", "K3", "K4", "K5", "K6", "K7", "PA", "PH", "PG", "TJ", "TI")
        return self.icao[:1] == "K" or self.icao[:2] in ("PA", "PH", "PG")

    def paved_rings(self) -> list:
        """``[(lat, lon) ring arrays, outer first]`` of every row-110 pavement."""
        return [
            [np.array([(n[0], n[1]) for n in ring]) for ring in p.rings if len(ring) >= 3]
            for p in self.pavements
        ]


def _f(tok, i, default=0.0):
    try:
        return float(tok[i])
    except (IndexError, ValueError):
        return default


def _i(tok, i, default=0):
    try:
        return int(float(tok[i]))
    except (IndexError, ValueError):
        return default


def _node(tok):
    """``(lat, lon, ctl_lat, ctl_lon, line, light)`` of a 111..116 row."""
    code = int(tok[0])
    bez = code in (112, 114, 116)
    lat, lon = float(tok[1]), float(tok[2])
    if bez:
        clat, clon = float(tok[3]), float(tok[4])
        rest = tok[5:]
    else:
        clat = clon = None
        rest = tok[3:]
    line = light = 0
    for t in rest:
        try:
            v = int(t)
        except ValueError:
            continue
        if v >= 101 and v < 200:
            light = v
        elif line == 0:
            line = v
    return code, (lat, lon, clat, clon, line, light)


def read(path: str, icao: str | None = None) -> dict:
    """``{icao: Airport}`` of the airports in ``path`` (only ``icao`` when given)."""
    out: dict[str, Airport] = {}
    ap: Airport | None = None
    feat: Pavement | None = None
    ring: list = []
    want = icao.upper() if icao else None
    last_stand: Stand | None = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            tok = raw.split()
            if not tok:
                continue
            try:
                code = int(tok[0])
            except ValueError:
                continue
            if code in (1, 16, 17):
                ap = None
                feat = None
                ident = tok[4] if len(tok) > 4 else "?"
                if want is None or ident.upper() == want:
                    ap = Airport(ident, " ".join(tok[5:]), _f(tok, 1), code)
                    out[ident] = ap
                continue
            if code == 99:
                ap = None
                continue
            if ap is None:
                continue
            if 111 <= code <= 116 and feat is not None:
                ncode, node = _node(tok)
                ring.append(node)
                if ncode in (113, 114, 115, 116):
                    closed = ncode in (113, 114)
                    feat.rings.append(geo.flatten_nodes(ring, closed))
                    feat.closed.append(closed)
                    ring = []
                continue
            feat = None
            ring = []
            if code == 100 and len(tok) >= 26:
                ends = tuple(
                    RunwayEnd(
                        tok[8 + 9 * k],
                        _f(tok, 9 + 9 * k),
                        _f(tok, 10 + 9 * k),
                        _f(tok, 11 + 9 * k),
                        _f(tok, 12 + 9 * k),
                        _i(tok, 13 + 9 * k),
                        _i(tok, 14 + 9 * k),
                        _i(tok, 15 + 9 * k),
                        _i(tok, 16 + 9 * k),
                    )
                    for k in (0, 1)
                )
                ap.runways.append(
                    Runway(
                        _f(tok, 1), _i(tok, 2), _i(tok, 3), _i(tok, 5), _i(tok, 6), _i(tok, 7), ends
                    )
                )
            elif code == 102:
                ap.helipads.append(Point(code, _f(tok, 2), _f(tok, 3), _f(tok, 4), tok[1:]))
            elif code in (110, 120, 130):
                kind = {110: "pavement", 120: "line", 130: "boundary"}[code]
                name = " ".join(tok[4:]) if code == 110 else " ".join(tok[1:])
                feat = Pavement(kind, _i(tok, 1) if code == 110 else 0, name, [], [])
                {"pavement": ap.pavements, "line": ap.lines, "boundary": ap.boundaries}[
                    kind
                ].append(feat)
            elif code == 20:
                ap.signs.append(
                    Point(
                        code,
                        _f(tok, 1),
                        _f(tok, 2),
                        _f(tok, 3),
                        tok[4:],
                        tok[6] if len(tok) > 6 else "",
                    )
                )
            elif code == 21:
                ap.light_objects.append(
                    Point(code, _f(tok, 1), _f(tok, 2), _f(tok, 4), tok[3:], " ".join(tok[6:]))
                )
            elif code == 18:
                ap.beacons.append(Point(code, _f(tok, 1), _f(tok, 2), 0.0, tok[3:]))
            elif code == 19:
                ap.windsocks.append(Point(code, _f(tok, 1), _f(tok, 2), 0.0, tok[3:]))
            elif code == 1300:
                last_stand = Stand(
                    _f(tok, 1),
                    _f(tok, 2),
                    _f(tok, 3),
                    tok[4] if len(tok) > 4 else "",
                    tok[5] if len(tok) > 5 else "",
                    " ".join(tok[6:]),
                )
                ap.stands.append(last_stand)
                continue
            elif code == 1301 and last_stand is not None:
                last_stand.width_class = tok[1] if len(tok) > 1 else ""
                last_stand.operation = tok[2] if len(tok) > 2 else ""
                last_stand.airlines = " ".join(tok[3:])
            elif code == 15:
                ap.stands.append(
                    Stand(_f(tok, 1), _f(tok, 2), _f(tok, 3), "legacy", "", " ".join(tok[4:]))
                )
            elif code == 1500:
                ap.jetways.append(Point(code, _f(tok, 1), _f(tok, 2), _f(tok, 3), tok[4:]))
            elif code == 1201 and len(tok) >= 5:
                ap.taxi_nodes[_i(tok, 4)] = (_f(tok, 1), _f(tok, 2), tok[3])
            elif code in (1202, 1206) and len(tok) >= 5:
                ap.taxi_edges.append(
                    {
                        "a": _i(tok, 1),
                        "b": _i(tok, 2),
                        "dir": tok[3],
                        "cls": tok[4] if code == 1202 else "vehicle",
                        "name": " ".join(tok[5:]),
                        "zones": [],
                    }
                )
            elif code == 1204 and ap.taxi_edges:
                ap.taxi_edges[-1]["zones"].append((tok[1], tok[2] if len(tok) > 2 else ""))
            elif code == 1302 and len(tok) >= 2:
                ap.meta[tok[1]] = " ".join(tok[2:])
            if code != 1301:
                last_stand = None
    return out


def runway_geometry(rwy: Runway, frame: geo.Frame) -> dict:
    """Local geometry of a runway: ends, unit axis, length, the paved
    rectangle and each landing threshold (displaced thresholds applied)."""
    a = frame.en(rwy.ends[0].lat, rwy.ends[0].lon)
    b = frame.en(rwy.ends[1].lat, rwy.ends[1].lon)
    L = float(np.linalg.norm(b - a))
    axis = (b - a) / L if L > 0 else np.array([0.0, 1.0])
    thr = [a + axis * rwy.ends[0].displaced_m, b - axis * rwy.ends[1].displaced_m]
    return {
        "a": a,
        "b": b,
        "axis": axis,
        "length": L,
        "rect": geo.rect((a + b) / 2, axis, L / 2, rwy.width_m / 2),
        "thr": thr,
        "mid": (a + b) / 2,
    }


def line_segments(ap: Airport, frame: geo.Frame):
    """Every linear-feature and pavement-edge segment: ``(A (k,2), B (k,2),
    line (k,), light (k,), feature_index (k,))``.  The codes are those of the
    segment's first node."""
    A, B, LN, LT, FI = [], [], [], [], []
    for fi, f in enumerate(ap.lines + ap.pavements):
        for ring, closed in zip(f.rings, f.closed, strict=False):
            if len(ring) < 2:
                continue
            arr = np.array([(p[0], p[1]) for p in ring])
            en = frame.en(arr[:, 0], arr[:, 1])
            codes = np.array([(p[2] if len(p) > 2 else 0, p[3] if len(p) > 3 else 0) for p in ring])
            k = len(ring) if closed else len(ring) - 1
            idx = np.arange(k)
            A.append(en[idx])
            B.append(en[(idx + 1) % len(ring)])
            LN.append(codes[idx, 0])
            LT.append(codes[idx, 1])
            FI.append(np.full(k, fi))
    if not A:
        z = np.zeros((0, 2))
        return z, z, np.zeros(0, int), np.zeros(0, int), np.zeros(0, int)
    return (
        np.concatenate(A),
        np.concatenate(B),
        np.concatenate(LN).astype(int),
        np.concatenate(LT).astype(int),
        np.concatenate(FI),
    )


LINE_NAMES = {
    1: "taxiway centreline",
    2: "broken yellow (misc boundary)",
    3: "taxiway edge (double solid)",
    4: "runway hold (Pattern A)",
    5: "other hold (Pattern C)",
    6: "ILS hold (Pattern B)",
    7: "ILS critical-area centreline",
    8: "wide broken single",
    9: "wide broken double",
    20: "white solid (road)",
    21: "white chequerboard",
    22: "white broken (road)",
}
LIGHT_NAMES = {
    101: "taxiway centreline (green)",
    102: "taxiway edge (blue)",
    103: "hold short (amber)",
    104: "hold short flashing (amber)",
    105: "lead-on/off (green/amber)",
    106: "boundary (red)",
    107: "green unidirectional",
    108: "green/amber unidirectional",
}
LIGHT_OBJECT_NAMES = {
    1: "VASI",
    2: "PAPI-4L",
    3: "PAPI-4R",
    4: "shuttle PAPI",
    5: "tri-colour VASI",
    6: "runway guard (wig-wag)",
    7: "APAPI-L",
    8: "APAPI-R",
}


def base_line(code: int) -> int:
    """Black-bordered 51..59 read as their plain 1..9 meaning."""
    return code - 50 if 51 <= code <= 59 else code


def sign_size(p: Point) -> int:
    try:
        return int(p.fields[1])
    except (IndexError, ValueError):
        return 0


def wingspan_m(width_class: str, equipment: str = "") -> float:
    """Upper wingspan bound of an ICAO width class (Annex 14 Table 1-1)."""
    spans = {"A": 15.0, "B": 24.0, "C": 36.0, "D": 52.0, "E": 65.0, "F": 80.0}
    if width_class.upper() in spans:
        return spans[width_class.upper()]
    eq = equipment.lower()
    if "heavy" in eq:
        return 65.0
    if "jets" in eq:
        return 36.0
    if "turboprops" in eq:
        return 24.0
    return 15.0


def stand_clearance_m(span: float) -> float:
    """ICAO Annex 14 §3.13.7 wingtip clearance at a stand."""
    return 3.0 if span <= 24.0 else (4.5 if span <= 36.0 else 7.5)


__all__ = [
    "read",
    "Airport",
    "Runway",
    "RunwayEnd",
    "Pavement",
    "Point",
    "Stand",
    "runway_geometry",
    "line_segments",
    "LINE_NAMES",
    "LIGHT_NAMES",
    "base_line",
    "sign_size",
    "wingspan_m",
    "stand_clearance_m",
]

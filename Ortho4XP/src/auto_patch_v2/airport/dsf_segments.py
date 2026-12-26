"""THE ROAD NETWORK OF A DSF: its segments, read off the binary (spec
``docs/specs/2123.md`` B1 (c) / B5), and THE ROADS X-PLANE DRAWS on a tile.

:func:`read_network` reads every segment -- junction to junction -- as
arrays, :func:`read_segments` those whose box meets a lon/lat box as rows:
the network definition, subtype and points, the two end junctions carrying
their stacking LEVEL (X-Plane's "0 on the ground, 1, 2 ... for
overpasses"), shape points ``None``.  No DSFTool: a
road pack's text dump is 160-180 MB for a tile, its binary decodes in
about a second.  Read by ``planar/road_bridge_pack`` (does the pack
already draw a mapped road bridge?), by ``airport/exclusion`` (the roads
of lower packs this pack's objects stand in) and by
``tools/drawn_site_roads`` (the roads X-Plane draws at a site).

:func:`network_dsfs` lists a tile's DSFs in X-Plane's load order.  Pure:
reads files, writes nothing.
"""
from __future__ import annotations

import dataclasses as _dc
import glob
import os
import struct

import numpy as np

from . import dsf_commands as _cmds

__all__ = ["Network", "network_dsfs", "read_network", "read_segments"]

_POOL32, _SCALE32, _NETS = b"23OP", b"23CS", b"WTEN"
_DEFN = b"NFED"
#: a 32-bit coordinate spans its scale in this many steps
_STEPS = 4294967295.0


def network_dsfs(custom_scenery: str, tile: str, packs=()) -> list[tuple[str, str]]:
    """``(pack name, DSF)`` of every enabled pack with a DSF on ``tile``,
    load order, the global scenery last; a pack named in ``packs`` (a
    folder: the lane's written copy) is read from there."""
    import O4_Scenery_Packs as SP
    over = {os.path.basename(p.rstrip("/")): p for p in packs}
    out = []
    for name in SP.load_order(custom_scenery):
        root = over.get(name, os.path.join(custom_scenery, name))
        got = sorted(glob.glob(os.path.join(glob.escape(SP.earth_nav_data(root)), "*",
                                            f"{tile}.dsf")))
        if got:
            out.append((name, got[0]))
    xp = os.path.dirname(custom_scenery.rstrip("/"))
    for g in sorted(glob.glob(os.path.join(glob.escape(xp), "Global Scenery", "*",
                                           "Earth nav data", "*", f"{tile}.dsf"))):
        out.append((os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(g)))), g))
    return out


def _pool32(buf: bytes, at: int) -> np.ndarray:
    """The ``(planes, points)`` uint32 table of the ``PO32`` atom whose
    body starts at ``at``: each plane stored raw, differenced (code bit 1),
    run-length coded (bit 2) or both."""
    count, planes = struct.unpack_from("<IB", buf, at)
    at += 5
    out = np.zeros((planes, count), dtype="<u4")
    for k in range(planes):
        code = buf[at]
        at += 1
        got, parts = 0, []
        while code & 2 and got < count:
            n = buf[at] & 127
            if buf[at] & 128:
                parts.append(np.full(n, struct.unpack_from("<I", buf, at + 1)[0], "<u4"))
                at += 5
            else:
                parts.append(np.frombuffer(buf, "<u4", n, at + 1))
                at += 1 + 4 * n
            got += n
        if not code & 2:
            parts.append(np.frombuffer(buf, "<u4", count, at))
            at += 4 * count
        if parts:
            col = np.concatenate(parts)[:count]
            out[k] = np.cumsum(col, dtype="<u4") if code & 1 else col
    return out


def _tables(buf: bytes, top: list) -> tuple[list, list, bytes]:
    """``([(planes, scales)] of the 32-bit pools, network definitions,
    command stream)`` of a DSF."""
    pools, scales, nets, cmds = [], [], [], b""
    for aid, off, length in top:
        if aid == _cmds._CMDS:
            cmds = buf[off + 8:off + length]
            continue
        if aid not in (_cmds._GEOD, _DEFN):
            continue
        for kid, koff, klen in _cmds.atoms(buf, off + 8, off + length):
            if kid == _POOL32:
                pools.append(_pool32(buf, koff + 8))
            elif kid == _SCALE32:
                scales.append(struct.unpack_from(f"<{(klen - 8) // 4}f", buf, koff + 8))
            elif kid == _NETS:
                nets = [s.decode("utf-8", "replace")
                        for s in buf[koff + 8:koff + klen].split(b"\0")[:-1]]
    return list(zip(pools, scales, strict=False)), nets, cmds


def _chains(cmds: bytes) -> tuple[np.ndarray, list]:
    """The network chains of a command stream: ``(n, 5)`` rows ``pool,
    definition, subtype, first, last`` of index ranges, and the rare
    chains given point by point ``(pool, definition, subtype, indices)``."""
    pool = offset = definition = subtype = 0
    ranges, listed = [], []
    at, end = 0, len(cmds)
    while at < end:
        c = cmds[at]
        at += 1
        if c == 10:
            a, b = struct.unpack_from("<HH", cmds, at)
            ranges += (pool, definition, subtype, offset + a, offset + b)
            at += 4
            continue
        size = _cmds._operand_bytes(cmds, at, c)
        if size is None:
            break
        if c == _cmds._POOL_SELECT:
            pool = struct.unpack_from("<H", cmds, at)[0]
        elif c == 2:
            offset = struct.unpack_from("<I", cmds, at)[0]
        elif c in (3, 4, 5):
            definition = int.from_bytes(cmds[at:at + size], "little")
        elif c == 6:
            subtype = cmds[at]
        elif c in (9, 11):
            idx = np.frombuffer(cmds, "<u2" if c == 9 else "<u4", cmds[at], at + 1).astype(np.int64)
            listed.append((pool, definition, subtype, idx + (offset if c == 9 else 0)))
        at += size
    return np.array(ranges, dtype=np.int64).reshape(-1, 5), listed


@_dc.dataclass(frozen=True)
class Network:
    """The segments of a DSF: segment ``i`` runs over the points
    ``start[i]:start[i + 1]`` of ``xy`` (lon, lat); ``level`` holds its two
    end junctions' levels, ``kind`` its (definition, subtype)."""

    nets: tuple[str, ...]
    kind: np.ndarray
    level: np.ndarray
    start: np.ndarray
    xy: np.ndarray

    def within(self, box) -> np.ndarray:
        """The segments whose own box meets ``box`` ``(w, s, e, n)``."""
        if not len(self.kind):
            return np.zeros(0, dtype=np.int64)
        w, s, e, n = box
        lo = np.minimum.reduceat(self.xy, self.start[:-1])
        hi = np.maximum.reduceat(self.xy, self.start[:-1])
        return np.flatnonzero((lo[:, 0] <= e) & (hi[:, 0] >= w)
                              & (lo[:, 1] <= n) & (hi[:, 1] >= s))


def read_network(dsf_path: str) -> Network:
    """Every segment of a DSF's road network, junction to junction.
    ``ValueError`` when the file is not a DSF this reads."""
    import O4_DSF_Header as _DSFH
    buf = _DSFH.dsf_bytes(dsf_path)
    if not buf:
        raise ValueError(f"{dsf_path}: not a readable DSF")
    try:
        pools, nets, cmds = _tables(buf, _cmds.atoms(buf, 12, len(buf) - _cmds._FOOTER))
        ranges, listed = _chains(cmds) if nets else (np.zeros((0, 5), dtype=np.int64), [])
    except (IndexError, struct.error) as exc:
        raise ValueError(f"{dsf_path}: {exc}") from exc
    kinds, levels, sizes, points = [], [], [], []
    for p, (table, sc) in enumerate(pools):
        if table.shape[0] < 4 or not table.shape[1]:
            continue
        rows = ranges[(ranges[:, 0] == p) & (ranges[:, 4] <= table.shape[1])]
        size = rows[:, 4] - rows[:, 3]
        idx = np.repeat(rows[:, 3] - np.cumsum(size) + size, size) + np.arange(size.sum())
        kind = np.repeat(rows[:, 1:3], size, axis=0)
        chain = np.repeat(np.arange(len(rows)), size)
        for k, (q, d, sub, more) in enumerate(listed):
            if q == p:
                idx = np.append(idx, more)
                kind = np.append(kind, np.tile((d, sub), (len(more), 1)), axis=0)
                chain = np.append(chain, np.full(len(more), len(rows) + k))
        # a junction id ends one segment and begins the next of its chain
        stops = np.flatnonzero(table[3][idx])
        a, b = stops[:-1], stops[1:]
        same = chain[a] == chain[b]
        a, b = a[same], b[same]
        n = b - a + 1
        at = idx[np.repeat(a - np.cumsum(n) + n, n) + np.arange(n.sum())]
        lon, lat, lev = (table[k].astype(float) / _STEPS * sc[2 * k] + sc[2 * k + 1]
                         for k in range(3))
        kinds.append(kind[a])
        levels.append(np.round(np.column_stack([lev[idx[a]], lev[idx[b]]])))
        sizes.append(n)
        points.append(np.column_stack([lon[at], lat[at]]))
    if not sizes:
        return Network(tuple(nets), np.zeros((0, 2), dtype=np.int64), np.zeros((0, 2)),
                       np.zeros(1, dtype=np.int64), np.zeros((0, 2)))
    return Network(tuple(nets), np.concatenate(kinds), np.concatenate(levels),
                   np.concatenate([[0], np.cumsum(np.concatenate(sizes))]),
                   np.concatenate(points))


def read_segments(dsf_path: str, box) -> list[tuple]:
    """The segments ``(net, subtype, [(lon, lat, level), ...])`` of a DSF
    whose own box meets ``box`` ``(w, s, e, n)`` (:func:`read_network`)."""
    got = read_network(dsf_path)
    out = []
    for i in got.within(box).tolist():
        d, sub = got.kind[i].tolist()
        pts = [(x, y, None) for x, y in got.xy[got.start[i]:got.start[i + 1]].tolist()]
        pts[0] = (*pts[0][:2], float(got.level[i, 0]))
        pts[-1] = (*pts[-1][:2], float(got.level[i, 1]))
        out.append((got.nets[d] if d < len(got.nets) else "?", sub, pts))
    return out

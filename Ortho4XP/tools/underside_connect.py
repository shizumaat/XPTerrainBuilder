"""THE FULL-GEOMETRY GROUPS CENSUS (owner RULINGS 2026-12-08n (1), 12-08l,
12-08o; owner 2026-12-08T14:27Z/14:32Z: this round identifies the groups;
lane lb12r2f; library of ``tools/underside_census.py --connect``).  Reads
only; seats nothing.

Per capture, the footprint view's groups joined on full geometry by the
engine's own pass (``airport/full_links._joined``: bridges -- thin,
animated, below-grade components -- by the padded-box gap test of 12-07a
(6)), with the group records and attach verdicts re-derived as
``v2_solve_replay --from classify`` does (``underside_frame._rederive``;
to name the PIECES: ``building`` records with no floor of their own; the
SEEDS: those with one):

* groups before and after, joins, links, and the pass's wall time;
* every piece that now joins another group: the group it joins (its seed
  or not, its files) and the bridge files on the way;
* every piece still separate (owner RULINGS 2026-12-08p: it sits on its
  own ground; those drawn more than the ground bar over their zero first,
  for the owner): its rule (``zero``: near its anchor, its authored zero
  on our ground; ``free``: far, its own underside), its height over its
  family's zero line,
  its gap to the nearest component of another group (boxes; a part's own
  outline where the boxes meet; plan and height), and the placements outside the plan it touches
  (``full_links.supports``: stock library, several anchors);
* SUSPECT JOINS: a joined group holding two or more seeds -- two
  buildings made one through bridges -- with the seeds' own gap and the
  bridge files, for a sim / visual check.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import collections
import pickle
import time

import numpy as np

__all__ = ["connect_of", "connect_lines"]

#: how far the census looks for a separate piece's nearest neighbour (m)
NEAR_M = 30.0


def _gap(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Box gaps (m) of box ``a`` to the rows ``b`` (``e0 n0 e1 n1 y0 y1``)."""
    d = [np.maximum(np.maximum(a[k] - b[:, k + 2 if k < 2 else 5],
                               b[:, k] - a[k + 2 if k < 2 else 5]), 0.0) for k in (0, 1, 4)]
    return np.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)


def connect_of(path: str) -> dict:
    """The groups census of one capture (module doc)."""
    import shapely
    from auto_patch_v2.airport import frame_entry as _fe
    from auto_patch_v2.airport import full_links as _fl
    from auto_patch_v2.airport import group_record as _grec
    from auto_patch_v2.airport.group_frame import pid_p
    from auto_patch_v2.airport.obj8 import ResourceCache
    from auto_patch_v2.law import Law
    from underside_frame import _rederive
    with open(path, "rb") as fh:
        cap = pickle.load(fh)
    icao, airport = cap["icao"], cap["airport"]
    del cap
    law = Law.for_airport(icao)
    airport = _rederive(airport, law, bridged=False)
    recs, st = _grec.build(airport, law)
    att = st["attach"]
    part = airport.partition
    fv = part.footprint
    cache = ResourceCache(law.tables.structures.basin.min_solid_thickness_m, _fe.quantum(law))
    t0 = time.perf_counter()
    got, js = _fl._joined(airport, law, cache)
    wall = round(time.perf_counter() - t0, 2)
    view_gid = dict(zip(fv.pids.tolist(), fv.gids.tolist(), strict=True))
    rec_of = {int(q): r for r in recs for q in r.pids}
    res_of = {int(p.pid): m.resource.rsplit("/", 1)[-1] for u in part.units
              for m in u.members for p in m.parts}
    bx, pairs = js["box"], js["pairs"]
    # every box's member file (a bridge's: its member's)
    files = []
    for u in part.units:
        for m in u.members:
            if not m.parts or m.origin is None or m.parts[0].pid not in view_gid:
                continue
            cb = _fl._comp_boxes(cache, m.authored_path)
            if cb is not None:
                files.extend([m.resource.rsplit("/", 1)[-1]] * len(cb))
    joined_of = {g: got.get(g, g) for g in set(view_gid.values()) if g >= 0}
    before = len(joined_of)
    after = len(set(joined_of.values()))
    # the group records by view gid (a record is a view group after cuts)
    by_view: dict[int, set] = collections.defaultdict(set)
    for q, r in rec_of.items():
        if view_gid.get(q, -1) >= 0:
            by_view[view_gid[q]].add(r.gid)
    seed_view = {g for g, rs in by_view.items() if any(att.get(x) == "seed" for x in rs)}
    piece_view = {g for g, rs in by_view.items()
                  if any(not isinstance(att.get(x, "seed"), str) for x in rs)
                  and g not in seed_view}
    members_of = collections.defaultdict(list)
    for g, to in joined_of.items():
        members_of[to].append(g)
    files_of = collections.defaultdict(collections.Counter)
    for q, g in view_gid.items():
        if g >= 0 and q in res_of:
            files_of[g][res_of[q]] += 1
    # bridges on the links, by joined group
    bridge_files = collections.defaultdict(collections.Counter)
    gid_box = np.array([view_gid.get(int(q), -1) if q >= 0 else -1 for q in bx.pid])
    for a, b in pairs.tolist():
        for x, y in ((a, b), (b, a)):
            if bx.pid[x] < 0 and gid_box[y] >= 0:
                bridge_files[joined_of[int(gid_box[y])]][files[x]] += 1

    p_of, u_of = pid_p(airport)
    base = {int(p.pid): float(p.base_y) for u in part.units for m in u.members
            for p in m.parts}

    sh_all = _fl._ring_shapes(airport, rec_of)

    def top(c: collections.Counter, n: int = 3) -> list:
        return [f for f, _k in c.most_common(n)]
    joins, alone = [], []
    tree = shapely.STRtree(shapely.box(bx.b[:, 0], bx.b[:, 1], bx.b[:, 2], bx.b[:, 3]))
    sep_shapes = {}
    for g in sorted(piece_view):
        to = joined_of.get(g, g)
        rs = sorted(by_view[g])
        v = next((att[x] for x in rs if not isinstance(att.get(x, "seed"), str)), None)
        r0 = next(r for r in recs if r.gid == rs[0])
        ps = [q for q, x in view_gid.items() if x == g]
        u = collections.Counter(u_of[q] for q in ps if q in u_of).most_common(1)[0][0]
        pu = next(p_of[q] for q in ps if u_of.get(q) == u)
        low = min(base[q] + p_of[q] - pu for q in ps if q in base)
        row = {"gid": g, "records": rs, "rule": None if v is None else v.rule,
               "files": top(files_of[g]), "at": r0.at,
               "over_zero": round(low + float(part.units[u].agl_m), 2)}
        if len(members_of[to]) > 1:
            host = [h for h in members_of[to] if h != g]
            hs = sorted(host, key=lambda h: (h not in seed_view, -sum(files_of[h].values())))
            row.update({"to": to, "host": hs[0], "host_seed": hs[0] in seed_view,
                        "host_files": top(files_of[hs[0]]), "with": len(members_of[to]),
                        "bridges": top(bridge_files[to])})
            joins.append(row)
            continue
        mine = np.nonzero(gid_box == g)[0]
        if not len(mine):
            continue
        b = bx.b[mine]
        u = np.array([b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max(),
                      b[:, 4].min(), b[:, 5].max()])
        near = tree.query(shapely.box(u[0] - NEAR_M, u[1] - NEAR_M, u[2] + NEAR_M,
                                      u[3] + NEAR_M))
        # what can touch it: another group's linking parts (a ground sheet
        # links nothing, 12-02a (1))
        near = near[(gid_box[near] >= 0) & (gid_box[near] != g) & bx.node[near]]
        gaps = _gap(u, bx.b[near]) if len(near) else np.zeros(0)
        # a part is read by its own outline where the boxes meet (module doc)
        sh = sh_all
        own = [sh[q] for q in ps if q in sh]
        if own:
            mine_s = shapely.union_all(own)
            for t, x in enumerate(near.tolist()):
                q = int(bx.pid[x])
                if q >= 0 and q in sh and gaps[t] < NEAR_M:
                    dy = max(0.0, u[4] - bx.b[x, 5], bx.b[x, 4] - u[5])
                    gaps[t] = max(gaps[t], float(np.hypot(sh[q].distance(mine_s), dy)))
        k = int(np.argmin(gaps)) if len(gaps) else -1
        row.update({"gap": None if k < 0 else round(float(gaps[k]), 2),
                    "nearest": None if k < 0 else files[int(near[k])]})
        sep_shapes[g] = ((u[0], u[1], u[2], u[3]), u[4], u[5])
        alone.append(row)
    held = _fl.supports(airport, cache, law, sep_shapes)
    for row in alone:
        row["held_by"] = sorted({h[3] for h in held.get(row["gid"], ())})[:3]
    suspect = []
    for to, gs in members_of.items():
        seeds = [g for g in gs if g in seed_view]
        if len(seeds) < 2:
            continue
        geo = {g: [sh_all[q] for q, x in view_gid.items() if x == g and q in sh_all]
               for g in seeds}
        gap = float("inf")
        for g in seeds:
            if not geo[g]:
                continue
            t = shapely.STRtree(geo[g])
            for h in seeds:
                if h > g and geo[h]:
                    _i, d = t.query_nearest(geo[h], return_distance=True, all_matches=False)
                    gap = min(gap, float(np.min(d)))
        suspect.append({"to": to, "groups": len(gs), "seeds": len(seeds),
                        "seed_gap": round(gap, 2),
                        "seed_files": [top(files_of[g], 1)[0] for g in seeds[:6]],
                        "bridges": top(bridge_files[to], 4)})
    return {"icao": icao, "groups_before": before, "groups_after": after,
            "joined": len(got), "links": js["links"], "bridges": js["bridges"],
            "parts": js["parts"], "seconds": wall, "pieces": len(piece_view),
            "bar_m": _grec.GROUND_BAR_M,
            "joins": joins, "alone": alone,
            "suspect": sorted(suspect, key=lambda x: -x["groups"])}


def _alone(x: dict) -> str:
    return (f"    g{x['gid']} {x['rule']} over zero {x['over_zero']} gap {x['gap']} m to "
            f"{x['nearest']} held by {x['held_by'] or '-'} @{x['at']} {x['files']}")


def connect_lines(res: dict) -> list[str]:
    """The census's printed tables (module doc)."""
    j, a = res["joins"], res["alone"]
    out = [f"== {res['icao']}: groups {res['groups_before']} -> {res['groups_after']} "
           f"({res['joined']} joined; {res['links']} links over {res['bridges']} "
           f"bridges and {res['parts']} parts; {res['seconds']} s); pieces {res['pieces']}: "
           f"joined {len(j)}, still separate {len(a)} (held by a placement outside the "
           f"plan {sum(1 for x in a if x['held_by'])})"]
    out.append(f"  SUSPECT JOINS (two or more seeds made one): {len(res['suspect'])}")
    for x in res["suspect"][:40]:
        out.append(f"    g{x['to']} {x['groups']} groups, {x['seeds']} seeds, seeds' plan gap "
                   f"{x['seed_gap']} m; seeds {x['seed_files']}; bridges {x['bridges']}")
    out.append("  PIECES JOINED (piece -> host):")
    for x in j:
        out.append(f"    g{x['gid']} {x['rule']} -> g{x['host']} "
                   f"{'seed' if x['host_seed'] else 'group'} ({x['with']} groups) via "
                   f"{x['bridges']} @{x['at']} {x['files']} -> {x['host_files']}")
    bar = res["bar_m"]
    up = sorted((x for x in a if x["over_zero"] > bar), key=lambda x: -x["over_zero"])
    out.append(f"  STILL SEPARATE, DRAWN MORE THAN {bar} m OVER ITS ZERO "
               f"(12-08p: on its own ground, apart from its neighbours): {len(up)}")
    out.extend(_alone(x) for x in up)
    down = sorted((x for x in a if x["over_zero"] < -bar), key=lambda x: x["over_zero"])
    out.append(f"  STILL SEPARATE, DRAWN MORE THAN {bar} m UNDER ITS ZERO (its zero on "
               f"our ground sinks it that far): {len(down)}")
    out.extend(_alone(x) for x in down)
    rest = sorted((x for x in a if -bar <= x["over_zero"] <= bar), key=lambda x: -x["over_zero"])
    out.append(f"  STILL SEPARATE, AT ITS ZERO: {len(rest)}")
    out.extend(_alone(x) for x in rest)
    return out

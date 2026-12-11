"""THE PADS OF RECORD THAT ARE CONSTANTS BEFORE STAGE 2 (spec
``groundside-perlevel-pads-spec-20261212.md`` §3 D1; owner RULINGS
2026-12-11a (6) step 4, 2026-12-11c (1)).

A held block (``registries.held`` with a predicted datum), its underside
slices and its landings (``registries.landings``) are fixed by the airside
solve's stage 1: the block at its datum column, every landing at the
block's level plus its own ``y`` (a slice's ``y_lo``).  :func:`level_pads`
READS them -- it derives nothing: one record per pad with its block, its
owning group where the slicer named one, its ``y``, its flat faces (banks,
collars and strips are no level) and its predicted level.  Read by the road
ramp's pad-exit seeds (``airport/pad_exits``, ``airport/deck_ends``) and by
the between-stage shift (``constraints/agp_level``).  Nothing here names an
airport.
"""
from __future__ import annotations

import typing as _t

__all__ = ["LevelPad", "PAD_SEED_PREFIX", "level_pads", "pad_seed_id"]

#: the seed id a pad exit's ramp carries (``deck_end_seeds``' ``stacks``):
#: ``pad:<block ref>`` -- the block whose stage-1 level moves it
PAD_SEED_PREFIX = "pad:"


def pad_seed_id(block: str) -> str:
    """The ramp-seed id of a pad of ``block``."""
    return f"{PAD_SEED_PREFIX}{block}"


class LevelPad(_t.NamedTuple):
    """One pad of record: ``ref`` (the flat level's base ref), ``block``
    (the held block it stands on, itself for a block), ``gid`` (the
    slicer's group, ``None`` unnamed), ``y`` over the block's datum, its
    flat face ids and ``level`` = the block's ``datum_pred`` + ``y``."""

    ref: str
    block: str
    gid: "int | None"
    y: float
    faces: tuple[int, ...]
    level: float


def level_pads(planar: _t.Any) -> tuple[LevelPad, ...]:
    """Every pad of record a stage-1 block fixes (module doc), in ref
    order; a pad with no flat face on the map is left out."""
    from .planar import level_pad_ref
    reg = getattr(planar, "registries", None)
    if reg is None:
        return ()
    rec: dict[str, tuple[str, "int | None", float]] = {}
    for ref, hb in reg.held.items():
        if hb.get("datum_pred") is not None:
            rec[str(ref)] = (str(ref), None, 0.0)
    for ref, lr in reg.landings.items():
        blk = str(lr.get("block"))
        if (reg.held.get(blk) or {}).get("datum_pred") is None:
            continue
        y = lr.get("y_lo") if lr.get("kind") == "low_level" else lr.get("y")
        if y is None:
            continue
        g = lr.get("gid")
        rec[str(ref)] = (blk, None if g is None else int(g), float(y))
    faces: dict[str, list[int]] = {}
    for fid, f in planar.faces.items():
        k = level_pad_ref(f.ref)
        if k in rec:
            faces.setdefault(k, []).append(int(fid))
    return tuple(LevelPad(k, b, g, y, tuple(sorted(faces[k])),
                          float(reg.held[b]["datum_pred"]) + y)
                 for k, (b, g, y) in sorted(rec.items()) if k in faces)

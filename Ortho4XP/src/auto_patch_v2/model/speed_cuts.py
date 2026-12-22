"""THE SPEED CUTS' KILL SWITCHES (#2206, the 2026-11-30 profile): which of
the build's time savers are OFF in this process.  Each is on by default;
``auto_patch/engine_v2.speed_cuts_off`` reads the environment (v2 reads
none), the build installs its answer (``Config.cuts_off``) and the pool
hands it to every worker (``airport/pool``)."""
from __future__ import annotations

import typing as _t

__all__ = ["GEOS_MEMO", "PACK_MEMO", "PROJECTION_IPM", "install", "installed", "on"]

#: ``geom/geos_memo``, ``airport/pack_local`` and ``solve/small_ipm`` (from
#: ``solve/project``)
GEOS_MEMO, PACK_MEMO, PROJECTION_IPM = "geos_memo", "pack_memo", "projection_ipm"

_OFF: list[frozenset[str]] = [frozenset()]


def install(off: _t.Iterable[str]) -> None:
    """``off`` are the cuts this process runs without."""
    _OFF[0] = frozenset(off)


def installed() -> frozenset[str]:
    """What :func:`install` was last given."""
    return _OFF[0]


def on(cut: str) -> bool:
    """Does this process run ``cut``?"""
    return cut not in _OFF[0]

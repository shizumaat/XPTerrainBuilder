"""STAGE 1'S MAP IS BEING DERIVED (master 2026-10-20; #1214 round 7): the one
flag the pieces that are stage 2's read to stay off stage 1's map.

``pipeline/stage_one_map.stage_one_problem`` derives stage 1's map under
:func:`stage_one`; a reader asks :func:`deriving`.  The door-line pads
(``constraints/door_pad``) and a group's lower level
(``planar/group_low``) are stage 2's, priced against stage 1's solved
airside: neither may lead it.

The pack decks go the other way (deck redesign §1, ONE derivation for both
maps): stage 1's map is derived under :func:`from_full`, and its planar
build and its anchors read the FULL map's decks and anchor levels
(:func:`full_map`) — never re-derived on the ribbon-free classification
(KIAH round 3: ``obj24551`` anchored 28.440 on the full map, 28.619 on
stage 1's; a station with no stage-1 twin solved 0.26 m off its deck).
"""
from __future__ import annotations

import contextlib
import typing as _t

__all__ = ["stage_one", "deriving", "from_full", "full_map", "on_full_decks", "full_decks"]

_DERIVING: list[bool] = []
_FULL: list = []
_DECK_LISTENERS: list[_t.Callable[[tuple], None]] = []


@contextlib.contextmanager
def stage_one() -> _t.Iterator[None]:
    """Stage 1's map is derived inside this block."""
    _DERIVING.append(True)
    try:
        yield
    finally:
        _DERIVING.pop()


def deriving() -> bool:
    """Whether stage 1's map is being derived (:func:`stage_one`)."""
    return bool(_DERIVING)


@contextlib.contextmanager
def from_full(pm_full) -> _t.Iterator[None]:
    """Stage 1's map is derived inside this block from ``pm_full``'s decks
    and deck anchors (module doc)."""
    _FULL.append(pm_full)
    try:
        yield
    finally:
        _FULL.pop()


def full_map():
    """The full map stage 1's map is derived from (:func:`from_full`), or
    ``None`` outside one."""
    return _FULL[-1] if _FULL else None


@contextlib.contextmanager
def on_full_decks(fn: _t.Callable[[tuple, tuple], None]) -> _t.Iterator[None]:
    """Inside, ``fn(decks, retaining)`` hears the FULL map's decks and the walls
    of its authored ground the moment its planar stage has made them final
    (:func:`full_decks`; the build hands them to stage 1's derive run ahead,
    ``pipeline/stage_one_ahead``, #2206 item 5)."""
    _DECK_LISTENERS.append(fn)
    try:
        yield
    finally:
        _DECK_LISTENERS.remove(fn)


def full_decks(decks: tuple, retaining: tuple = ()) -> None:
    """The planar stage's decks are final (its structures step): said to the
    listeners when this is the FULL map (never stage 1's own).  A listener
    never raises into the build."""
    if _FULL or _DERIVING:
        return
    for fn in list(_DECK_LISTENERS):
        try:
            fn(tuple(decks), tuple(retaining))
        except Exception:
            pass

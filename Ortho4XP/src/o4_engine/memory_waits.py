"""The steps a parallel run holds for memory, in the run's order (#2101,
#2428).

Until #2101 a heavy step the memory gate refused simply lost its turn: the
next dispatch sweep admitted any later step that fitted, so a 57 GB vector
step (a tile whose history solved seven airports at once) waited behind a
stream of smaller steps for as long as the queue kept feeding them — the
owner's +47+012 sat 50 minutes while KATL, queued later, ran.

This module is the run's book of those waits.  The scheduler
(``o4_engine.parallel``) reads the pending one FIRST IN THE RUN'S ORDER
(#2428, owner 2026-12-10: the tile started first, then the queue's order —
not the order of first refusal) as a RESERVATION: while it waits, no other step with a memory
projection starts unless the memory left over still holds the waiter
(FIFO).  Running steps are never paused; they finish, the run's committed
memory drains, and the waiter is admitted — at the latest when nothing
else holds memory (the scheduler's one-step rule), so a wait is bounded
by the steps already running.

Each wait also carries what the front ends show on the tile's row
(``events.MemoryWait``): the projection, the memory free now, and whose
memory it waits for — the machine's (another application holds it) or
the run's own: either its running steps have booked memory they do not
yet use (the row says how much, owner 2026-11-18), or an older held step reserves the room
(the row names that step: "Waiting behind ...", lane lmemwait 2026-11-17
— the owner saw "needs about 0 GB, 36 GB free" with no cause).  The words
are written here, once, for both apps; the wire shape is unchanged.

Standard library only; no locking (the scheduler holds its own lock).
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["REASON_MACHINE", "REASON_RUN", "MemoryWaits",
           "wait_message"]

#: the step waits for memory the MACHINE does not have free (live check)
REASON_MACHINE = "machine"
#: the step waits for the run's own other steps to give memory back
REASON_RUN = "run"


@dataclass(frozen=True)
class _Wait:
    """One held step: its need, the memory free when last checked
    (gigabytes), the reason code, and for a ``REASON_RUN`` wait what holds
    it — ``behind`` (the reserving step, "+25+055 vector") or the
    ``booked_gb`` the run's running steps booked and do not yet use, with
    the ``kept_gb`` the machine keeps free."""

    needed_gb: float
    free_gb: float
    reason: str
    behind: str = ""
    booked_gb: float = 0.0
    kept_gb: float = 0.0


def wait_message(needed_gb: float, free_gb: float, reason: str,
                 behind: str = "", booked_gb: float = 0.0,
                 kept_gb: float = 0.0) -> str:
    """The sentence a tile's row shows while its step waits: "Waiting for
    memory" (owner 2026-12-02T05:40Z, until #2374 states every term); the
    numbers stay in the build log."""
    return "Waiting for memory"


class MemoryWaits:
    """The run's held steps keyed ``(tile, step_key)``."""

    def __init__(self):
        self._waits: dict = {}     # insertion order = first refusal

    def note(self, key, needed_gb, free_gb, reason, behind="",
             booked_gb=0.0, kept_gb=0.0) -> bool:
        """Record (or refresh) a refusal; True when the step is new here."""
        new = key not in self._waits
        self._waits[key] = _Wait(float(needed_gb), float(free_gb), reason,
                                 behind, float(booked_gb), float(kept_gb))
        return new

    def clear(self, key) -> bool:
        """Forget a step (admitted, or no longer pending); True if held."""
        return self._waits.pop(key, None) is not None

    def first(self, is_pending, rank, eligible=lambda key: True):
        """#2428: ``(key, _Wait)`` of the pending step FIRST in the run's
        order — ``rank(key)`` ascending: the tile started first, then the
        queue — among those ``eligible(key)`` says may reserve, or
        ``None``.  Steps no longer pending (their tile was stopped or
        re-planned) are dropped on the way."""
        for key in [k for k in self._waits if not is_pending(k)]:
            del self._waits[key]
        keys = [k for k in self._waits if eligible(k)]
        if not keys:
            return None
        key = min(keys, key=rank)
        return key, self._waits[key]

    def snapshot(self) -> dict:
        """``{key: _Wait}`` now, for the announcer outside the lock."""
        return dict(self._waits)

    def __contains__(self, key) -> bool:
        return key in self._waits

    def __bool__(self) -> bool:
        return bool(self._waits)

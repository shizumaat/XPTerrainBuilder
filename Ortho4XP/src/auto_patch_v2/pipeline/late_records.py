"""THE LAST STAGE THROUGH ITS RECORDS (stage-cache spec §4b.5; issue #843
step 9b): per pass ``late.cut.<pass>`` and ``late.solve.<pass>``.

``late.cut.<n>``: the :class:`~pipeline.late_stage.LateCut` (the cut
classification, its new cells, its report) and the lines it said.  Keyed on
the classification it was handed, the BASE (the solved map the cut reads: the
base solve's :func:`~pipeline.solve_record.identity`, then the stage before's
record), the airport, the classify rules and the pass's kind.

``late.solve.<n>``: what ``late_stage.late_solve`` returns, stored as what it
adds to that base: the map's changed fields (a table's new and changed entries
alone), the stage's row set and ``cs_full`` as DELTAS over the base's rows in
the columnar codec (RULINGS 2026-10-18e), the ``Solution`` (``z`` a float64
column) and the rest of the report; the cut classification is the cut
record's, re-attached on a hit.  Keyed on the base, the cut's output digest,
the ``Options`` and the pass's kind.  NEVER SERVED WITHOUT ITS CERTIFICATE
(``pipeline/solve_record``) against ``cs_full``.

A hit says the record's lines again, so the log reads as the cold build's.

:class:`LateRecords` is the object ``late_stage.run_last_stages`` takes as
``records``; with none it runs as it always did."""
from __future__ import annotations

import array as _array
import dataclasses as _dc
import pickle
import time
import typing as _t

from ..airport import stage_cache as _store
from . import back_cache as _bc
from . import solve_record as _sr
from .constraint_records import from_delta, kinds_of, set_delta

__all__ = ["LateRecords", "prefix_identity"]

#: the report keys a late record does not store: re-attached on a hit
_ATTACHED = ("cl", "cs", "cs_full", "shape")
_PREFIX_KEYS = ("pm", "airport", "assembly", "strips", "chain")


def prefix_identity(keys: _t.Mapping[str, str | None] | None) -> str | None:
    """One digest naming a prefix run by its records (``PrefixRecord.keys``);
    ``None`` when the run was not cached."""
    if not keys:
        return None
    return _sr.identity(*(keys.get(k) for k in _PREFIX_KEYS))


class _Teed:
    """An ``out`` that also keeps the lines (a miss says them as it runs)."""

    def __init__(self, out: _t.Callable[[str], None]) -> None:
        self.out, self.lines, self.ran = out, [], False

    def __call__(self, m: str) -> None:
        self.lines.append(m)
        self.out(m)


#: a cut is named without its clock and the lines quoting it (#2205)
_CUT_CODEC = _bc.pickle_codec(lambda o: _dc.replace(o[0], wall_s=0.0))


def _map_delta(pm, was) -> dict[str, tuple]:
    """``pm``'s fields that are not ``was``'s own: ``("table", new and changed
    entries, the keys gone)``, or ``("value", v)``."""
    out: dict[str, tuple] = {}
    for f in _dc.fields(pm):
        v, w = getattr(pm, f.name), getattr(was, f.name)
        if v is w:
            continue
        out[f.name] = ("value", v) if not (type(v) is dict and type(w) is dict) else (
            "table", {k: x for k, x in v.items() if k not in w or w[k] is not x and w[k] != x},
            tuple(k for k in w if k not in v))
    return out


def _with_delta(was, delta: _t.Mapping[str, tuple]):
    """:func:`_map_delta`'s map, over ``was``."""
    fields = {}
    for name, rec in delta.items():
        if rec[0] == "value":
            fields[name] = rec[1]
        else:
            fields[name] = {**getattr(was, name), **rec[1]}
            for k in rec[2]:
                del fields[name][k]
    return _dc.replace(was, **fields)


def _late_codec(pm_b, cs_b, cut) -> _bc.Codec:
    base = kinds_of(cs_b)

    def encode(o) -> tuple[bytes, _t.Callable[[], str]]:
        pm, sol, rep, cert, lines = o
        kept = {k: v for k, v in rep.items() if k not in _ATTACHED}
        blob = pickle.dumps({"pm": _map_delta(pm, pm_b), "z": _array.array("d", sol.z),
                             "sol": _dc.replace(sol, z=()), "report": kept,
                             "shape": _dc.replace(rep["shape"], pm=None),
                             "cs": set_delta(rep["cs"], base),
                             "cs_full": set_delta(rep["cs_full"], base),
                             "cert": cert, "lines": lines}, protocol=5)
        z = _array.array("d", sol.z).tobytes()      # the answer, not its clocks (#2205)
        return blob, lambda: _store.value_digest((z, cert))

    def decode(blob: bytes):
        rec = pickle.loads(blob)
        pm = _with_delta(pm_b, rec["pm"])
        rep = {**rec["report"], "cl": cut.cl, "shape": _dc.replace(rec["shape"], pm=pm),
               "cs": from_delta(rec["cs"], base), "cs_full": from_delta(rec["cs_full"], base)}
        return pm, _dc.replace(rec["sol"], z=tuple(rec["z"])), rep, rec["cert"], rec["lines"]
    return _bc.Codec(encode, decode)


class LateRecords:
    """The last stage's records for one build: ``fc`` the build's cache,
    ``inputs`` what every pass reads besides its own (the airport, the
    classify rules, the ``Options``), ``base`` the base solve's identity,
    ``law`` and ``options`` the solve's."""

    def __init__(self, fc: _t.Any, inputs: _t.Mapping[str, str | None], base: str | None,
                 law: _t.Any, options: _t.Any) -> None:
        self.fc, self.inputs, self.base = fc, dict(inputs), base
        self.law, self.options = law, options
        self.passes = 0
        self._cut: str | None = None
        #: the last late solve record's identity (its KEY and output digest;
        #: ``None``: not cached) — how the emit record names the final map
        self.final: str | None = None

    def cut(self, cl, stage: str, run: _t.Callable[[_t.Callable[[str], None]], _t.Any],
            out: _t.Callable[[str], None]):
        """``run(out) -> LateCut`` through ``late.cut.<pass>``."""
        self.passes += 1
        tee = _Teed(out)
        t = time.perf_counter()

        def fn():
            tee.ran = True
            return run(tee), tee.lines
        got = _bc.record(self.fc, f"late.cut.{self.passes}",
                         {**self.inputs, "cl": self.fc.digest(cl), "base": self.base,
                          "stage": stage}, fn, code="late_cut",
                         codec=_CUT_CODEC,
                         as_served=True)     # the next pass digests its cl
        self._cut = got.digest
        cut, lines = got.value
        if not tee.ran:
            for m in lines:
                out(m)
            cut = _dc.replace(cut, wall_s=time.perf_counter() - t)
        return cut

    def solve(self, cut, base: _t.Mapping[str, _t.Any], stage: str,
              run: _t.Callable[[_t.Callable[[str], None]], tuple],
              out: _t.Callable[[str], None]) -> tuple:
        """``run(out) -> (pm, sol, report)`` through ``late.solve.<pass>``, on
        ``base``, the solution it adds to (a hit's report carries this run's
        clock for the cut)."""
        tee = _Teed(out)

        def fn():
            tee.ran = True
            pm, sol, rep = run(tee)
            return pm, sol, rep, _sr.certificate(rep["cs_full"], sol.z, self.law), tee.lines

        def check(o) -> str | None:
            return _sr.refuses(o[3], o[2]["cs_full"], o[1].z, len(o[0].vertices), self.law)
        got = _bc.record(self.fc, f"late.solve.{self.passes}",
                         {**self.inputs, "base": self.base, "cut": self._cut, "stage": stage},
                         fn, code="late_solve", codec=_late_codec(base["pm"], base["cs"], cut),
                         check=check, bypass=_sr.bypass_of(self.options))
        pm, sol, rep, _cert, lines = got.value
        if not tee.ran:
            for m in lines:
                out(m)
            rep["wall_s"] = {**rep["wall_s"], "cut": round(cut.wall_s, 2)}
        self.base = _sr.identity(self.base, got.digest)
        self.final = _sr.identity(got.key, got.digest)
        return pm, sol, rep

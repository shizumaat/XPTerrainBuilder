"""THE LANE JOB GATE — a lane or command-line HEAVY JOB (a capture, a
replay, a rebake replay, a census over captures, a mesh-only tile) takes
its memory on the machine memory ledger before it starts (owner
2026-11-25T18:11Z, after eight lanes' replays and captures — 71 Python
processes, 217 GB — met macOS Jetsam's low-swap kills).

Tile builds already shared the machine (``O4_Machine_Slots`` /
``O4_Machine_Memory``); the lane tools did not: each loaded a capture
(~9-10 GB a process) against the same free memory as every other.  This
module is the same machinery for a whole job — never a second one:

* :func:`admit` waits until ``O4_Machine_Slots.machine_verdict`` admits
  the job's estimate (free memory less every build's outstanding
  reservations, X-Plane's and the app's room, keeping
  ``headroom_gigabytes`` free; nothing new starts under memory pressure),
  printing ONE line a minute (needed GB, free GB, who holds memory), then
  RESERVES it on the ledger for the job's life.  The reservation is an OS
  lock: a crash or kill releases it with the process.
* :func:`_estimate_gigabytes` — the job's MEASURED peak (``ru_maxrss`` of
  its last run, recorded at exit in :func:`_peaks_path`) times
  ``step_memory.RECORDED_PEAK_MARGIN``; with no record, :data:`DEFAULT_GB`.
  A subject may carry what part of the work it runs (``KATL@planar``: a
  replay from its planar stage, #2307): its own record first, then the
  subject's, then the kind's largest.
* LEASES THAT GROW (#2307): a job cannot wait once it runs, so it leases
  its whole predicted peak; a sampler (:data:`SAMPLE_S`) tops the lease up
  (``O4_Machine_Memory.Reservation.top_up``) when the job outgrows its
  prediction, and says once when the machine has no room for more — the
  job goes on; the machine watch (``O4_Machine_Watch``) pauses it if the
  machine then comes under strain, and the job says so when it resumes
  (``O4_Machine_Watch.install_notices``).
* :func:`admit_library` — THE LIBRARY ENTRY (2026-12-09: four scratch
  scripts calling the replay code directly held ~12 GB each with no job
  admission): a process that opens the engine's work pool
  (``auto_patch_v2.airport.pool.WorkPool``) without a job admission of
  its own is admitted as a ``library`` job of its script — waits, holds
  its memory, records its peak — unless the app, a test session, an
  engine session's step, a pool worker or an admitted job already covers
  it.  A spawn worker that re-runs an unguarded script at import (the
  same incident: each worker loaded the capture again) stops there.
* :func:`_admissible_workers` — how many workers of a pool the machine
  admits now: pools are sized by headroom, never by cores alone.
* :func:`_admit_suite_workers` — a TEST SESSION is a heavy job too
  (#2375: the second 2026-12-02 panic had pytest-xdist workers among 41
  Python processes holding 463 GB): its controller trims ``-n`` to the
  workers the machine admits and reserves them before any worker starts,
  at the workers' MEASURED peak (``suite-worker``, recorded by
  :func:`_record_worker_peak` at the end of every dev session; never
  below the owner's 1.5 GB, which workers outgrew to 2.5 GB on 2026-12-09).

SCALE BACK (owner 2026-11-25T18:12Z: "use all available resources, but
… scale back if other apps start"): no fixed floor — an idle machine
admits every job at once; a job that started runs on while the machine
has room — its pools shed workers under pressure
(``auto_patch_v2.airport.pool_slots``), the machine watch pauses it under
strain (newest first) and resumes it when the strain passes — and
every process runs at the dev nice (``o4_dev_nice.pth``) so the owner's
apps win the processors.  A session that set
``O4_Machine_Slots.ENV_UNGATED`` (the test suite) is admitted at once.

Standard library only; recording a peak never raises into a job.
"""
from __future__ import annotations

import atexit
import contextlib
import json
import multiprocessing
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import O4_Machine_Memory as _MEM
import O4_Machine_Slots as _SLOTS
import O4_Machine_Watch as _WATCH
from o4_engine import step_memory as _STEP_MEMORY

__all__ = ["DEFAULT_GB", "ENV_ADMITTED", "admit", "admit_library",
           "admit_process", "claim_lane"]

#: a job's memory before its first recorded peak (gigabytes), by kind.
#: ``capture`` / ``replay``: one ``v2_solve_replay`` process measured at
#: 9-10 GB resident in the 2026-11-25 incident (71 processes, 217 GB) —
#: the upper figure.  ``airport`` (one in-process solve, the harness's
#: patch build) and ``rebake``: the vector step with airports
#: (``o4_engine.step_memory.VECTOR_AIRPORT_DEFAULT_GB``, the 1.0.519
#: run's median per-tile peak rounded up).  ``census``: one heavy worker
#: (``O4_Machine_Slots.BUDGET['worker_gb']``; a census loads one ~1 GB
#: pickle or one patch at a time).  Every kind is replaced by its own
#: measured peak after one run.
DEFAULT_GB = {
    "capture": 10.0,
    "replay": 10.0,
    "airport": _STEP_MEMORY.VECTOR_AIRPORT_DEFAULT_GB,
    "rebake": _STEP_MEMORY.VECTOR_AIRPORT_DEFAULT_GB,
    "census": _SLOTS.BUDGET["worker_gb"],
    "library": 10.0,
    "suite-worker": 1.5,
}

#: seconds between admission attempts, and between wait lines
POLL_S = 5.0
SAY_EVERY_S = 60.0
#: seconds between two measurements of a running job's lease
SAMPLE_S = 5.0

ENV_PEAKS = "O4_JOB_PEAKS_PATH"
#: set while an admitted job runs, inherited by its children: the job's
#: admission covers them (:func:`admit_library` admits nothing again)
ENV_ADMITTED = "O4_JOB_ADMITTED"


def _peaks_path() -> str:
    """Where measured job peaks live: ``$O4_JOB_PEAKS_PATH`` or
    ``~/.ortho4xp/job_peaks.json`` (one per user, beside the ledger)."""
    return os.environ.get(ENV_PEAKS, "").strip() or os.path.join(
        os.path.expanduser("~"), ".ortho4xp", "job_peaks.json")


def _key(kind: str, subject: str) -> str:
    return "%s %s" % (kind, subject.upper()) if subject else kind


def _read_peaks() -> dict:
    try:
        with open(_peaks_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _estimate_gigabytes(kind: str, subject: str = "") -> float:
    """The job's expected memory: its own recorded peak (else the kind's
    largest recorded peak) times the recorded-peak margin, or
    :data:`DEFAULT_GB`."""
    peaks = _read_peaks()
    peak = peaks.get(_key(kind, subject))
    if (not isinstance(peak, (int, float)) or peak <= 0) and "@" in subject:
        peak = peaks.get(_key(kind, subject.split("@")[0]))
    if not isinstance(peak, (int, float)) or peak <= 0:
        same = [v for k, v in peaks.items() if k.split(" ")[0] == kind
                and isinstance(v, (int, float)) and v > 0]
        peak = max(same) if same else None
    if peak:
        return round(float(peak) * _STEP_MEMORY.RECORDED_PEAK_MARGIN, 2)
    return float(DEFAULT_GB.get(kind, _SLOTS.BUDGET["worker_gb"]))


def _peak_gigabytes() -> float:
    """This process's peak resident memory (``ru_maxrss``: bytes on macOS,
    KiB elsewhere), 0 where the platform has no ``resource``."""
    try:
        import resource
    except ImportError:
        return 0.0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    scale = 1024.0 ** 3 if sys.platform == "darwin" else 1024.0 ** 2
    return rss / scale


def _record_peak(kind: str, subject: str, gigabytes: float) -> None:
    """Store ``gigabytes`` as the job's measured peak (atomic replace;
    a lost race loses one record, never the file)."""
    if gigabytes <= 0.0 or os.environ.get(_SLOTS.ENV_UNGATED):
        return                             # a test process is no job's peak
    with contextlib.suppress(OSError, ValueError):
        _write_peak(_key(kind, subject), gigabytes)
        if "@" in subject:                 # the subject's own last run too
            _write_peak(_key(kind, subject.split("@")[0]), gigabytes)


def _write_peak(key: str, gigabytes: float) -> None:
    """Set one peak record (atomic replace; a lost race loses one record,
    never the file)."""
    peaks = _read_peaks()
    peaks[key] = round(gigabytes, 2)
    path = Path(_peaks_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".job_peaks")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(peaks, handle, indent=1, sort_keys=True)
    os.replace(tmp, path)


def claim_lane(root: "str | os.PathLike | None" = None) -> None:
    """Name this process tree a LANE on the ledger (unless an ancestor
    named it: the app's engine is ``app``), labelled by its worktree —
    ``.claude/worktrees/<name>/…`` — or its checkout's folder."""
    here = Path(root or os.getcwd()).resolve()
    parts = here.parts
    name = (parts[parts.index("worktrees") + 1]
            if "worktrees" in parts[:-1] else here.parent.name)
    _MEM.claim("lane", "lane %s" % name)


@contextlib.contextmanager
def admit(kind: str, subject: str = "", *, need_gb: "float | None" = None,
          give_up=None, emit=print, poll_s: float = POLL_S,
          say_every_s: float = SAY_EVERY_S, clock=time.monotonic,
          sleep=time.sleep):
    """Wait until the machine admits this job, hold its memory on the
    ledger while the block runs, record its peak after (module doc).
    Yields the gigabytes reserved.  ``give_up()`` true ends a wait with
    ``SystemExit``."""
    claim_lane(Path(__file__).resolve().parents[1])
    _WATCH.install_notices()
    need = _estimate_gigabytes(kind, subject) if need_gb is None else float(need_gb)
    what = ("%s %s" % (kind, subject)).strip()
    began = clock()
    said = None
    while True:
        with _MEM.admission():             # read and reserve as one
            verdict = _SLOTS.machine_verdict(need, idle=True)
            if verdict.ok:
                held = _reserve(need, what)
                break
        now = clock()
        if said is None or now - said >= say_every_s:
            said = now
            _say(emit, "Machine gate: %s waits %.0f s for memory — %s."
                 % (what, now - began, verdict.text))
        if give_up is not None and give_up():
            raise SystemExit("Machine gate: %s gave up waiting for memory" % what)
        sleep(poll_s)
    if said is not None:
        _say(emit, "Machine gate: %s starts after %.0f s waiting."
             % (what, clock() - began))
    stop = _sample_lease(held, what, emit)
    covered = os.environ.get(ENV_ADMITTED)
    os.environ[ENV_ADMITTED] = what or kind
    try:
        yield need
    finally:
        if covered is None:
            os.environ.pop(ENV_ADMITTED, None)
        else:
            os.environ[ENV_ADMITTED] = covered
        stop.set()
        held.release()
        _record_peak(kind, subject, _peak_gigabytes())


def admit_process(kind: str, subject: str = "", **kw) -> float:
    """:func:`admit` for the rest of this process (a tool's ``main`` after
    its arguments are read): released, and the peak recorded, at exit.
    Returns the gigabytes reserved."""
    gate = admit(kind, subject, **kw)
    need = gate.__enter__()
    atexit.register(gate.__exit__, None, None, None)
    return need


_LIBRARY: list = []


def admit_library(what: str = "work pool") -> None:
    """THE LIBRARY ENTRY (module doc): admit this process as a ``library``
    job of its script for the rest of its life, once, unless something
    already covers it.  A spawn worker that is still importing its
    parent's script (``multiprocessing``'s bootstrap) has re-run an
    unguarded script's work: it stops with a line saying so — its parent's
    pool falls back to running the stage itself."""
    if getattr(multiprocessing.current_process(), "_inheriting", False):
        _say(lambda line: print(line, file=sys.stderr, flush=True),
             "Machine gate: a spawn worker re-ran %s's work at import (no "
             "`if __name__ == \"__main__\":` guard) and reached the %s; this "
             "worker stops, its parent runs the stage." % (_script(), what))
        raise SystemExit(3)
    if _LIBRARY or _library_covered():
        return
    _LIBRARY.append(admit_process("library", _script()))


def _library_covered() -> bool:
    """Is this process's memory someone else's to book: the app's, a test
    session's, an engine session's (its steps and pools book their own),
    an admitted job's, or a pool worker's (its parent's pool booked it)?"""
    covered = (ENV_ADMITTED, _SLOTS.ENV_UNGATED, _SLOTS.ENV_DIR,
               _SLOTS.ENV_BUILD_WORKER, _MEM.ENV_STEP_RESERVED)
    return (_MEM.role() == "app" or any(os.environ.get(k) for k in covered)
            or multiprocessing.parent_process() is not None)


def _script() -> str:
    """This process's script, by its file's stem (``python`` when none);
    in a spawn worker's bootstrap, the parent's script it is re-running."""
    for name in ("__mp_main__", "__main__"):
        path = getattr(sys.modules.get(name), "__file__", "") or ""
        if path:
            return Path(path).stem
    return "python"


def _record_worker_peak(kind: str, gigabytes: float) -> None:
    """Store a pool's or a suite's measured WORKER peak (the suite runs
    ungated, so :func:`_record_peak` refuses it): the larger of this
    reading and the last record less a twentieth, so small runs (``-k``)
    lower the budget only slowly and a full one raises it at once."""
    if gigabytes <= 0.0:
        return
    with contextlib.suppress(OSError, ValueError):
        old = _read_peaks().get(kind)
        old = float(old) if isinstance(old, (int, float)) else 0.0
        _write_peak(kind, max(float(gigabytes), 0.95 * old))


def _admit_suite_workers(workers: int, per_worker_gb: float, **kw) -> int:
    """A test session's gate (module doc): the workers of
    ``per_worker_gb`` the machine admits now — at most ``workers``, at
    least one — then :func:`admit_process` waits for and reserves their
    memory for the session's life.  Returns the workers admitted."""
    admitted = _admissible_workers(per_worker_gb, workers)
    admit_process("suite", need_gb=admitted * float(per_worker_gb), **kw)
    return admitted


def _sample_lease(held: "_MEM.Reservation", what: str, emit,
                  every_s: float = SAMPLE_S) -> threading.Event:
    """Top ``held`` up every ``every_s`` while the job runs (module doc);
    the returned event stops the sampler.  A refused top-up is said once."""
    stop = threading.Event()
    if not getattr(held, "gigabytes", 0.0) or not hasattr(held, "top_up"):
        return stop                        # nothing reserved (ungated)

    def sample() -> None:
        said = False
        while not stop.wait(every_s):
            with contextlib.suppress(Exception):
                verdict = held.top_up(_SLOTS.headroom_gigabytes())
                if verdict is not None and not verdict.ok and not said:
                    said = True
                    _say(emit, "Machine gate: %s has grown to its %.1f GB "
                         "lease and the machine has no room for more — it "
                         "goes on (the machine watch pauses it if the "
                         "machine comes under strain): %s."
                         % (what, held.gigabytes, verdict.text))
    threading.Thread(target=sample, name="o4-job-lease",
                     daemon=True).start()
    return stop


def _reserve(need: float, what: str) -> "_MEM.Reservation":
    if os.environ.get(_SLOTS.ENV_UNGATED):
        return _MEM.Reservation()
    return _MEM.reserve(need, what)


def _say(emit, line: str) -> None:
    with contextlib.suppress(Exception):
        emit(line, flush=True) if emit is print else emit(line)


def _admissible_workers(per_worker_gb: float, want: int) -> int:
    """Workers of ``per_worker_gb`` the machine admits now, at most
    ``want`` and at least one (the caller's own process runs one)."""
    want = max(1, int(want))
    if os.environ.get(_SLOTS.ENV_UNGATED):
        return want
    verdict = _SLOTS.machine_verdict(per_worker_gb)
    if not verdict.ok:
        return 1
    return max(1, min(want, 1 + int(verdict.spare_gb // max(per_worker_gb, 1e-9))))

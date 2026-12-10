"""THE MACHINE WATCH — one small daemon per machine that watches the memory
strain while lane and command-line jobs RUN, and sheds them when the
owner's machine needs the memory (incident 2026-12-09 ~05:15Z; owner
05:20:38Z, verbatim: "You don't have to go to one run at a time, you're
just supposed to monitor memory pressure, why isn't our system working to
manage that?").

Until it, the machine memory ledger (``O4_Machine_Memory``) only decided
what STARTS: a lane's suite admitted at 1.5 GB a worker grew to 2.5 GB a
worker, a second suite and four scratch scripts (~12 GB each, ~25 spawn
workers of ~2 GB) grew beside it, the pressure reached warn and critical
with 24 of 27 GB of swap used — and nothing that was running was paused.

WHERE IT RUNS: one daemon, not a thread in every job.  A stopped process
cannot resume itself, and a thread inside a paused tree is paused with
it; one reader of the pressure and of the process listing costs the same
for ten jobs as for one; it sees the processes whose parents died (a
per-job thread dies with its job); and one decider orders the shedding
across every session (the newest first) without two jobs racing to pause
each other.  The ledger starts it: a lane or command-line reservation
(``O4_Machine_Memory.reserve``) calls :func:`ensure_running`, which starts
the daemon when no other holds ``watch.lock`` in the ledger directory.  It
leaves its starter's session (``setsid``), never counts itself or its
starters in a tree, and exits after ``idle_exit_s`` with nothing to watch.

WHAT IT DOES each ``poll_s`` (``O4_Machine_Shed`` is the policy, pure):

* reads the strain — the kernel's pressure level and the compressor's
  (``O4_Machine_Compressor``), the worse of the two, the same readings the
  admission uses;
* reads the lane trees (``O4_Machine_Trees``: every live ``lane``/``cli``
  reservation's process with its descendants; never the app, X-Plane or
  whoever started the watch) — every ``strained_table_s`` under strain or
  with a tree paused, every ``calm_table_s`` otherwise, and at once when
  the level changes;
* pauses (SIGSTOP), resumes (SIGCONT) or ends (SIGTERM, never SIGKILL)
  whole trees as the policy says; a process born in a paused tree is
  stopped too; every signal checks the process is still the one it
  recorded (its start time), so a recycled pid is never touched;
* reaps ORPHANED dev workers (``O4_Machine_Trees.orphan_workers``) with
  SIGTERM.

WHAT IT SAYS: every action is a line in the watch's log (``watch.log``)
and its event file (:func:`news`: an app or lane build's scheduler prints
the new ones, so the app's activity says when lanes were shed).  A job
that holds a ledger reservation hears its own pause: its SIGCONT handler
(:func:`install_notices`) prints "paused N s … resumed" in its output, and
before the watch ends a job it wakes it for one second to print why.

STATE: the paused trees are kept in ``watch-state.json``; a daemon that
starts resumes every process a dead one left stopped, and one that is
told to stop (SIGTERM, SIGINT) resumes everything first.
``python src/O4_Machine_Watch.py --status`` prints the state and the last
events; ``--resume-all`` resumes every process the state names.

Off where it has nothing to do: Windows (no SIGSTOP), a frozen engine
(the app's engine is ``app`` and is never shed), a session that set
:data:`ENV_OFF` to ``0`` (the test suite, after its own admission).
Standard library only; nothing here raises into a job.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import O4_Machine_Compressor as _COMP
import O4_Machine_Memory as _MEM
import O4_Machine_Shed as _SHED
import O4_Machine_Trees as _TREES
import O4_Parallel_Utils as _PU
import O4_Process_Liveness as _PROCESS

if sys.platform != "win32":                # module level: a freezer sees it
    import fcntl as _fcntl

__all__ = ["BUDGET", "ENV_OFF", "Watch", "ensure_running", "install_notices",
           "news", "strain"]

#: ``0`` turns the watch off for this process tree (the test suite)
ENV_OFF = "O4_MACHINE_WATCH"

#: THE WATCH LAW (seconds).  ``poll_s``: between two strain readings (two
#: sysctls: microseconds).  ``calm_table_s`` / ``strained_table_s``:
#: between two process listings when calm / under strain or with a tree
#: paused (one ``ps``: ~30 ms of processor time, measured 2026-12-09 on
#: the owner's Mac with 837 processes — the listing is the watch's cost).
#: ``idle_exit_s``: nothing to watch this long and the daemon exits.
#: ``launch_every_s``: how often one process re-checks that a daemon runs.
#: ``wake_s``: how long a job about to be ended is woken to say so.
BUDGET = {
    "poll_s": 2.0,
    "calm_table_s": 15.0,
    "strained_table_s": 5.0,
    "idle_exit_s": 300.0,
    "launch_every_s": 30.0,
    "wake_s": 1.0,
}

_EVENTS_KEPT = 200
_LOG_MAX_BYTES = 1 << 20


def _path(name: str) -> str:
    return os.path.join(_MEM.ledger_dir(), name)


def _notice_path(pid: int) -> str:
    return _path("watch-notice-%d.json" % int(pid))


def _gb(value: float) -> str:
    return ("%.1f" if value < 10.0 else "%.0f") % max(0.0, value)


# -- the strain ---------------------------------------------------------------

def strain() -> "tuple[str, bool, str]":
    """``(level, terminal, why)``: the worse of the kernel's pressure and
    the compressor's level; ``terminal`` when it is the kind that ends a
    job (``O4_Machine_Shed``: the kernel's ``critical``, or the
    compressor's segment use at its critical mark); ``why`` in words."""
    pressure = _PU.machine_memory_pressure()
    reading = _COMP.read()
    compressor = _COMP.level(reading)
    rank = {"normal": 0, "warn": 1, "critical": 2}
    level = max((pressure, compressor), key=lambda v: rank.get(v, 0))
    terminal = pressure == "critical" or (
        reading.segments is not None
        and reading.segments >= _COMP.LIMITS["critical_segments"])
    parts = []
    if pressure != "normal":
        parts.append("kernel pressure %s" % pressure)
    if compressor != "normal":
        parts.append(_COMP.text(reading))
    return level, terminal, "; ".join(parts)


# -- the daemon ---------------------------------------------------------------

def _signal(pid: int, sig: int) -> None:
    with contextlib.suppress(OSError):
        os.kill(int(pid), sig)


class Watch:
    """The daemon's state and one reading's work (:meth:`tick`); every
    reading of the machine and every signal is injectable, so the tests
    drive it with synthetic pressure and process tables."""

    def __init__(self, *, read=_TREES.read, records=None, strain_of=strain,
                 kill=_signal, environment_of=_TREES.environment,
                 identity=None, protect=frozenset(), say=print,
                 sleep=time.sleep, law=None, admission_free=None):
        self._read, self._strain, self._kill = read, strain_of, kill
        self._records = records or (lambda: _MEM._live_records("r"))
        self._environment_of = environment_of
        self._identity = identity or (lambda pid: (_PROCESS.identity(pid) or (None,))[0])
        self._protect, self._say, self._sleep = set(protect), say, sleep
        self._admission_free = admission_free or _admission_free
        self.law = dict(BUDGET, **(law or {}))
        self.policy = _SHED.Policy()
        #: root -> {"label", "since", "why", "members": {pid: born}}
        self.paused: dict = {}
        self.trees: list = []
        self._seen: dict = {}              # pid -> born, lane-tree members
        self._not_ours: set = set()        # orphan candidates read as not dev
        self._last_table = float("-inf")
        self._last_level = "normal"
        self._idle_since: "float | None" = None

    # one reading ------------------------------------------------------------
    def tick(self, now: float) -> bool:
        """One reading and what it calls for; ``False`` once the daemon
        has had nothing to watch for ``idle_exit_s``."""
        level, terminal, why = self._strain()
        strained = level != "normal" or bool(self.paused)
        period = self.law["strained_table_s" if strained else "calm_table_s"]
        if level != self._last_level or now - self._last_table >= period:
            self._last_level = level
            self._look(now)
        for action in self.policy.step(now, level, terminal, self.trees, why):
            self._apply(action)
        if self.trees or self.paused:
            self._idle_since = None
            return True
        if self._idle_since is None:
            self._idle_since = now
        return now - self._idle_since < self.law["idle_exit_s"]

    def _look(self, now: float) -> None:
        procs = self._read()
        self._last_table = now
        if not procs:
            return                         # no listing: keep the last trees
        self.trees = _TREES.lane_trees(self._records(), procs, self._protect)
        live = {p.pid for p in procs}
        for pid in [p for p in self._seen if p not in live]:
            del self._seen[pid]
        self._not_ours &= live
        for tree in self.trees:
            for pid in tree.members:
                if pid not in self._seen:
                    self._seen[pid] = self._identity(pid)
        self._let_go()
        self._keep_stopped(procs)
        self._reap(procs)

    def _let_go(self) -> None:
        """A paused tree whose reservation is gone (its job ended, was
        killed, or let its memory go) is no lane job any more: whatever is
        left of it continues — never left stopped with nobody to wake it."""
        roots = {t.root for t in self.trees}
        for root in [r for r in self.paused if r not in roots]:
            self._resume(root, "its job's reservation is gone")

    def _keep_stopped(self, procs) -> None:
        """A process born in a paused tree (or one something else woke) is
        stopped too."""
        running = {p.pid for p in procs if not p.stopped}
        trees = {t.root: t for t in self.trees}
        for root, held in self.paused.items():
            tree = trees.get(root)
            for pid in (tree.members if tree else ()):
                if pid in running:        # in the paused tree now: stop it
                    held["members"][pid] = self._identity(pid)
                    self._kill(pid, signal.SIGSTOP)

    def _reap(self, procs) -> None:
        def environment_of(pid):
            if pid in self._not_ours:
                return ""
            words = self._environment_of(pid)
            if not _TREES.dev_environment(words):
                self._not_ours.add(pid)
            return words
        for orphan in _TREES.orphan_workers(procs, set(self._seen),
                                            environment_of):
            born = self._seen.get(orphan.pid)
            if born is not None and self._identity(orphan.pid) != born:
                continue                   # a recycled pid: somebody else
            self._kill(orphan.pid, signal.SIGTERM)
            self._kill(orphan.pid, signal.SIGCONT)
            self._seen.pop(orphan.pid, None)
            self._event("reaped an orphaned worker of a dead lane job "
                        "(pid %d, %s GB): its parent is gone"
                        % (orphan.pid, _gb(orphan.rss_kib / 1048576.0)))

    # the actions ------------------------------------------------------------
    def _apply(self, action) -> None:
        tree = next((t for t in self.trees if t.root == action.root), None)
        if action.kind == "pause" and tree is not None:
            self._pause(tree, action.why)
        elif action.kind == "resume":
            self._resume(action.root, action.why)
        elif action.kind == "terminate":
            self._end(action.root, tree, action.why)

    def _pause(self, tree, why: str) -> None:
        members = {pid: self._identity(pid) for pid in tree.members}
        self._stop(members)
        self.paused[tree.root] = {"label": tree.label, "since": time.time(),
                                  "why": why, "members": members}
        _write_json(_notice_path(tree.root),
                    {"paused_at": time.time(), "why": why})
        self._event("paused %s (%d process%s, %s GB): %s; it resumes when "
                    "the memory pressure is back to normal"
                    % (tree.label, len(members),
                       "" if len(members) == 1 else "es", _gb(tree.gb), why))
        self._save()

    def _stop(self, members: dict, tries: int = 5) -> None:
        """SIGSTOP ``members`` — never while one of them may hold the
        machine's admission lock (``O4_Machine_Memory.admission``: every
        session's next admission would wait on a stopped holder): if the
        lock is held once they are stopped, they run a moment and are
        stopped again."""
        for attempt in range(max(1, tries)):
            for pid in members:
                self._kill(pid, signal.SIGSTOP)
            if attempt == tries - 1 or self._admission_free():
                return
            self._continue(members)
            self._sleep(0.2)

    def _resume(self, root: int, why: str) -> None:
        held = self.paused.pop(root, None)
        if held is None:
            return
        notice = _read_json(_notice_path(root)) or {}
        notice.update(resumed_at=time.time(), resume_why=why)
        _write_json(_notice_path(root), notice)
        self._continue(held["members"])
        self._event("resumed %s after %.0f s: %s"
                    % (held["label"], time.time() - held["since"], why))
        self._save()

    def _continue(self, members: dict) -> None:
        for pid, born in members.items():
            if born is None or self._identity(pid) == born:
                self._kill(pid, signal.SIGCONT)

    def _end(self, root: int, tree, why: str) -> None:
        held = self.paused.pop(root, None) or {}
        members = dict(held.get("members", {}))
        for pid in (tree.members if tree else ()):
            members.setdefault(pid, self._identity(pid))
        label = held.get("label") or (tree.label if tree else "a lane job")
        _write_json(_notice_path(root), {"terminated_at": time.time(),
                                         "why": why})
        if root in members:                # it says why, then it ends
            self._continue({root: members[root]})
            self._sleep(self.law["wake_s"])
        for pid, born in members.items():
            if born is None or self._identity(pid) == born:
                self._kill(pid, signal.SIGTERM)
                self._kill(pid, signal.SIGCONT)
        self._event("ended %s (SIGTERM): %s" % (label, why))
        self._save()

    def resume_all(self, why: str) -> None:
        """Resume every paused tree (the daemon's exit)."""
        for root in list(self.paused):
            self._resume(root, why)

    # what it says and keeps -------------------------------------------------
    def _event(self, text: str) -> None:
        line = "Machine watch: %s." % text
        with contextlib.suppress(Exception):
            self._say(line)
        _append_event(line)

    def _save(self) -> None:
        _write_json(_path("watch-state.json"), {
            "pid": os.getpid(),
            "paused": {str(root): dict(held, members={
                str(pid): born for pid, born in held["members"].items()})
                for root, held in self.paused.items()}})


def _admission_free() -> bool:
    """Is the ledger's ``admit.lock`` free now (one non-blocking try)?"""
    try:
        fd = os.open(_path("admit.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return True
    try:
        _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def _write_json(path: str, body: dict) -> None:
    with contextlib.suppress(OSError, TypeError, ValueError):
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(body, handle)
        os.replace(tmp, path)


def _read_json(path: str) -> "dict | None":
    try:
        with open(path, encoding="utf-8") as handle:
            body = json.load(handle)
        return body if isinstance(body, dict) else None
    except (OSError, ValueError):
        return None


_EVENTS_LOCK = threading.Lock()


def _append_event(line: str) -> None:
    """Add ``line`` to the event file (numbered; the last
    :data:`_EVENTS_KEPT` are kept)."""
    path = _path("watch-events.jsonl")
    with _EVENTS_LOCK, contextlib.suppress(OSError, ValueError):
        rows = _read_events(path)
        seq = rows[-1]["seq"] + 1 if rows else 1
        rows = (rows + [{"seq": seq, "t": time.time(), "line": line}])[-_EVENTS_KEPT:]
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.writelines(json.dumps(r) + "\n" for r in rows)
        os.replace(tmp, path)


def _read_events(path: str) -> list:
    rows = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, dict) and isinstance(row.get("seq"), int):
                        rows.append(row)
    except OSError:
        pass
    return rows


def news(cursor: "int | None") -> "tuple[list, int]":
    """``(lines, cursor)``: the watch's events after ``cursor`` (``None``:
    none — the cursor starts at the newest, so a build prints only what
    happens while it runs)."""
    rows = _read_events(_path("watch-events.jsonl"))
    last = rows[-1]["seq"] if rows else 0
    if cursor is None or last < cursor:    # a fresh file: start over
        return [], last
    return [r["line"] for r in rows if r["seq"] > cursor], last


# -- starting it --------------------------------------------------------------

_LAUNCHED = [float("-inf")]


def _off() -> bool:
    return (sys.platform == "win32" or getattr(sys, "frozen", False)
            or os.environ.get(ENV_OFF, "").strip() == "0"
            or _MEM.role() == "app")


def _running() -> bool:
    """Does a daemon hold ``watch.lock`` now?"""
    try:
        os.makedirs(_MEM.ledger_dir(), exist_ok=True)
        fd = os.open(_path("watch.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return True                        # no ledger: nothing to start
    try:
        _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return True
    os.close(fd)                           # closing releases it
    return False


def ensure_running() -> None:
    """Start the daemon unless one runs (module doc), at most once every
    ``launch_every_s`` per process; never raises."""
    now = time.monotonic()
    if _off() or now - _LAUNCHED[0] < BUDGET["launch_every_s"]:
        return
    _LAUNCHED[0] = now
    with contextlib.suppress(Exception):
        if _running():
            return
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("O4_MEMORY_") and k != ENV_OFF}
        log = _path("watch.log")
        with contextlib.suppress(OSError):
            if os.path.getsize(log) > _LOG_MAX_BYTES:
                os.replace(log, log + ".1")
        home = _stage_sources()
        with open(log, "a", encoding="utf-8", newline="\n") as out:
            # close_fds=False and no cwd=: posix_spawn, never fork (#2259);
            # the daemon moves to ``home`` itself (:func:`run`)
            subprocess.Popen(
                [sys.executable, os.path.join(home, os.path.basename(__file__)),
                 "--daemon"],
                stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env,
                close_fds=False)


def _stage_sources() -> str:
    """A copy of the engine's top-level modules in the ledger directory,
    the daemon's script and cwd: started from a lane worktree it would
    pin that tree (``lane_worktree.sh down`` refuses a tree a process
    holds) and lose its lazy imports when the tree is removed.  Called
    only when no daemon runs, so the old copy is free to replace."""
    src = os.path.dirname(os.path.abspath(__file__))
    home = _path("daemon-src")
    staging = "%s.%d" % (home, os.getpid())
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    for name in os.listdir(src):
        if name.endswith(".py"):
            shutil.copy2(os.path.join(src, name), staging)
    shutil.rmtree(home, ignore_errors=True)
    os.replace(staging, home)
    return home


def _hold_lock(tries: int = 10):
    """The held ``watch.lock`` descriptor, or ``None`` (another daemon
    holds it).  A starter's probe (:func:`_running`) holds it for an
    instant: a few tries over a second outlast it."""
    try:
        os.makedirs(_MEM.ledger_dir(), exist_ok=True)
        fd = os.open(_path("watch.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return None
    for _ in range(max(1, tries)):
        try:
            _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
            return fd
        except OSError:
            time.sleep(0.1)
    os.close(fd)
    return None


def _resume_left(say=print) -> None:
    """Resume every process a dead daemon's state names (crash recovery,
    and ``--resume-all``)."""
    state = _read_json(_path("watch-state.json")) or {}
    for root, held in (state.get("paused") or {}).items():
        for pid, born in (held.get("members") or {}).items():
            with contextlib.suppress(ValueError, TypeError):
                if born is None or (_PROCESS.identity(int(pid)) or (None,))[0] == born:
                    _signal(int(pid), signal.SIGCONT)
        say("Machine watch: resumed %s (left paused by an earlier watch)."
            % held.get("label", "lane job %s" % root))
    _write_json(_path("watch-state.json"), {"pid": os.getpid(), "paused": {}})


def _say(line: str) -> None:
    print(line, flush=True)


def run(say=_say) -> int:
    """The daemon (module doc): one per ledger directory.  It protects
    itself only: whoever started it is a lane job like any other, and the
    trees never climb above a reservation's process."""
    with contextlib.suppress(OSError):
        os.setsid()                        # out of its starter's session
    with contextlib.suppress(OSError):     # its staged sources' home, never
        os.chdir(os.path.dirname(os.path.abspath(__file__)))  # a lane tree
    fd = _hold_lock()
    if fd is None:
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_a: stop.set())
    _resume_left(say)
    watch = Watch(protect={os.getpid()}, say=say)
    say("Machine watch: started (pid %d, ledger %s)." % (os.getpid(),
                                                         _MEM.ledger_dir()))
    try:
        while not stop.is_set():
            if not watch.tick(time.monotonic()):
                break
            stop.wait(watch.law["poll_s"])
    finally:
        watch.resume_all("the watch stopped")
        say("Machine watch: stopped.")
    return 0


# -- the job's side -----------------------------------------------------------

_INSTALLED: list = []


def install_notices() -> None:
    """In a job's main thread: on SIGCONT, print what the watch did to
    this job (its notice file) — "paused … resumed", or why it is about to
    be ended.  The kernel continues a process whatever its handler does,
    so the handler changes nothing else.  Never raises."""
    if (_INSTALLED or sys.platform == "win32"
            or threading.current_thread() is not threading.main_thread()):
        return
    with contextlib.suppress(Exception):
        if signal.getsignal(signal.SIGCONT) in (signal.SIG_DFL, None):
            signal.signal(signal.SIGCONT, _on_continue)
            _INSTALLED.append(True)


def _on_continue(_sig, _frame) -> None:
    notice = _read_json(_notice_path(os.getpid()))
    if not notice:
        return
    if "terminated_at" in notice:
        line = ("Machine watch: this job is being ended (SIGTERM): %s.\n"
                % notice.get("why", "memory critical"))
    elif "resumed_at" in notice and "paused_at" in notice:
        line = ("Machine watch: this job was paused %.0f s (%s) and resumed "
                "(%s).\n" % (notice["resumed_at"] - notice["paused_at"],
                             notice.get("why", "memory pressure"),
                             notice.get("resume_why", "")))
    else:
        return
    with contextlib.suppress(OSError):
        os.remove(_notice_path(os.getpid()))
    with contextlib.suppress(OSError):
        os.write(2, line.encode("utf-8", "replace"))


def _status() -> int:
    state = _read_json(_path("watch-state.json")) or {}
    print("Machine watch: %s; ledger %s" % (
        "running" if _running() else "not running", _MEM.ledger_dir()))
    for root, held in (state.get("paused") or {}).items():
        print("  paused: %s (root %s, %d processes) since %s: %s" % (
            held.get("label"), root, len(held.get("members") or {}),
            time.strftime("%H:%M:%S", time.localtime(held.get("since", 0))),
            held.get("why")))
    for row in _read_events(_path("watch-events.jsonl"))[-20:]:
        print("  %s %s" % (time.strftime("%m-%d %H:%M:%S",
                                         time.localtime(row["t"])), row["line"]))
    return 0


def _stop_daemon(wait_s: float = 10.0) -> None:
    """Ask the running daemon to stop (it resumes what it paused)."""
    state = _read_json(_path("watch-state.json")) or {}
    pid = int(state.get("pid", 0) or 0)
    if pid > 1 and _running():
        _signal(pid, signal.SIGTERM)
        deadline = time.monotonic() + wait_s
        while _running() and time.monotonic() < deadline:
            time.sleep(0.2)


def main(argv) -> int:
    """``--daemon`` | ``--status`` | ``--resume-all`` (module doc)."""
    if "--daemon" in argv:
        return run()
    if "--resume-all" in argv:
        _stop_daemon()
        _resume_left()
        return 0
    return _status()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

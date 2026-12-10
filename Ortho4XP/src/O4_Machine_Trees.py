"""THE LANE PROCESS TREES — what the machine watch (``O4_Machine_Watch``)
may pause, and the orphaned workers it may reap (incident 2026-12-09
~05:15Z: a lane's suite, a second suite and four scratch scripts grew into
the owner's Mac while nothing watched them run; when the scripts were
killed their spawn workers ran on as orphans, ~40 GB).

A LANE TREE is the process a live machine-ledger reservation of role
``lane`` or ``cli`` covers (``O4_Machine_Memory``: a job's admit, a pool's
slots, a suite's workers) with all of its descendants, taken from the
TOP-MOST such process: a nested reservation (a pool inside a job) is the
same tree.  Never in a tree:

* a process an ``app`` reservation covers, or any of its descendants —
  the owner's app is never paused;
* X-Plane (``O4_Machine_Memory.XPLANE_NAMES``), wherever it sits;
* a process of ``protect`` (the watch itself and whoever started it) — a
  tree stops above it.

An ORPHANED WORKER is a ``multiprocessing`` child (:data:`WORKER_MARK` in
its command line: spawn and forkserver workers, which nothing starts
detached on purpose) whose parent is gone (its parent is now
``launchd``/``init``) and which is a dev process: the watch saw it in a
lane tree, or its environment carries a ledger session
(``O4_MEMORY_SESSION``) and no ``app`` role.  The resource tracker is never
one: it ignores SIGTERM and frees the shared memory its dead tree left
once its last writer closes.

Readings come from one ``ps`` listing (:func:`read`); the functions that
decide are pure over it, so the tests hand them synthetic tables.
Standard library only; nothing here raises or signals.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

import O4_Machine_Memory as _MEM

__all__ = ["Proc", "Tree", "WORKER_MARK", "dev_environment",
           "environment", "lane_trees", "orphan_workers", "read"]

#: a ``multiprocessing`` child's command-line mark (spawn and forkserver)
WORKER_MARK = "--multiprocessing-fork"
_DEV_ROLES = ("lane", "cli")
_KIB_PER_GIB = 1024.0 * 1024.0


@dataclass(frozen=True)
class Proc:
    """One row of the listing: its parent, resident KiB, whether it is
    stopped (``ps`` state ``T``) and its command line."""

    pid: int
    ppid: int
    rss_kib: int = 0
    stopped: bool = False
    args: str = ""

    @property
    def executable(self) -> str:
        return os.path.basename(self.args.split(" ", 1)[0]) if self.args else ""


@dataclass(frozen=True)
class Tree:
    """A lane tree: its root, the label its record names it by, when its
    reservation began (the newest is shed first), its members (root
    first) and what they hold (GB)."""

    root: int
    label: str
    since: float
    members: tuple = ()
    gb: float = 0.0


def read() -> list:
    """Every process now, ``[]`` on Windows or when ``ps`` fails."""
    if sys.platform == "win32":
        return []
    out = _ps(["/bin/ps", "-A", "-ww", "-o", "pid=,ppid=,rss=,stat=,args="])
    rows = []
    for line in out.splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 4 and all(f.isdigit() for f in fields[:3]):
            rows.append(Proc(int(fields[0]), int(fields[1]), int(fields[2]),
                             fields[3].startswith("T"),
                             fields[4].strip() if len(fields) > 4 else ""))
    return rows


def environment(pid: int) -> str:
    """Process ``pid``'s environment words (this user's processes only:
    ``/proc/PID/environ`` on Linux, ``ps -E`` on macOS), ``""`` when they
    cannot be read."""
    if sys.platform == "win32":
        return ""
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/%d/environ" % int(pid), "rb") as handle:
                return handle.read().replace(b"\0", b" ").decode(
                    "utf-8", "replace")
        except OSError:
            return ""
    return _ps(["/bin/ps", "-E", "-ww", "-p", str(int(pid)), "-o", "command="])


def _ps(command: list) -> str:
    """``command`` (an absolute ``/bin/ps``: CPython forks for a bare
    name, #2259) through posix_spawn."""
    try:                                   # close_fds=False: posix_spawn, no fork
        return subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", timeout=10.0,
            check=False, close_fds=False).stdout
    except Exception:
        return ""


def _below(root: int, children: dict, stop: set) -> list:
    """``root`` and every process under it, never entering ``stop``."""
    out, stack, seen = [], [root], set()
    while stack:
        pid = stack.pop()
        if pid in seen or pid in stop:
            continue
        seen.add(pid)
        out.append(pid)
        stack.extend(sorted(children.get(pid, ()), reverse=True))
    return out


def _has_ancestor(pid: int, parent: dict, roots: set) -> bool:
    seen = {pid}
    pid = parent.get(pid)
    while pid is not None and pid > 1 and pid not in seen:
        if pid in roots:
            return True
        seen.add(pid)
        pid = parent.get(pid)
    return False


def _records_by_pid(records, live: dict) -> dict:
    out: dict = {}
    for body in records:
        try:
            pid = int(body.get("pid", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if pid in live:
            out.setdefault(pid, []).append(body)
    return out


def lane_trees(records, procs, protect=frozenset()) -> list:
    """The lane trees of the machine (module doc), oldest first, from the
    ledger's live reservation ``records`` (bodies with ``pid``, ``role``,
    ``label``, ``since``) and the listing ``procs``."""
    live = {p.pid: p for p in procs}
    parent = {p.pid: p.ppid for p in procs}
    children: dict = {}
    for p in procs:
        children.setdefault(p.ppid, []).append(p.pid)
    rows = _records_by_pid(records, live)
    app = set()
    for pid, bodies in rows.items():
        if any(b.get("role") == "app" for b in bodies):
            app.update(_below(pid, children, set()))
    stop = (set(protect) | app
            | {p.pid for p in procs if p.executable in _MEM.XPLANE_NAMES})
    trees = []
    for pid, bodies in rows.items():
        if pid in stop or not any(b.get("role") in _DEV_ROLES for b in bodies):
            continue
        if _has_ancestor(pid, parent, set(rows) - {pid}):
            continue                       # nested: its top-most root's tree
        members = tuple(_below(pid, children, stop))
        head = min(bodies, key=lambda b: float(b.get("since", 0.0) or 0.0))
        trees.append(Tree(
            root=pid, label=str(head.get("label", "") or "lane job"),
            since=float(head.get("since", 0.0) or 0.0), members=members,
            gb=sum(live[m].rss_kib for m in members) / _KIB_PER_GIB))
    return sorted(trees, key=lambda t: (t.since, t.root))


def dev_environment(words: str) -> bool:
    """Do a process's environment words carry a ledger session of a dev
    role — a session, and no ``app`` role?"""
    tokens = words.split()
    return (any(t.startswith("O4_MEMORY_SESSION=") and len(t) > 18
                for t in tokens)
            and "O4_MEMORY_ROLE=app" not in tokens)


def orphan_workers(procs, seen=frozenset(), environment_of=None) -> list:
    """The orphaned dev workers of the listing (module doc): ``seen``
    holds the pids the watch saw in a lane tree; ``environment_of(pid)``
    reads a candidate's environment words (``""``: unknown, not ours)."""
    out = []
    for p in procs:
        if p.ppid != 1 or WORKER_MARK not in p.args.split():
            continue
        if p.pid in seen or (environment_of is not None
                             and dev_environment(environment_of(p.pid))):
            out.append(p)
    return out

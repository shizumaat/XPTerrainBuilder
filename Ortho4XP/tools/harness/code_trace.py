"""EXECUTED-CODE TRACE (``build_airport.py --trace-code DIR``): which code
objects under ``src`` a build runs, its pool workers included — the
measurement before an executed-code patch key (spec
``docs/specs/narrower-step-code-keys-20261130.md`` step 4).

``sys.monitoring`` PY_START, the callback returning ``DISABLE`` after a
code object's first hit.  One file per process (a spawned worker re-runs
the harness's main module and starts its own), one line per code object:
``path relative to src \\t qualname \\t first line``.  Lines are written as they
happen, so a killed worker keeps what it ran.

THE RULE CENSUS (owner 2027-01-02, the removal plan's step 3): at how many
airports each rule's code runs.  ``v2_solve_replay.py`` (a capture, a replay)
started with ``O4_TRACE_CODE_DIR=DIR/ICAO`` traces the same way, and with
``O4_TRACE_CODE_LINES=1`` keeps the source lines too (``<pid>.lines``), so a
rule that is asked everywhere and acts nowhere shows.  Then, on the same code::

    venv/bin/python tools/harness/code_trace.py DIR [--most 1] [--json OUT]

lists, per function of ``auto_patch_v2``, its lines and how many airports ran
each of them, and the functions of which most lines ran at ``--most`` or fewer.
"""
from __future__ import annotations

import argparse
import glob
import inspect
import json
import os
import sys

__all__ = ["ENV", "LINES", "census", "start", "start_from_env"]

#: The folder the traces are written to; inherited by the workers.
ENV = "O4_TRACE_CODE_DIR"
#: Set: the source lines are kept too.
LINES = "O4_TRACE_CODE_LINES"


def start(directory: str, src: str) -> None:
    """Trace this process and every worker it spawns into ``directory``."""
    directory = os.path.abspath(directory)
    os.makedirs(directory, exist_ok=True)
    os.environ[ENV] = directory
    mon = sys.monitoring
    tool = mon.PROFILER_ID
    if mon.get_tool(tool) is not None:
        return
    prefix = os.path.join(os.path.realpath(src), "")
    out = open(os.path.join(directory, "%d.tsv" % os.getpid()), "a",
               encoding="utf-8", newline="\n", buffering=1)

    # (held here: a hit at the interpreter's end finds the module's names gone)
    realpath, done = os.path.realpath, mon.DISABLE

    def hit(code, _offset):
        path = realpath(code.co_filename)
        if path.startswith(prefix):
            out.write("%s\t%s\t%d\n" % (path[len(prefix):], code.co_qualname,
                                          code.co_firstlineno))
        return done

    mon.use_tool_id(tool, "o4-code-trace")
    mon.register_callback(tool, mon.events.PY_START, hit)
    if not os.environ.get(LINES):
        mon.set_events(tool, mon.events.PY_START)
        return
    each = open(os.path.join(directory, "%d.lines" % os.getpid()), "a",
                encoding="utf-8", newline="\n", buffering=1)

    def line(code, number):
        path = realpath(code.co_filename)
        if path.startswith(prefix):
            each.write("%s\t%d\n" % (path[len(prefix):], number))
        return done

    mon.register_callback(tool, mon.events.LINE, line)
    mon.set_events(tool, mon.events.PY_START | mon.events.LINE)


def start_from_env(src: str) -> None:
    """In a worker of a traced build: trace it too."""
    directory = os.environ.get(ENV)
    if directory:
        start(directory, src)


def _functions(path: str) -> list:
    """``(qualname, first line, last line, its executable lines)`` of a source
    file's outermost functions and methods, what is nested in one counted to it."""
    def lines(code) -> set:
        own = {n for _s, _e, n in code.co_lines() if n}
        return own.union(*(lines(c) for c in code.co_consts if hasattr(c, "co_lines")))

    def walk(code):
        for c in code.co_consts:
            if not hasattr(c, "co_lines"):
                continue
            if c.co_flags & inspect.CO_OPTIMIZED:
                # (the ``def`` line runs at import, not when the rule does)
                body = lines(c) - {c.co_firstlineno}
                if body and not c.co_name.startswith("<"):
                    yield c.co_qualname, c.co_firstlineno, max(body), body
            else:
                yield from walk(c)

    with open(path, encoding="utf-8") as fh:
        return list(walk(compile(fh.read(), path, "exec")))


def census(directory: str, src: str, under: str = "auto_patch_v2") -> list[dict]:
    """One row a function of ``under``: its lines, and by how many of the traced
    airports (the folders of ``directory``) each was run."""
    ran: dict[str, dict[int, set]] = {}
    for icao in sorted(os.listdir(directory)):
        for name in glob.glob(os.path.join(directory, icao, "*.lines")):
            with open(name, encoding="utf-8") as fh:
                for row in fh:
                    path, _tab, number = row.rstrip("\n").partition("\t")
                    if number.isdigit():
                        ran.setdefault(path.replace(os.sep, "/"), {}).setdefault(
                            int(number), set()).add(icao)
    rows = []
    for root, _dirs, names in os.walk(os.path.join(src, under)):
        for name in sorted(n for n in names if n.endswith(".py")):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, src).replace(os.sep, "/")
            at = ran.get(rel, {})
            for qual, first, last, body in _functions(full):
                by = [at.get(n, set()) for n in sorted(body)]
                rows.append({"path": rel, "name": qual, "first": first, "last": last,
                             "lines": len(by), "airports": sorted(set().union(*by)),
                             "ran_at": [len(b) for b in by]})
    return sorted(rows, key=lambda r: (r["path"], r["first"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="At how many airports each rule's code runs.")
    ap.add_argument("directory", help="DIR/<ICAO>/ of traces made with %s=1" % LINES)
    ap.add_argument("--most", type=int, default=1, help="list what ran at this many or fewer")
    ap.add_argument("--json", default=None)
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
    sys.path.insert(0, src)
    import O4_Console_Encoding
    O4_Console_Encoding.configure_console_streams()
    args = ap.parse_args(argv)
    rows = census(args.directory, os.path.realpath(src))
    if not any(r["airports"] for r in rows):
        print("no traced line of auto_patch_v2 under %s" % args.directory)
        return 2
    airports = sorted(set().union(*(r["airports"] for r in rows)))
    print("%d airports: %s" % (len(airports), " ".join(airports)))
    counts = [n for r in rows for n in r["ran_at"]]
    for n in range(args.most + 1):
        print("lines run at %d: %d of %d" % (n, counts.count(n), len(counts)))
    for r in rows:
        few = sum(n <= args.most for n in r["ran_at"])
        if 2 * few > r["lines"]:
            print("%s:%d %s  %d of %d lines; entered at %d: %s" % (
                r["path"], r["first"], r["name"], few, r["lines"], len(r["airports"]),
                " ".join(r["airports"][:6])))
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rows, fh)
    return 0


if __name__ == "__main__":
    sys.exit(main())

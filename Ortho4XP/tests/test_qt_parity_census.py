"""The Qt <-> Mac parity census is a test (#1244; owner 2026-12-08T21:02Z).

``docs/specs/qt-parity-census-20261209.md`` lists every user-visible
control of the Mac app (``Sources/XPTerrainBuilder``, the layout authority)
against the Qt window (``src/O4_Qt_*.py``).  Each row's Check column holds
exact substrings of the files the row cites:

- ``swift:"…"`` must occur in one of the row's cited Swift files and
  ``qt:"…"`` in one of its cited Qt/engine files: a miss means the row went
  stale (a control moved, was renamed or removed) — re-read and update it;
- ``absent:"…"`` on a ``missing-qt`` row must occur in NO ``O4_Qt_*.py``
  (and on a ``missing-mac`` row in no Swift file): when it appears, the gap
  closed — update the row's status in the same PR.

Static and cheap: no Qt, no window.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "Ortho4XP" / "src"
SWIFT = ROOT / "Sources"
CENSUS = ROOT / "Ortho4XP" / "docs" / "specs" / "qt-parity-census-20261209.md"
STATUSES = ("same", "different", "missing-qt", "missing-mac", "exception")
MARKER = re.compile(r'(swift|qt|absent):"(.*?)"(?=\s+(?:swift|qt|absent):"|\s*$)')
SWIFT_FILE = re.compile(r"([A-Za-z0-9_+]+\.swift)")
QT_FILE = re.compile(r"(O4_[A-Za-z0-9_]+\.py)")


def _cells(line: str) -> list:
    cells = re.split(r"(?<!\\)\|", line)[1:-1]
    return [cell.strip().replace("\\|", "|") for cell in cells]


def _rows() -> list:
    """(section, cells) for every census row; cells = Window, Control,
    Swift, Qt, Status, Difference, Check."""
    rows, section = [], None
    for line in CENSUS.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].split(":")[0].split(",")[0].strip()
        elif (section and section[0].isdigit() and line.startswith("| ")
              and not line.startswith("| Window |")
              and len(_cells(line)) == 7):
            rows.append((section, _cells(line)))
    return rows


def _text(paths) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in paths)


def _swift_files(cell: str) -> list:
    names = set(SWIFT_FILE.findall(cell))
    return [p for p in SWIFT.rglob("*.swift") if p.name in names]


def _qt_files(cell: str) -> list:
    return [SRC / name for name in set(QT_FILE.findall(cell))
            if (SRC / name).is_file()]


def test_the_census_is_a_table_of_known_statuses():
    rows = _rows()
    assert len(rows) > 400
    bad = [(s, c[1], c[4]) for s, c in rows if c[4] not in STATUSES]
    assert not bad


def test_the_summary_counts_the_rows():
    counted = {}
    for section, cells in _rows():
        counted.setdefault(section, dict.fromkeys(STATUSES, 0))[cells[4]] += 1
    block = CENSUS.read_text(encoding="utf-8").split("## Summary", 1)[1]
    stated = {}
    for line in block.split("\n## ", 1)[0].splitlines():
        cells = _cells(line) if line.startswith("| ") else []
        if len(cells) == 7 and cells[1].isdigit():
            stated[cells[0]] = dict(zip(STATUSES, map(int, cells[1:6]), strict=True))
    total = dict.fromkeys(STATUSES, 0)
    for counts in counted.values():
        for status, n in counts.items():
            total[status] += n
    assert stated.pop("total") == total
    assert stated == counted


def test_every_marker_is_in_the_file_its_row_cites():
    stale = []
    for _section, cells in _rows():
        for kind, literal in MARKER.findall(cells[6]):
            if kind == "absent":
                continue
            files = (_swift_files(cells[2]) if kind == "swift"
                     else _qt_files(cells[3]))
            if not files or literal not in _text(files):
                stale.append("%s | %s: %s:%r" % (cells[0], cells[1], kind, literal))
    assert not stale, "stale census rows:\n" + "\n".join(stale)


def test_every_recorded_gap_is_still_open():
    qt = _text(sorted(SRC.glob("O4_Qt_*.py")))
    mac = _text(sorted(SWIFT.rglob("*.swift")))
    closed = []
    for _section, cells in _rows():
        other = {"missing-qt": qt, "missing-mac": mac}.get(cells[4])
        for kind, literal in MARKER.findall(cells[6]):
            if kind == "absent" and other is not None and literal in other:
                closed.append("%s | %s (%s): %r" % (
                    cells[0], cells[1], cells[4], literal))
    assert not closed, "gaps that closed (update the rows):\n" + "\n".join(closed)

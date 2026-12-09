"""THE RIDERS STAY RETIRED -- the closure twin of lane lb12r2g's deletion
(owner RULINGS 2026-12-08l: groups by connectivity only; 12-08p (B)/(C):
11-19j retired, a separate piece sits on its own ground, 12-08n (2)
"rides the nearest structure" WITHDRAWN).

Nothing sets a record's ``piece`` / ``carrier`` since 12-08p, so rule 0
(``rides`` / ``hang``: a piece riding its seed's displacement) was dead
code; lb12r2g deleted it from the seat (``constraints/group_seat``), the
publication read (``constraints/group_publish``), the record
(``model/group_record``), the record card and the censuses
(``tools/underside_riders.py``).  This twin keeps it closed: a riding
seat source, a carrier field or a riding attach rule coming back is a
visible failure here, not a silent second seat for a piece."""
from __future__ import annotations

import ast
import dataclasses as _dc
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "auto_patch_v2"
#: the seat sources and attach rules the riders used
RETIRED = frozenset({"rides", "hang", "hung", "ring", "air", "rides_free", "hang_free"})
#: the modules the riders' rule 0 lived in (``model/group_record``'s fields
#: are read below: its member RELATION ``rides:<gid>`` -- a row whose parts
#: touch another group's -- describes a row, it seats nothing)
SEAT_MODULES = ("constraints/group_seat.py", "constraints/group_publish.py",
                "airport/group_attach.py", "airport/group_record.py")


def _literals(path: Path) -> set[str]:
    """Every whole string constant of a module (an f-string's pieces are
    not whole constants: ``f"rides:{g}"`` names a member relation)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    joined = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    return {n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in joined}


def test_no_seat_module_names_a_riding_rule():
    for rel in SEAT_MODULES:
        hit = _literals(SRC / rel) & RETIRED
        assert not hit, f"{rel} names retired rider rule(s) {sorted(hit)}"


def test_the_seat_sources_and_fields_carry_no_rider():
    from auto_patch_v2.constraints import group_publish as GPB
    from auto_patch_v2.constraints import group_seat as GS
    from auto_patch_v2.model.group_record import GroupRecord
    assert not RETIRED & set(GS._SOURCES)
    assert "carrier" not in {f.name for f in _dc.fields(GS.GroupSeat)}
    assert not {"piece", "carrier", "ground_y"} & {f.name for f in _dc.fields(GroupRecord)}
    assert not hasattr(GPB, "_ride")


def test_an_old_plan_record_with_a_carrier_loads_without_it():
    """A rebake plan written before the deletion still loads; its rider
    keys are dropped, never carried into a new plan."""
    from auto_patch_v2.model.group_record import GroupRecord
    d = {"gid": 7, "cls": "building", "pids": [1, 2], "rows": ["u0"], "members": [],
         "piece": "air", "carrier": 3, "ground_y": -1.5}
    rec = GroupRecord.from_dict(d)
    out = rec.to_dict()
    assert rec.gid == 7 and not {"piece", "carrier", "ground_y"} & set(out)


def test_a_piece_attaches_to_its_own_ground_only():
    """12-08p (C): every separate piece's rule is ``zero`` (near its
    anchor: its authored zero on our ground) or ``free`` (its own
    underside); none rides another structure."""
    from auto_patch_v2.airport.group_attach import Piece, attach
    box = np.array([[0.0, 0.0, 1.0, 1.0]])
    pieces = {1: Piece(box, 0, 100.0, 0.0, zero=0.0, near=True),
              2: Piece(box, 0, 100.0, 6.0, zero=0.0, near=True),
              3: Piece(box, 0, 100.0, -9.0, zero=0.0, near=True),
              4: Piece(box, 0, 100.0, 4.0, zero=0.0, near=False),
              5: Piece(np.zeros((0, 4)), 0, 100.0, None)}
    got = attach(pieces, 0.5)
    assert {v.rule for v in got.values()} <= {"zero", "free"}
    assert got[1].rule == "zero" and got[2].rule == "zero" and got[2].aloft_m == 6.0
    assert got[3].rule == "free" and got[4].rule == "free" and got[5].rule == "free"


def test_the_riders_census_is_gone():
    assert not (ROOT / "tools" / "underside_riders.py").exists()
    census = (ROOT / "tools" / "underside_census.py").read_text(encoding="utf-8")
    assert "--riders" not in census and "underside_riders" not in census

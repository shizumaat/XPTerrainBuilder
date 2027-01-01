"""#2291 twins: two pack writes the round-trip verifier refused in the
owner's 1.0.585 run, both the WRITE's text against what DSFTool dumps.

* A definition added out of DSFTool's dump order (``dsf_additions.
  DEF_ORDER``): CYYZ's new 3D-tree ``POLYGON_DEF``s were written after its
  ``NETWORK_DEF``; the re-dump lists every POLYGON_DEF first, so the
  structural rows differed.  :func:`dsf_additions.def_insert_at` is where
  a new definition goes.
* ``DIVISIONS`` is the encoder's cap on the pool cut, and the dump prints
  the cut the geometry needed: TNCM's 8 draped photos hidden left no pool
  and DSFTool printed its default ``DIVISIONS 2``
  (``dsf_write._divisions_reconciled``).

Synthetic texts; the round trips need DSFTool and skip without it.
"""
from __future__ import annotations

import pytest
from auto_patch.dsf_reader import _dsftool_path
from auto_patch_v2.airport import dsf_additions as A
from auto_patch_v2.airport import dsf_write as W
from auto_patch_v2.model.placement import BACKUP_SUFFIX, PlacementPlan, Provenance

HEAD = ("A\n800 written by DSFTool 2.4.0-b1\nDSF2TEXT\n\n"
        "DIVISIONS 16\nHEIGHTS 0.50000 0.0\n"
        "PROPERTY sim/west -63\nPROPERTY sim/east -62\n"
        "PROPERTY sim/north 18\nPROPERTY sim/south 17\n"
        "PROPERTY sim/planet earth\nPROPERTY sim/overlay 1\n")
POLY = ("BEGIN_POLYGON 0 65535 4\nBEGIN_WINDING\n"
        "POLYGON_POINT -62.8 17.9 1.0 1.0\nPOLYGON_POINT -62.9 17.9 0.0 1.0\n"
        "POLYGON_POINT -62.9 17.95 0.0 0.0\nEND_WINDING\nEND_POLYGON\n")
NET = ("BEGIN_SEGMENT 0 1 1 -62.5 17.5 0.000000000\n"
       "END_SEGMENT 2 -62.4 17.5 0.000000000\n")


def _lines(*defs: str) -> list[str]:
    return (HEAD + "".join(d + "\n" for d in defs)).splitlines()


@pytest.mark.parametrize("defs, keyword, after", [
    (("OBJECT_DEF a.obj", "POLYGON_DEF p.pol", "NETWORK_DEF n.net"),
     "POLYGON_DEF", "POLYGON_DEF p.pol"),
    (("OBJECT_DEF a.obj", "NETWORK_DEF n.net"), "POLYGON_DEF", "OBJECT_DEF a.obj"),
    (("POLYGON_DEF p.pol", "NETWORK_DEF n.net"), "OBJECT_DEF", "PROPERTY sim/overlay 1"),
    (("TERRAIN_DEF t", "POLYGON_DEF p.pol", "RASTER_DEF r"), "NETWORK_DEF",
     "POLYGON_DEF p.pol"),
    ((), "POLYGON_DEF", "PROPERTY sim/overlay 1"),
])
def test_a_new_definition_goes_where_dsftool_lists_it(defs, keyword, after):
    lines = _lines(*defs)
    at = A.def_insert_at(lines, keyword)
    assert lines[at - 1] == after
    kinds = [ln.split()[0] for ln in lines[:at] + [keyword] + lines[at:]
             if ln.split()[:1] and ln.split()[0] in A.DEF_ORDER]
    assert kinds == sorted(kinds, key=A.DEF_ORDER.index)


def test_an_object_def_in_a_dump_without_one_goes_ahead_of_the_polygons():
    text = HEAD + "POLYGON_DEF p.pol\nNETWORK_DEF n.net\n" + POLY
    out, idx = A.add_objects(text, [("o4/deck.obj", -62.5, 17.5, 3.0, 0.0)])
    lines = out.split("\n")
    assert idx == [0]
    assert lines.index("OBJECT_DEF o4/deck.obj") < lines.index("POLYGON_DEF p.pol")


@pytest.mark.parametrize("rows", ["", "OBJECT_DEF a.obj\nOBJECT 0 -62.9 17.95 10.0\n"])
@pytest.mark.parametrize("printed, ok", [("2", True), ("8", True), ("16", True),
                                          ("32", False)])
def test_divisions_is_a_cap_never_a_value(rows, printed, ok):
    expected = HEAD + rows
    actual = expected.replace("DIVISIONS 16", f"DIVISIONS {printed}")
    report = W.compare_dumps(expected, actual)
    assert report.ok is ok, report.findings
    lost = W.compare_dumps(expected, expected.replace("DIVISIONS 16\n", ""))
    assert not lost.ok, "a lost DIVISIONS row is still refused"


def _round_trip(tmp_path, text: str) -> W.RoundTripReport:
    tool = _dsftool_path()
    src = tmp_path / "x.text"
    src.write_text(text, encoding="utf-8", newline="\n")
    W.encode(str(src), str(tmp_path / "x.dsf"), tool)
    return W.verify_roundtrip(str(tmp_path / "x.dsf"), text, tool)


@pytest.mark.skipif(_dsftool_path() is None, reason="no DSFTool on this machine")
def test_every_photo_hidden_round_trips(tmp_path):
    """TNCM's shape: polygon definitions only, every one omitted."""
    assert _round_trip(tmp_path, HEAD).ok


@pytest.mark.skipif(_dsftool_path() is None, reason="no DSFTool on this machine")
def test_a_polygon_def_added_beside_a_network_round_trips(tmp_path):
    """CYYZ's shape: a POLYGON_DEF added to a dump that declares a network."""
    lines = _lines("POLYGON_DEF p.pol", "NETWORK_DEF lib/g10/roads.net")
    lines.insert(A.def_insert_at(lines, "POLYGON_DEF"), "POLYGON_DEF q.for")
    text = "\n".join(lines) + "\n" + POLY + POLY.replace(
        "BEGIN_POLYGON 0 65535 4", "BEGIN_POLYGON 1 767 4") + NET
    report = _round_trip(tmp_path, text)
    assert report.ok, report.findings
    wrong = text.replace("POLYGON_DEF q.for\n", "").replace(
        "NETWORK_DEF lib/g10/roads.net\n",
        "NETWORK_DEF lib/g10/roads.net\nPOLYGON_DEF q.for\n")
    assert not _round_trip(tmp_path, wrong).ok, "the old order is the refusal"


def test_the_line_ending_mark_is_not_content():
    """DSFTool prints 'A' on macOS and 'I' on Linux/Windows as the first
    row (CI run 45919109708); the comparison never reads it as a change."""
    other = "I" + HEAD[1:]
    report = W.compare_dumps(HEAD, other)
    assert not any("structural" in f for f in report.findings), report.findings


# ── #2357: a rewrite keeps the pack's own coordinates ───────────────────

@pytest.mark.skipif(_dsftool_path() is None, reason="no DSFTool on this machine")
def test_a_pack_of_fine_pools_keeps_every_coordinate(tmp_path):
    """DSFTool prints ``DIVISIONS 32`` for a file of 1/256 degree pools;
    encoded from that row its points moved by up to 5 cm."""
    tool = _dsftool_path()
    row = [(-62.9 + 0.00731 * k, 17.1 + 0.00537 * k) for k in range(100)]
    body = ("OBJECT_DEF a.obj\nPOLYGON_DEF p.pol\n"
            + "".join(f"OBJECT 0 {x:.9f} {y:.9f} {3.3 * k:.6f}\n"
                      for k, (x, y) in enumerate(row))
            + "".join("BEGIN_POLYGON 0 65535 2\nBEGIN_WINDING\n"
                      + "".join(f"POLYGON_POINT {x + a:.9f} {y + b:.9f}\n"
                                for a, b in ((0, 0), (1.3e-5, 0), (0, 1.7e-5)))
                      + "END_WINDING\nEND_POLYGON\n" for x, y in row))

    def written(name, text):
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
        dsf = W.encode(str(tmp_path / name), str(tmp_path / (name + ".dsf")), tool)
        back = W.dump(dsf, str(tmp_path / (name + ".back")), tool)
        with open(back, encoding="utf-8") as fh:
            return dsf, fh.read()

    def points(text):
        return sorted(tuple(map(float, r.split()[-3:-1] if r.startswith("OBJECT ")
                                else r.split()[1:3]))
                      for r in text.splitlines() if r.startswith(("OBJECT ", "POLYGON_POINT")))

    def drift(a, b):
        a, b = points(a), points(b)
        assert len(a) == len(b)
        return max(min(max(abs(p - q) for p, q in zip(u, v, strict=True)) for v in b)
                   for u in a)

    pack, dump = written("pack", HEAD.replace("DIVISIONS 16", "DIVISIONS 256") + body)
    assert "DIVISIONS 32\n" in dump, "DSFTool prints the cut now: the repair can go"
    _dsf, coarse = written("coarse", dump)
    step = 1 / W.MAX_POOL_CUT / 65535            # 1.3 cm
    assert drift(coarse, dump) > 2.5 * step
    edited = W.with_pool_cut(dump, pack)
    dsf, same = written("fine", edited)
    assert drift(same, dump) < 2 * step
    report = W.verify_roundtrip(dsf, edited, tool)
    assert report.ok, report.findings

    # the pack's own write takes that road
    root = tmp_path / "a pack"
    live = root / "Earth nav data" / "+10-070" / "+17-063.dsf"
    live.parent.mkdir(parents=True)
    with open(pack, "rb") as fh:
        author = fh.read()
    live.write_bytes(author)
    W.write_pack(str(root), PlacementPlan("", "a pack", str(root), str(live),
                                          str(live) + BACKUP_SUFFIX,
                                          Provenance("", "t", "", {})), tool)
    back = W.dump(str(live), str(tmp_path / "live.back"), tool)
    with open(back, encoding="utf-8") as fh:
        assert drift(fh.read(), dump) < 2 * step


@pytest.mark.parametrize("finest, printed, asked", [
    (1040809, 32, W.MAX_POOL_CUT), (64, 32, 64), (16, 32, 32), (None, 32, 32)])
def test_a_tiny_pool_does_not_set_the_encoders_cut(monkeypatch, finest, printed, asked):
    """ENTC +69+018: one pool of 1/1040809 degree took the encoder past 200 GB."""
    monkeypatch.setattr(W._cmds, "finest_cut", lambda _buf: finest)
    assert f"DIVISIONS {asked}\n" in W.with_pool_cut(f"A\nDIVISIONS {printed}\n", "none.dsf")

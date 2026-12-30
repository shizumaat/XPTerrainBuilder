"""Twin for #1747 (owner RULINGS 2026-11-06b (6)): no building pad is minted
from a tunnel-mouth (entrance) object's footprint or walls — the ground meets
the mouth face (``airport/entrance_shade``).  A real building beside the mouth
still gets its pad.  Synthetic OBJ8 and ways; law values read from the tables."""
from __future__ import annotations



def test_every_pad_reader_takes_the_one_path():
    """The mint, its census and the apron shelf all subtract
    ``geom.pad_shade_extra``: a reader that kept the bare sunken-ramp read
    would mint (or census) the pad the others drop."""
    from pathlib import Path

    import auto_patch_v2
    src = Path(auto_patch_v2.__file__).parent
    for rel in ("classify/evidence.py", "constraints/cluster_pad.py",
                "planar/apron_shelf.py"):
        text = (src / rel).read_text(encoding="utf-8")
        assert "pad_shade_extra(airport)" in text, rel
        assert 'getattr(airport, "sunken_ramps", None),' not in text, rel

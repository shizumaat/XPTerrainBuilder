"""AN RNAV APPROACH PUBLISHING LPV MINIMA READS THE FAA "LOWER THAN 3/4
MILE" COLUMN (owner RULINGS 2026-12-10b; ``airport/cifp.
read_cifp_approach_runways``, ``law/reference_code.status_of_classes``).

* the CIFP path-point record ``PRDAT:`` that follows an RNAV / RNP leg and
  lists ``LPV`` makes that runway's class ``lpv``; LNAV/VNAV or LP alone
  stay ``apv``; a PRDAT after a non-RNAV procedure upgrades nothing;
* an ``lpv`` end reads :data:`PRECISION` status (RSA width / length at
  A/B: 45.7 m / 182.9 m) but is not a precision end (no RAOA, no Cat II/III);
* KBIL 07/25 (75 ft, letter B, RNAV R07/R25 with LPV): 45.7 m / 182.9 m —
  the owner's strip edge at 45.3 m from the centreline (2026-12-10) — by the
  class alone; owner 2026-12-11 (#2434): the column needs a full approach
  light system too, and KBIL 07/25 has none: 22.9 m / 91.4 m.
"""
from __future__ import annotations

import pytest
from auto_patch_v2.airport import approach as AP
from auto_patch_v2.airport import cifp as C
from auto_patch_v2.law import Law
from auto_patch_v2.law import reference_code as RC
from auto_patch_v2.law.tables import runway_safety_area_length_m, zone2_half_width_m

_LEG = "APPCH:020,R,{ident}, ,FIX,K1,P,C,E  F, ,010,TF, , , , , ,      ,    ,    ,0740,0060,+,05300;\n"
_PRDAT = "PRDAT:A,{a:>10},A,{b:>10},A,{c:>10}, ,   , ,   , ,   , ,   ,J,S;\n"


def _write(tmp_path, body: str) -> str:
    f = tmp_path / "ZZZZ.dat"
    f.write_text(body, encoding="utf-8", newline="\n")
    return str(f)


def test_prdat_listing_lpv_reads_lpv(tmp_path):
    body = (_LEG.format(ident="R07") + _PRDAT.format(a="LPV", b="LNAV/VNAV", c="LNAV")
            + _LEG.format(ident="R25") + _PRDAT.format(a="", b="LNAV/VNAV", c="LNAV")
            + _LEG.format(ident="H12") + _PRDAT.format(a="LP", b="", c="LNAV")
            + _LEG.format(ident="R30") + _LEG.format(ident="L30")
            + _PRDAT.format(a="LPV", b="", c="")      # after a LOC: upgrades nothing
            + _LEG.format(ident="I28R") + _LEG.format(ident="R28R")
            + _PRDAT.format(a="LPV", b="", c=""))     # pa stays the stronger
    assert C.read_cifp_approach_runways(_write(tmp_path, body)) == {
        "07": "lpv", "25": "apv", "12": "apv", "30": "apv", "28R": "pa"}


def test_lpv_is_the_low_minima_status_not_a_precision_end():
    assert RC.status_of_classes(("lpv", "visual")) == RC.PRECISION
    assert RC.status_of_classes(("apv", "npa")) == RC.INSTRUMENT
    assert RC.stronger_class("lpv", "apv") == "lpv"
    assert RC.stronger_class("lpv", "pa") == "pa"
    assert not RC.is_precision("lpv")
    assert not RC.raoa_applies(Law.for_airport("CYXY"), "lpv")
    assert AP.end_approach("lpv", 2, 2, 1) == ("lpv", False)


def test_kbil_07_25_reads_the_lower_than_three_quarter_mile_rsa():
    faa = Law.for_airport("KBIL")
    letter = RC.runway_code_letter(faa, 75 * 0.3048, False, "D")
    st = RC.status_of_classes(("lpv", "lpv"))
    assert letter == "B"
    assert zone2_half_width_m(faa, "runway", 3, letter, st) == pytest.approx(45.7)
    assert runway_safety_area_length_m(faa, 3, letter, st) == pytest.approx(182.9)
    # the same runway with LNAV/VNAV only keeps the 3/4-mile-and-above column
    apv = RC.status_of_classes(("apv", "apv"))
    assert zone2_half_width_m(faa, "runway", 3, letter, apv) == pytest.approx(22.9)
    assert runway_safety_area_length_m(faa, 3, letter, apv) == pytest.approx(91.4)
    # the end profile reads an lpv end's approach surfaces (the APV ones)
    sk = faa.ruleset.end_skirt
    assert sk.approach_surface["lpv"] == sk.approach_surface["apv"]



def test_census_lpv_columns(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import design_letter_census as DLC
    xp = tmp_path / "XP"
    d = xp / "Global Scenery" / "Global Airports" / "Earth nav data"
    d.mkdir(parents=True)
    (d / "apt.dat").write_text(
        "I\n1200 test\n1 3500 0 0 KZZZ test field\n"
        "100 22.86 1 0 0.25 0 2 0 07 45.80 -108.56 0 0 2 0 0 0 "
        "25 45.81 -108.53 0 0 2 8 0 0\n"
        "100 22.86 1 0 0.25 0 2 0 12 45.80 -108.56 0 0 2 0 0 0 "
        "30 45.81 -108.53 0 0 2 0 0 0\n99\n", encoding="utf-8", newline="\n")
    cifp = tmp_path / "CIFP"
    cifp.mkdir()
    (cifp / "KZZZ.dat").write_text(_LEG.format(ident="R25") + _PRDAT.format(
        a="LPV", b="", c="LNAV") + _LEG.format(ident="R30") + _PRDAT.format(
        a="LPV", b="", c="LNAV"), encoding="utf-8", newline="\n")
    r, r2 = DLC.census(str(xp), custom=False, cifp_dir=str(cifp))
    # 25 has a MALSR (8): the lower-than-3/4-mile column (12-10b, #2434)
    assert (r["classes"], r["status_pre"], r["status"]) == (["visual", "lpv"], 1, 2)
    assert (r["zone2_pre_m"], r["zone2_new_m"], r["rsa_pre_m"], r["rsa_m"]) == \
        (22.9, 45.7, 91.4, 182.9)
    # 30 has no approach lights: 12-10b read it low, #2434 does not
    assert (r2["classes"], r2["status_1210b"], r2["status"], r2["low"]) == \
        (["visual", "lpv"], 2, 1, [False, False])
    assert (r2["zone2_1210b_m"], r2["zone2_new_m"], r2["rsa_1210b_m"], r2["rsa_m"]) == \
        (45.7, 22.9, 182.9, 91.4)
    text = DLC.summarise([r, r2])
    assert "LPV (12-10b) zone-2/RSA changes 1" in text
    assert "approach-light witness (#2434) zone-2/RSA changes vs 12-10b 1" in text


# ── #2434: THE VISIBILITY WITNESS (owner 2026-12-11) ─────────────────────

@pytest.mark.parametrize("cls, lights, low", [
    ("lpv", 0, False), ("lpv", 8, True), ("pa", 0, False), ("pa", 1, True),
    ("pa", 2, True), ("pa", 3, True), ("pa", 4, True), ("pa", 5, True),
    ("pa", 6, False), ("pa", 7, False), ("pa", 9, False), ("pa", 10, False),
    ("pa", 11, False), ("pa", 12, False), ("apv", 8, False), ("npa", 8, False),
    ("visual", 8, False)])
def test_low_minima_needs_a_full_approach_light_system(cls, lights, low):
    """AC 150/5300-13A App. 16 Table A16-1A: < 3/4 SM needs MALSR, SSALR
    or ALSF (Calvert for the ICAO systems); a pa / lpv end only."""
    assert AP.end_low_minima(cls, lights) is low


def test_status_reads_each_ends_witness():
    assert RC.status_of_classes(("lpv", "lpv"), False, (False, False)) == RC.INSTRUMENT
    assert RC.status_of_classes(("lpv", "visual"), False, (True, False)) == RC.PRECISION
    assert RC.status_of_classes(("pa", "apv"), False, (False, True)) == RC.INSTRUMENT
    # no witness (a record written before it): the class alone, as 12-10b
    assert RC.status_of_classes(("lpv", "visual"), False, None) == RC.PRECISION
    assert RC.status_of_classes(("lpv", "visual"), False, (None, None)) == RC.PRECISION


def test_kbil_07_25_without_approach_lights_reads_the_three_quarter_mile_rsa():
    """KBIL 07/25 (75 ft, letter B, RNAV with LPV, row-100 lights 0/0):
    91.4 m x 22.9 m — the lidar plateau the 25 end stands on (#2434)."""
    from types import SimpleNamespace as NS
    faa = Law.for_airport("KBIL")
    rw = NS(ends=(NS(approach="lpv", low_minima=AP.end_low_minima("lpv", 0)),
                  NS(approach="lpv", low_minima=AP.end_low_minima("lpv", 0))),
            instrument=True)
    st = RC.runway_status(rw)
    assert st == RC.INSTRUMENT
    assert zone2_half_width_m(faa, "runway", 3, "B", st) == pytest.approx(22.9)
    assert runway_safety_area_length_m(faa, 3, "B", st) == pytest.approx(91.4)


def test_published_status_reads_the_witness_slots():
    from auto_patch_v2.verify.runway_witness import published_status
    row = ["7/25", 0, 0, 0, 0, 11.43, 0, 0, 91.4, 91.4, 1, 3, "B", "lpv", "lpv", 0, 0,
           0, 0, None, 0, 0]
    assert published_status([row], "7/25") == RC.PRECISION          # before the slots
    assert published_status([row + [0, 0]], "7/25") == RC.INSTRUMENT
    assert published_status([row + [1, 0]], "7/25") == RC.PRECISION

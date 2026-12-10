"""AN RNAV APPROACH PUBLISHING LPV MINIMA READS THE FAA "LOWER THAN 3/4
MILE" COLUMN (owner RULINGS 2026-12-10b; ``airport/cifp.
read_cifp_approach_runways``, ``law/reference_code.status_of_classes``).

* the CIFP path-point record ``PRDAT:`` that follows an RNAV / RNP leg and
  lists ``LPV`` makes that runway's class ``lpv``; LNAV/VNAV or LP alone
  stay ``apv``; a PRDAT after a non-RNAV procedure upgrades nothing;
* an ``lpv`` end reads :data:`PRECISION` status (RSA width / length at
  A/B: 45.7 m / 182.9 m) but is not a precision end (no RAOA, no Cat II/III);
* KBIL 07/25 (75 ft, letter B, RNAV R07/R25 with LPV): 45.7 m / 182.9 m —
  the owner's strip edge at 45.3 m from the centreline (2026-12-10).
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
        "25 45.81 -108.53 0 0 2 0 0 0\n99\n", encoding="utf-8", newline="\n")
    cifp = tmp_path / "CIFP"
    cifp.mkdir()
    (cifp / "KZZZ.dat").write_text(_LEG.format(ident="R25") + _PRDAT.format(
        a="LPV", b="", c="LNAV"), encoding="utf-8", newline="\n")
    (r,) = DLC.census(str(xp), custom=False, cifp_dir=str(cifp))
    assert (r["classes"], r["status_pre"], r["status"]) == (["visual", "lpv"], 1, 2)
    assert (r["zone2_pre_m"], r["zone2_new_m"], r["rsa_pre_m"], r["rsa_m"]) == \
        (22.9, 45.7, 91.4, 182.9)
    assert "LPV (12-10b) zone-2/RSA changes 1" in DLC.summarise([r])

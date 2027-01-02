"""Workstream W-B tests — object-derived bridge terrain (feature B of
``docs/object_terrain_features_spec.md``, stage 1: assembler, gate
replacement, DECK_CARRIED corridor re-source, TERRAIN/PROFILE_CARRIED
suppression, gate-off neutrality).

Fixtures are synthetic (ruling R6): :class:`BridgeStructure` records and a
minimal fake layout / DEM / DSF road network are built in code — no
third-party pack content enters the repository.  The tests drive the
DECISION logic (corridor floor, deck datum, contract partition, road
sourcing, suppression, gate off) rather than the full mesh so they stay
deterministic and independent of a scenery install.
"""

from __future__ import annotations

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.normpath(os.path.join(_HERE, "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from shapely.geometry import Polygon  # noqa: E402

from auto_patch import config  # noqa: E402
from auto_patch.object_terrain_features import (
    BridgeStructure,
    DECK_CARRIED,
    DECK_HARDNESS_HARD_DECK,
)

# A KBNA-ish anchor; the structure frame origin is the same point, so the
# frame→lon/lat→meter round trip is (numerically) the identity and frame
# coordinates read directly as local metres in assertions.
ANCHOR_LATITUDE = 36.124
ANCHOR_LONGITUDE = -86.678
ANCHOR = (ANCHOR_LATITUDE, ANCHOR_LONGITUDE)


@pytest.fixture(autouse=True)
def sandbox_ortho4xp_data_root(tmp_path, monkeypatch):
    """USER RULING 2026-07-15 moved the sidecar caches under the
    Ortho4XP data root (``Airport_mod_cache/<pack>/``).  In a source
    checkout the data root resolves to the current working directory, so
    without this pin any test that exercises the classification /
    road-network cache paths would write ``Airport_mod_cache/`` into the
    repository.  Sandbox every test in this module
    (``ORTHO4XP_DATA_ROOT`` wins ``O4_File_Names.resolve_data_root``)."""
    monkeypatch.setenv("ORTHO4XP_DATA_ROOT",
                       str(tmp_path / "o4_data_root"))


# ---------------------------------------------------------------------------
# synthetic fixtures
# ---------------------------------------------------------------------------

class _FakeDem:
    """A flat DEM: ``alt`` returns a constant for any tile-frame point."""

    def __init__(self, elevation_m: float) -> None:
        self.elevation_m = elevation_m
        self.nodata = -32768

    def alt(self, _xy) -> float:
        return self.elevation_m


class _FakeLayout:
    """Minimal layout stand-in: anchor, shapes, and the projection /
    canonical-registry surface the pin writers and the solver seeding
    touch (stage 2)."""


    def ll_to_m(self, latitude: float, longitude: float):
        return self._to_meters(longitude, latitude)

    def m_to_ll(self, x: float, y: float):
        return self._meters_to_lat_lon(x, y)


def _deck_rectangle_frame(
    length_m: float = 131.0, half_width_m: float = 27.5
) -> Polygon:
    """A deck footprint in the structure frame: a rectangle from x=0 to
    x=length along the axis, centred on z=0."""
    return Polygon(
        [
            (0.0, -half_width_m),
            (length_m, -half_width_m),
            (length_m, half_width_m),
            (0.0, half_width_m),
        ]
    )


def _bridge(
    *,
    contract: str = DECK_CARRIED,
    deck_hardness: str = DECK_HARDNESS_HARD_DECK,
    hard_deck: bool = True,
    deck_top_y_m: float = 5.99,
    clearance_underside_y_m: float | None = 4.2,
    ceiling_y_m: float | None = 4.8,
    absolute_deck_elevation_m: float | None = 167.0,
    length_m: float = 131.0,
    resource: str = "Objects/Bridges/taxiway_L.obj",
) -> BridgeStructure:
    deck_polygon = _deck_rectangle_frame(length_m=length_m)
    return BridgeStructure(
        object_resources=[resource],
        anchor_longitude_latitude=(ANCHOR_LONGITUDE, ANCHOR_LATITUDE),
        frame_origin_longitude_latitude=(ANCHOR_LONGITUDE, ANCHOR_LATITUDE),
        heading_degrees=0.0,
        deck_polygon=deck_polygon,
        deck_top_profile=[(0.0, deck_top_y_m), (length_m, deck_top_y_m)],
        deck_top_y_m=deck_top_y_m,
        deck_end_elevations_y_m=(deck_top_y_m, deck_top_y_m),
        deck_length_m=length_m,
        deck_width_m=55.0,
        ceiling_y_m=ceiling_y_m,
        clearance_underside_y_m=clearance_underside_y_m,
        abutment_lines=[
            ((0.0, -27.5), (0.0, 27.5)),
            ((length_m, -27.5), (length_m, 27.5)),
        ],
        abutment_reaches_grade=(True, True),
        contract=contract,
        absolute_deck_elevation_m=absolute_deck_elevation_m,
        hard_deck=hard_deck,
        deck_hardness=deck_hardness,
    )


class _Classification:
    """Just enough of ``ClassificationResult`` for the emitter."""

    def __init__(self, bridges_list) -> None:
        self.bridges = list(bridges_list)
        self.tunnels: list = []
        self.exclusions: list = []
        self.refusals: list = []


# ---------------------------------------------------------------------------
# pure decision helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# object-sourced corridor emission
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# portal OUTWARD ramp width (user ruling 2026-07-15, KBNA 02C)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# gate-off neutrality
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# assembler tile-path helper
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# ruling R4 — Phase 2 y-bake exclusion wiring
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# classification reads AUTHORED geometry (ruling R1 parity)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# cold-scan progress (2026-08-09: the app window looked hung for ~8 min
# while the OTHH Aeroscape pack's classification cache rebuilt with no
# progress event — the cold classify path now reports through
# progress.substep, the channel the driver's pool queue drains)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2 — bridge laws (grade_law lockstep source)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2 — deck-end pin insertion (seam-anchor idiom)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2 — solver seeding honours the bridge pin registry
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2 — crossing floor producer + validator lockstep
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2b — capture band, causeway plates, road-carried, deconflict order
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2b iteration 3 — routing-evidence discriminator + R8 flush seat
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# ruling R12 — building-pad removal + by-construction pass immunity
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# stage 2b iteration 5 — approach keep-out + lip coverage geometry
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# ruling R4 breadth (round 6) — anchor-family sibling exclusion
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# round 8 — flat-by-law plates ship per-node alt_abs (mesh-consumer reality)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# per-DSF sibling road-network sidecar cache
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 2026-07-15 defects A+B (KBNA Donelson) — approach-chain continuity,
# [H,L,L,H] slope orientation, and the corridor-plate weld
# ---------------------------------------------------------------------------


def _open_ring(polygon):
    ring = list(polygon.exterior.coords)
    return ring[:-1] if ring[0] == ring[-1] else ring


# ---------------------------------------------------------------------------
# W1b — the deck-flush outcome (owner ruling 2026-07-31)
# ---------------------------------------------------------------------------


class TestBridgeRampFillLaw:
    """The grade-capped FILL envelope — the mirror of the OLS road cut.

    ``z(s) = max(ground(s), deck_end - grade * s)``.  Two properties make
    it a ramp rather than the linear blend the tunnel corridor uses:
    it never cuts below the DEM, and its descent is capped.
    """

    @staticmethod
    def _profile(deck_end, grounds, step, grade):
        return [
            max(ground, deck_end - grade * (index * step))
            for index, ground in enumerate(grounds)
        ]

    def test_never_cuts_below_the_ground(self):
        """A rise between the deck end and the ramp's end must not be
        dug through — the linear blend to the far ground would."""
        deck_end = 1.0
        grounds = [0.0, 0.0, 6.0, 0.0, 0.0]      # a knoll at station 2
        profile = self._profile(deck_end, grounds, 10.0, 0.04)
        assert all(z >= g - 1e-9 for z, g in zip(profile, grounds))
        linear = [
            (1.0 - i / 4.0) * deck_end + (i / 4.0) * grounds[i]
            for i in range(5)
        ]
        assert linear[2] < grounds[2], (
            "the tunnel-corridor blend digs through the knoll — the "
            "reason the ramp needs its own law"
        )

    def test_descent_is_grade_capped(self):
        grade, step = 0.04, 10.0
        grounds = [0.0] * 40
        profile = self._profile(10.0, grounds, step, grade)
        for near, far in zip(profile, profile[1:]):
            assert (near - far) <= grade * step + 1e-9

    def test_anchored_exactly_on_the_deck_end(self):
        profile = self._profile(3.0, [0.0] * 10, 10.0, 0.04)
        assert profile[0] == pytest.approx(3.0)

    def test_reaches_the_ground_and_stays(self):
        """Past the point where the cap has shed the whole rise the ramp
        is the ground — no plate hovering over terrain."""
        grade, step, deck_end = 0.04, 10.0, 1.2
        profile = self._profile(deck_end, [0.0] * 12, step, grade)
        settled = deck_end / grade          # 30 m
        for index, z in enumerate(profile):
            if index * step > settled:
                assert z == pytest.approx(0.0)

    def test_config_defaults_are_sane(self):
        assert config.OBJECT_BRIDGE_RAMP in (True, False)
        assert config.BRIDGE_RAMP_MIN_RISE_M > 0.0
        assert config.BRIDGE_RAMP_MAX_LENGTH_M > config.BRIDGE_RAMP_STEP_M
        # One navigable-ramp number shared with the tunnel ramp.
        assert config.TUNNEL_RAMP_MAX_GRADE > 0.0


# ---------------------------------------------------------------------------
# R6-3 — flush-deck bridges over water seat at abutment grade
# (docs/specs/round6-othh-residuals-spec.md, owner in-sim residual)
# ---------------------------------------------------------------------------

class TestBridgeAbutmentSeat:
    """R6-3, post-mesh side.  OTHH ``Bridge_01`` is a cosmetic flush deck
    classified TERRAIN_CARRIED: its resources are R4-EXCLUDED from the
    y-bake and it simply drapes — and its anchor sits over WATER, so it
    draped ~3.96 m below the ground its own abutments stand on.  The law
    lifts it to the abutment-grade median; a bridge whose anchor samples
    land within the reseat threshold is left exactly as before."""

    @pytest.fixture(autouse=True)
    def _sandbox(self, tmp_path, monkeypatch):
        # Every sidecar cache under the test's own root, and off: the arm
        # must compute, never inherit another arm's answer.
        monkeypatch.setenv("ORTHO4XP_DATA_ROOT", str(tmp_path / "o4root"))
        monkeypatch.setenv("O4_OBJECT_EXCLUSION_CACHE", "0")
        monkeypatch.setenv("O4_OBJECT_PARTITION_CACHE", "0")
        monkeypatch.setenv("O4_REANCHOR_SHORT_CIRCUIT", "0")

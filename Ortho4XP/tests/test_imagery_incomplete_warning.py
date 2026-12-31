"""A tile whose photos have white parts because the source has no imagery
there SAYS so, once, loudly (``UI.loud_warning`` reaches both UIs' consoles
and Ortho4XP.log).  A photo the source did not answer for is not saved at
all: ``test_imagery_no_white.py``."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

import O4_Imagery_Utils as IMG  # noqa: E402


@pytest.fixture(autouse=True)
def clean_register(monkeypatch):
    monkeypatch.setattr(IMG, "blank_imgs", {})


def test_a_tile_without_blank_parts_says_nothing():
    IMG.blank_imgs["+48-006"] = {"1_2_BI16.jpg": "BI"}
    assert IMG.blank_texture_warning("+30+031") is None


def test_the_count_and_every_source_are_named():
    IMG.blank_imgs["+30+031"] = {"1_2_a16.jpg": "USA2", "3_4_b16.jpg": "BI"}
    message = IMG.blank_texture_warning("+30+031")
    assert message.startswith("WARNING: tile +30+031 has 2 textures with")
    assert "BI, USA2" in message, "sorted, so the line is deterministic"
    IMG.blank_imgs["+30+031"] = {"1_2_BI16.jpg": "BI"}
    assert "1 texture with" in IMG.blank_texture_warning("+30+031")


class _Tile:
    def __init__(self, lat, lon):
        self.lat = lat
        self.lon = lon


def test_the_step_emits_it_through_loud_warning(monkeypatch):
    """The channel matters: loud_warning is the one that reaches both
    UIs' consoles and Ortho4XP.log. No new wire event was added."""
    import O4_Tile_Utils as TILE
    import O4_UI_Utils as UI

    said = []
    monkeypatch.setattr(UI, "loud_warning", lambda *a: said.append(a))
    IMG.blank_imgs["+30+031"] = {"1_2_BI16.jpg": "BI"}
    TILE.warn_if_imagery_incomplete(_Tile(30, 31))
    assert len(said) == 1
    assert "1 texture" in said[0][0] and "BI" in said[0][0]


def test_a_complete_step_is_silent(monkeypatch):
    import O4_Tile_Utils as TILE
    import O4_UI_Utils as UI

    said = []
    monkeypatch.setattr(UI, "loud_warning", lambda *a: said.append(a))
    assert TILE.warn_if_imagery_incomplete(_Tile(30, 31)) is None
    assert said == []

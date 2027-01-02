"""#2384: a tile's frame has one writer at a time, and a straddling
airport's build composes a neighbour tile only once that tile's own fetch
is done (``O4_Tile_Frame_Lock``)."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import O4_File_Names as FNAMES  # noqa: E402
import O4_Tile_Frame_Lock as FRAME_LOCK  # noqa: E402


@pytest.fixture
def elevation(tmp_path, monkeypatch):
    monkeypatch.setattr(FNAMES, "Elevation_dir", str(tmp_path))
    return tmp_path


def test_the_lock_sits_beside_the_base_raster(elevation):
    path = FRAME_LOCK.lock_path(48, 2)
    assert path == os.path.join(str(elevation), "+40+000",
                                ".N48E002.frame.lock")


def test_a_free_frame_is_no_wait_and_no_write(elevation):
    t0 = time.monotonic()
    FRAME_LOCK.await_settled(48, 2)
    assert time.monotonic() - t0 < 1.0
    assert list(elevation.iterdir()) == []


def test_a_tile_with_no_folder_is_fetched_unlocked(elevation):
    with FRAME_LOCK.holding(48, 2) as held:
        assert held
    assert list(elevation.iterdir()) == []      # nothing created


def test_a_fetch_in_progress_in_another_process_is_waited_for(elevation):
    marker = elevation / "holding"
    (elevation / "+40+000").mkdir()
    script = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(ROOT / "src")!r})
        import O4_File_Names as FNAMES
        FNAMES.Elevation_dir = {str(elevation)!r}
        import O4_Tile_Frame_Lock as FRAME_LOCK
        with FRAME_LOCK.holding(48, 2) as held:
            assert held
            open({str(marker)!r}, "w", encoding="utf-8", newline="\\n").close()
            time.sleep(1.5)
    """)
    child = subprocess.Popen([sys.executable, "-c", script])
    try:
        deadline = time.monotonic() + 30
        while not marker.exists():
            assert time.monotonic() < deadline, "the holder never started"
            time.sleep(0.02)
        t0 = time.monotonic()
        said = []
        FRAME_LOCK.await_settled(48, 2, on_join=lambda: said.append(1))
        waited = time.monotonic() - t0
    finally:
        child.wait(timeout=30)
    assert child.returncode == 0
    assert waited > 0.5 and said == [1]


def test_a_lazily_composed_tile_waits_for_its_frame(monkeypatch):
    """``ProductionDem._compose`` asks the frame lock of the tile it
    composes before it reads anything of it."""
    from auto_patch_v2.airport import dem_production
    asked = []

    class _Stop(Exception):
        pass

    def core_tile(self, lat, lon):
        return object()

    def expects_inset(self, tile):
        assert asked == [(48, 2)]           # the wait came first
        raise _Stop

    monkeypatch.setattr(FRAME_LOCK, "await_settled",
                        lambda lat, lon, **_kw: asked.append((lat, lon)))
    monkeypatch.setattr(dem_production.ProductionDem, "_core_tile", core_tile)
    monkeypatch.setattr(dem_production.ProductionDem, "_expects_inset",
                        expects_inset)
    dem = dem_production.ProductionDem.__new__(dem_production.ProductionDem)
    with pytest.raises(_Stop):
        dem._compose(48, 2)

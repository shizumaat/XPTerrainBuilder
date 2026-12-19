"""Twin for ``tools/harness/critic.py`` (lane lcritic): the plausibility
critic's renderer, scene photo, rubric request and report, headless.

A synthetic scene -- a flat 200 m ground square and a 10 m cube floating
5 m over it -- must rasterise with the nearer surface winning, map an image
box back to the world point under it (top and oblique views), and cast the
cube's shadow away from the cube.  The orthophoto mosaic reads the cache's
own file names; the review page carries the rubric and every image; an
answer is checked against the schema; ingested findings map to lat/lon
through the saved world points and land on the contact sheet.  No network,
no ``anthropic`` (owner RULINGS 2026-12-10a)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools" / "harness"))
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE.parent / "src"))

import critic as C  # noqa: E402
import critic_model as CM  # noqa: E402
import critic_render as CR  # noqa: E402
import critic_scene as CS  # noqa: E402
import drawn_site as DS  # noqa: E402


def _quad(x0, y0, x1, y1, z) -> np.ndarray:
    a, b, c, d = (x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)
    return np.array([[a, b, c], [a, c, d]], dtype=float)


def _cube(cx, cy, z0, s) -> np.ndarray:
    h = s / 2
    v = np.array([[cx + dx, cy + dy, z0 + dz] for dz in (0, s) for dy in (-h, h) for dx in (-h, h)])
    faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    return np.array([[v[a], v[b], v[c]] for a, b, c, d in faces] +
                    [[v[a], v[c], v[d]] for a, b, c, d in faces])


@pytest.fixture()
def scene():
    ground = _quad(-100, -100, 100, 100, 0.0)
    cube = _cube(0.0, 0.0, 5.0, 10.0)
    tris = np.concatenate([ground, cube])
    colour = np.array([CS.NO_PHOTO] * 2 + [CS.STRUCTURE] * 12, dtype=np.uint8)
    mask = np.array([True] * 2 + [False] * 12)
    return tris, colour, mask


def test_views_and_cameras():
    assert C.known_view("bare_lo_se") and C.known_view("top") and not C.known_view("up")
    assert C.camera("bare_top", 50.0, 64).kind == "ortho"
    cam = C.camera("lo_n", 50.0, 64)
    assert cam.kind == "persp" and cam.eye[1] > 0 and cam.H == 40


def test_rasterise_nearer_wins():
    far = _quad(0, 0, 10, 10, 0.0)
    near = _quad(0, 0, 10, 10, 3.0)
    cam = CR.top_camera(10.0, 40)
    tris = np.concatenate([far, near])
    xy, key, _q = cam.project(tris)
    ids, _lam = CR.rasterise(xy, key, 40, 40)
    covered = ids[ids >= 0]
    assert covered.size and set(covered.tolist()) <= {2, 3}


def test_top_view_maps_box_to_world(scene):
    tris, colour, mask = scene
    v = CR.render("top", CR.top_camera(50.0, 200), tris, colour, mask, None, None)
    p = CR.view_point(v, (0.48, 0.48, 0.52, 0.52))
    assert p is not None and abs(p[0]) < 2 and abs(p[1]) < 2 and abs(p[2] - 15.0) < 0.1
    p = CR.view_point(v, (0.9, 0.1, 0.95, 0.15))     # north-east ground
    assert p[0] > 30 and p[1] > 30 and abs(p[2]) < 0.1


def test_oblique_view_sees_cube_and_ground(scene):
    tris, colour, mask = scene
    cam = CR.orbit_camera(50.0, 225.0, 35.0, 320, 200, 0.0)
    v = CR.render("sw", cam, tris, colour, mask, None, None)
    hit = np.isfinite(v.world).all(-1)
    assert hit.mean() > 0.5
    z = v.world[..., 2][hit]
    assert (z > 4.9).any() and (np.abs(z) < 0.01).any()
    p = CR.view_point(v, (0.0, 0.0, 0.01, 0.01))
    assert p is None or np.isfinite(p).all()


def test_shadow_falls_off_the_floating_cube(scene):
    tris, _c, _m = scene
    sm = CR.ShadowMap(tris, 50.0, size=400)
    s = CR.sun_vector()
    # the cube's shadow on the ground: from its centre away from the sun
    t = 10.0 / s[2]
    cast = np.array([[-s[0] * t, -s[1] * t, 0.0]])
    assert not sm.lit(cast)[0]
    assert sm.lit(np.array([[60.0, -60.0, 0.0]]))[0]


def test_orthophoto_reads_the_cache_names(tmp_path):
    import O4_File_Names as FNAMES
    import O4_Geo_Utils as GEO
    from PIL import Image
    lat, lon, zl = 45.5, 10.5, 12
    px, py = GEO.wgs84_to_pix(lat, lon, zl)
    cx, cy = px // CS.CHUNK_PX, py // CS.CHUNK_PX
    d = tmp_path / "+40+010" / "+45+010" / f"Prov_{zl}"
    d.mkdir(parents=True)
    Image.new("RGB", (CS.CHUNK_PX, CS.CHUNK_PX), (10, 200, 30)).save(
        d / FNAMES.jpeg_file_name_from_attributes(cx * 16, cy * 16, zl, "Prov"))
    fr = DS.Frame(lat, lon)
    box = (lon - 0.001, lat - 0.001, lon + 0.001, lat + 0.001)
    photo, src = CS.orthophoto(box, fr, str(tmp_path), 18)
    assert src == f"Prov ZL{zl}"
    rgb = photo(np.array([0.0, 20.0]), np.array([0.0, -20.0]))
    assert np.abs(rgb.astype(int) - [10, 200, 30]).max() < 12
    none, why = CS.orthophoto(box, fr, str(tmp_path), zl - 1)
    assert none is None and "no cached orthophoto" in why


def _answer(**over) -> dict:
    f = {"category": "floating_object", "view": "top", "box": [480, 480, 520, 520],
         "severity": "major", "confidence": 0.9, "description": "cube"}
    f.update(over)
    return {"plausible": False, "summary": "a cube floats", "findings": [f]}


def test_check_answers():
    assert CM.check(CM.empty_answer(), ["top"]) == []
    assert CM.check(_answer(), ["top", "ne"]) == []
    assert any("not in" in e for e in CM.check(_answer(category="cube"), ["top"]))
    assert any("not rendered" in e for e in CM.check(_answer(view="sw"), ["top"]))
    assert any("0..1000" in e for e in CM.check(_answer(box=[0, 0, 1200, 5]), ["top"]))
    assert any("box" in e for e in CM.check(_answer(box=[0, 0, 5]), ["top"]))
    assert any("confidence" in e for e in CM.check(_answer(confidence=2), ["top"]))
    assert any("missing summary" in e for e in CM.check({"plausible": True, "findings": []}, []))
    assert any("unknown key" in e for e in CM.check(dict(CM.empty_answer(), x=1), []))
    assert any("expected boolean" in e
               for e in CM.check(dict(CM.empty_answer(), plausible="yes"), []))


def test_review_page_and_no_api():
    site = {"name": "s1", "lat": 45.5, "lon": 10.5, "radius_m": 50.0, "line": "Site s1 ...",
            "images": {"top": "img/s1_top.png", "bare_ne": "img/s1_bare_ne.png"}}
    page = CM.review_md("t", "/o", [site])
    assert CM.RUBRIC in page and "blocked_tunnel_or_portal" in page
    assert page.index("/o/img/s1_top.png") < page.index("/o/img/s1_bare_ne.png")
    assert "--answers /o/answers.json --out /o" in page and 'sites["s1"]' in page
    for mod in (C, CM):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "import anthropic" not in src and "ANTHROPIC_API_KEY" not in src
    assert "anthropic" not in sys.modules


def test_gate_sites_and_unique(tmp_path):
    gate = {"judged": {"judged_sites": [["a", 45.5, 10.5, 150.0], ["b", 45.50001, 10.5, 30]]},
            "roads": {"sites": [{"site": "a", "verdict": "FAIL", "lat": 45.501, "lon": 10.5}]},
            "objects": {"sites": [{"site": "o", "verdict": "PASS", "lat": 45.6, "lon": 10.5}]}}
    p = tmp_path / "g.json"
    p.write_text(json.dumps(gate), encoding="utf-8", newline="\n")
    sites = C.unique(C.gate_sites(str(p), 80.0), 40.0, 120.0)
    assert [s.name for s in sites] == ["a", "roads:a"]
    assert sites[0].radius_m == 120.0
    grid = C.grid_sites(np.array([[45.5, 10.5], [45.51, 10.52]]), 500.0)
    assert len(grid) >= 4 and all(s.radius_m == 250.0 for s in grid)


def test_findings_map_to_latlon_and_sheet(scene, tmp_path):
    tris, colour, mask = scene
    site = DS.Site("s1", 45.5, 10.5, 50.0)
    v = CR.render("top", CR.top_camera(50.0, 200), tris, colour, mask, None, None)
    answer = _answer()
    finds = C.critique(site, 100.0, [v], answer)
    assert finds[0]["lat"] == pytest.approx(45.5, abs=2e-5)
    assert finds[0]["z_m"] == pytest.approx(115.0, abs=0.1)
    # the ingest path: world points saved every WORLD_STRIDE-th pixel
    (tmp_path / "world").mkdir()
    np.savez_compressed(tmp_path / "world" / "s1.npz",
                        top=v.world[::C.WORLD_STRIDE, ::C.WORLD_STRIDE].astype(np.float32))
    rep = {"label": "t", "model_status": "awaiting answers", "images": 1,
           "sites": [{"name": "s1", "lat": 45.5, "lon": 10.5, "radius_m": 50.0, "z0": 100.0,
                      "images": {"top": "img/s1_top.png"}, "world": "world/s1.npz",
                      "answer": None}]}
    (tmp_path / "critic.json").write_text(json.dumps(rep), encoding="utf-8", newline="\n")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"sites": {"s1": _answer(view="ne"), "s2": {}}}),
                   encoding="utf-8", newline="\n")
    assert C.main(["--answers", str(bad), "--out", str(tmp_path)]) == 2
    good = tmp_path / "answers.json"
    good.write_text(json.dumps({"sites": {"s1": answer}}), encoding="utf-8", newline="\n")
    assert C.main(["--answers", str(good), "--out", str(tmp_path)]) == 0
    out = json.loads((tmp_path / "critic.json").read_text(encoding="utf-8"))
    f = out["sites"][0]["findings"][0]
    assert f["lat"] == pytest.approx(45.5, abs=5e-5) and f["z_m"] == pytest.approx(115.0, abs=0.2)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "floating_object" in page and 'class="box major"' in page
    assert "Claude Code session" in page
    assert len(C.png(v.rgb)) > 100

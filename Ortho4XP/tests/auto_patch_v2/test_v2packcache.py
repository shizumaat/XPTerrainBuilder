"""#27 / #362: the pack walk is taken once per tile (T2b), a released pool
gives each task a fresh worker (S4), and the freeze's partition-code digest
IS the checkout's (K3)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from auto_patch_v2.airport import partition_cache as PC  # noqa: E402


def _pack(tmp: Path) -> Path:
    root = tmp / "c_NLD TNCM_1_Apt"
    (root / "Earth nav data").mkdir(parents=True)
    (root / "Earth nav data" / "apt.dat").write_text("I\n1100\n", encoding="utf-8", newline="")
    (root / "Objects").mkdir()
    (root / "Objects" / "HillBush.obj").write_text("A\n800\nOBJ\n# bushes\n", encoding="utf-8", newline="")
    (root / "Objects" / "Terminal.obj").write_text("A\n800\nOBJ\n# terminal\n", encoding="utf-8", newline="")
    return root


@pytest.fixture()
def world(tmp_path):
    root = _pack(tmp_path)
    dump = tmp_path / "+18-064.dsf.84ffe846.text"
    dump.write_text("OBJECT_DEF Objects/HillBush.obj\n", encoding="utf-8", newline="")
    return root, str(dump), str(tmp_path / "mod")


def test_t2b_the_parent_walks_each_pack_root_once(world, monkeypatch):
    from auto_patch import driver as D
    root, _dump, _mod = world

    class _Sel:
        pass

    sel = _Sel()
    sel.root = str(root)
    import auto_patch_v2.airport.pack as P
    monkeypatch.setattr(P, "select_pack", lambda xp, icao, law=None: sel)
    calls = []
    real = PC.pristine_stamps
    monkeypatch.setattr(PC, "pristine_stamps", lambda r: calls.append(r) or real(r))
    tasks = [{"icao": "TNCM", "xp_root": "/x"}, {"icao": "TFFG", "xp_root": "/x"}]
    walks = D._seed_pack_walks(tasks)
    assert calls == [str(root)]
    assert set(walks) == {str(root)}
    assert tasks[0]["pack_pristine"] == tasks[1]["pack_pristine"] == {str(root): walks[str(root)]}


def _pid(_x):
    return os.getpid()


def test_s4_a_released_pool_gives_each_task_a_fresh_worker():
    import concurrent.futures as cf
    import multiprocessing as mp
    ex = cf.ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"),
                                max_tasks_per_child=1)
    try:
        pids = list(ex.map(_pid, range(2)))
    finally:
        ex.shutdown(wait=True)
    assert pids[0] != pids[1]


from auto_patch_v2.airport import partition_code as PCODE  # noqa: E402


def test_k3_the_freeze_digest_is_the_checkouts(tmp_path, monkeypatch):
    import ast
    import runpy
    src = ROOT / "src"
    mod_path = src / "auto_patch_v2" / "airport" / "partition_code.py"
    # the specs run this file with runpy: stdlib only, no relative import;
    # the shared mechanism (``O4_Code_Closure``, #842) is imported, or run
    # by path when the specs execute this file by path
    tree = ast.parse(mod_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in ("__future__",), node.module
        if isinstance(node, ast.Import):
            assert {n.name for n in node.names} <= {"os", "runpy", "O4_Code_Closure"}
    ns = runpy.run_path(str(mod_path))
    out = ns["write_freeze_digest"](str(src), str(tmp_path / "o4"))
    assert os.path.basename(out) == PCODE.DIGEST_FILENAME
    monkeypatch.setattr(PC, "_CODE_DIGEST", None)
    assert PCODE.frozen_digest(str(tmp_path / "o4")) == PC.code_digest()
    assert PCODE.frozen_digest(str(tmp_path)) is None           # a checkout
    (tmp_path / PCODE.DIGEST_FILENAME).write_text("not a digest\n", encoding="ascii", newline="\n")
    assert PCODE.frozen_digest(str(tmp_path)) is None
    with pytest.raises(SystemExit):                # a listed module with no source
        ns["write_freeze_digest"](str(tmp_path), str(tmp_path / "o5"))
    # both specs take it and bundle it beside the module that reads it
    for spec in ("Ortho4XP.spec", "Ortho4XP_Qt.spec"):
        text = (ROOT / spec).read_text(encoding="utf-8")
        assert '["write_freeze_digest"]("src"' in text, spec
        assert '(_partition_digest_file, os.path.join("auto_patch_v2", "airport"))' in text, spec

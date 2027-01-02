"""``build_airport.py --trace-code`` (``tools/harness/code_trace.py``): the
code objects under ``src`` a build runs — once each, its spawned workers'
too, and nothing outside ``src``."""
import os
import subprocess
import sys
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[1] / "tools" / "harness"

MAIN = '''
import multiprocessing as mp, os, sys
sys.path.insert(0, %(harness)r)
sys.path.insert(0, %(src)r)
import code_trace
def outside():
    pass
if __name__ == "__mp_main__":
    code_trace.start_from_env(%(src)r)
if __name__ == "__main__":
    code_trace.start(%(out)r, %(src)r)
    import traced
    traced.here(); traced.here(); outside()
    p = mp.get_context("spawn").Process(target=traced.in_worker)
    p.start(); p.join()
'''


def test_the_trace_names_what_ran_in_every_process(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "traced.py").write_text(
        "import os\ndef here():\n    pass\ndef in_worker():\n    os._exit(0)\n"
        "def never():\n    pass\n", encoding="utf-8", newline="\n")
    main = tmp_path / "main.py"
    main.write_text(MAIN % {"harness": str(HARNESS), "src": str(src),
                            "out": str(out)}, encoding="utf-8", newline="\n")
    env = {k: v for k, v in os.environ.items() if k != "O4_TRACE_CODE_DIR"}
    subprocess.run([sys.executable, str(main)], check=True, env=env)
    rows = [line.split("\t")[:2] for p in out.glob("*.tsv")
            for line in p.read_text(encoding="utf-8").splitlines()]
    assert len(list(out.glob("*.tsv"))) == 2
    assert sorted(rows) == sorted([["traced.py", "<module>"]] * 2 + [
        ["traced.py", "here"], ["traced.py", "in_worker"]])


def test_the_census_says_at_how_many_airports_a_rule_acts(tmp_path, monkeypatch):
    """A rule asked at both airports and acting at one: its acting line counts one."""
    src = tmp_path / "src"
    (src / "auto_patch_v2").mkdir(parents=True)
    (src / "auto_patch_v2" / "rule.py").write_text(
        "def rule(n):\n    if n:\n        return 1\n    return 0\n\n\n"
        "def never():\n    return 2\n", encoding="utf-8", newline="\n")
    env = {k: v for k, v in os.environ.items() if k != "O4_TRACE_CODE_DIR"}
    env["O4_TRACE_CODE_LINES"] = "1"
    for icao, n in (("AAAA", 0), ("BBBB", 1)):
        code = ("import sys; sys.path[:0] = [%r, %r]; import code_trace as c; "
                "c.start(%r, %r); from auto_patch_v2.rule import rule; rule(%d)" % (
                    str(HARNESS), str(src), str(tmp_path / "out" / icao), str(src), n))
        subprocess.run([sys.executable, "-c", code], check=True, env=env)
    monkeypatch.syspath_prepend(str(HARNESS))
    import code_trace
    rule, never = code_trace.census(str(tmp_path / "out"), str(src))
    assert (rule["name"], rule["ran_at"], rule["airports"]) == (
        "rule", [2, 1, 1], ["AAAA", "BBBB"])
    assert (never["name"], never["ran_at"]) == ("never", [0])

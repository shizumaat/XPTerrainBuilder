"""#83: the pid-liveness probe is a probe on every platform.

``os.kill(pid, 0)`` on Windows is ``GenerateConsoleCtrlEvent`` (CTRL_C_EVENT
is 0): it raised for a dead pid, the band lock never read its owner dead,
and the stale-lock test polled until pytest-timeout killed the xdist worker.
"""

import os
import subprocess
import sys
import threading

import O4_Process_Liveness as PROC


def test_own_process_is_alive():
    assert PROC.pid_is_alive(os.getpid()) is True


def test_a_reaped_child_is_dead():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    # The Popen still holds its handle on Windows: the process OBJECT
    # exists, the process does not.  Must read dead, not undeterminable.
    assert PROC.pid_is_alive(child.pid) is False


def test_a_running_child_is_alive_and_is_not_signalled():
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert PROC.pid_is_alive(child.pid) is True
        assert child.poll() is None, "the probe must not kill its target"
    finally:
        child.kill()
        child.wait()


def test_nonsense_pids_are_undeterminable():
    assert PROC.pid_is_alive(0) is None
    assert PROC.pid_is_alive(-5) is None
    assert PROC.pid_is_alive("not a pid") is None


def test_no_engine_liveness_probe_uses_os_kill_signal_zero():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for rel in ("src/O4_Bathymetry_Band.py", "src/o4_engine/jsonl.py"):
        with open(os.path.join(here, rel), encoding="utf-8") as handle:
            source = handle.read()
        assert ", 0)" not in "".join(
            line for line in source.splitlines()
            if "os.kill(" in line and not line.lstrip().startswith("#")), rel


_ENGINE = """
import multiprocessing, sys, threading, time
sys.path.insert(0, {src!r})
import O4_Process_Liveness as PROC

def main():
    PROC.give_children_no_input()
    got = []
    threading.Thread(target=lambda: got.append(sys.stdin.readline()),
                     daemon=True).start()
    time.sleep(1.0)                      # the read is waiting on the pipe
    child = multiprocessing.get_context("spawn").Process(
        target=len, args=(b"x" * 1000000,), daemon=True)
    child.start()                        # more than a pipe holds
    child.join()
    print("worker", child.exitcode, flush=True)
    while not got:
        time.sleep(0.05)
    print("read", got[0].strip(), flush=True)

if __name__ == "__main__":
    main()
"""


def test_a_process_waiting_for_commands_can_start_a_worker(tmp_path):
    """The engine's shape: one thread waits on the command pipe while a build
    starts a worker.  On Windows the worker waited for the next command."""
    script = tmp_path / "engine.py"
    script.write_text(_ENGINE.format(src=os.path.dirname(PROC.__file__)),
                      encoding="utf-8", newline="\n")
    engine = subprocess.Popen([sys.executable, str(script)], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    said: list = []
    reader = threading.Thread(target=lambda: said.append(engine.stdout.readline()),
                              daemon=True)
    reader.start()
    try:
        reader.join(60)
        assert [s.strip() for s in said] == ["worker 0"]
        out, _ = engine.communicate("hello\n", timeout=30)
        assert out.strip() == "read hello", "the engine still hears its commands"
    finally:
        engine.kill()
        engine.wait()

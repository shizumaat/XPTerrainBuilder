"""Ask before a LARGE elevation download; remember the answer per source.

Owner 2026-11-21 (#2229), with #2226's no-silent-failure rule: when the
default elevation source has no data over an area and a better one
exists that needs a large download, ASK -- use the coarser data now, or
download (the size and the quality shown) -- and remember the answer
for that source.  KMSO is the case: USGS publishes 1 m tiles over the
field that hold no data, and the Montana State Library's 2019 QL1 lidar
needs a 207 MB download.

THE ONE QUESTION SITE.  A strategy about to download ``needs_bytes``
that are not on disk yet calls :func:`download_allowed`:

* below :data:`LARGE_DOWNLOAD_BYTES` it downloads without asking;
* a remembered answer for the source (``Elevation_data/``
  :data:`ANSWERS_FILE`, ``{CODE: {"answer", "at"}}``) answers at once;
* otherwise the question goes to the front end as the slow-step alert
  of the running step (:mod:`o4_engine.slow_step`: Mac and Qt show the
  ``SlowStep`` event verbatim), the fetch waiting up to
  :data:`ASK_WAIT_S` for the reply, which is remembered;
* with nobody to ask (the CLI, a harness build, the alert switched off)
  or no reply in time, the build takes the coarser data NOW, says so in
  one line naming the size and the file to answer in, and remembers
  nothing: the next build asks again.

"coarser" makes the strategy decline like a cap (``declined_by_cap``):
the ladder moves to its next rung and re-asks this one only when the
provider or its listing changes.
"""

from __future__ import annotations

import json
import os
import threading
import time

import O4_File_Names as FNAMES
import O4_UI_Utils as UI

from elevation_access.downloads import _write_refused_by_armed_guard

__all__ = [
    "ANSWERS_FILE",
    "ASK_WAIT_S",
    "LARGE_DOWNLOAD_BYTES",
    "ask_question",
    "download_allowed",
    "someone_listening",
]

#: A download at least this large is asked about first.
LARGE_DOWNLOAD_BYTES = 100 * 10**6
#: How long a fetch waits for the user's reply before taking the coarser
#: data for this build.
ASK_WAIT_S = 600.0
#: The remembered answers, under ``Elevation_data``.
ANSWERS_FILE = "large_download_answers.json"
#: The two answers.
DOWNLOAD, COARSER = "download", "coarser"

_LOCK = threading.Lock()
# Answers given in this process (also the record under an armed guard).
_MEMORY: dict = {}
_POLL_S = 0.5


def _answers_path():
    root = getattr(FNAMES, "Elevation_dir", "") or ""
    return os.path.join(root, ANSWERS_FILE) if root else None


def _remembered_answer(code):
    """The remembered answer for source ``code``: "download", "coarser"
    or ``None``."""
    with _LOCK:
        row = _MEMORY.get(str(code))
    if row is None:
        path = _answers_path()
        row = (FNAMES.read_json_dict(path).get(str(code))
               if path else None)
    answer = row.get("answer") if isinstance(row, dict) else None
    return answer if answer in (DOWNLOAD, COARSER) else None


def _remember(code, answer):
    row = {"answer": answer,
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with _LOCK:
        _MEMORY[str(code)] = row
        path = _answers_path()
        if path is None or _write_refused_by_armed_guard(path):
            return
        answers = FNAMES.read_json_dict(path)
        answers[str(code)] = row
        scratch = "%s.tmp-%d" % (path, os.getpid())
        try:
            with open(scratch, "w", encoding="utf-8",
                      newline="\n") as handle:
                json.dump(answers, handle, indent=1, sort_keys=True)
            os.replace(scratch, path)
        except OSError:
            pass


def _size_text(byte_count):
    return ("%.1f GB" % (byte_count / 1e9) if byte_count >= 1e9
            else "%d MB" % round(byte_count / 1e6))


def someone_listening():
    try:
        from o4_engine import task_meter
    except Exception:            # the frozen CLI carries no o4_engine
        return False
    return task_meter.questions_reach_someone()


def ask_question(key, words, reason, wait_s):
    """Show a titled question as the running step's slow-step alert and
    wait up to ``wait_s`` for the reply: ``"continue"``, ``"coarser"``
    or ``None`` (no reply, or the build stopped).  ``words``: ``title``,
    ``what``, ``why``, ``continue_label``, ``coarser_label`` -- every
    word the front ends show.  The one asking site of this family
    (#2229, #2426)."""
    from o4_engine import task_meter

    task_meter.begin(key, 1, what=words["what"], why=words["why"],
                     reason=reason, coarser=True,
                     coarser_label=words["coarser_label"],
                     continue_label=words["continue_label"])
    try:
        task_meter.flag_stuck(key, words["what"], words["why"],
                              title=words["title"])
        deadline = time.monotonic() + float(wait_s)
        while time.monotonic() < deadline and not UI.red_flag:
            reply = task_meter.answer(key)
            if reply is not None:
                return reply
            time.sleep(_POLL_S)
        return None
    finally:
        task_meter.end(key)


def _ask(code, words, wait_s):
    """Show the question; the reply, or ``None``."""
    reply = ask_question("large_download:%s:%s" % (code, words["subject"]),
                         words, "large_download", wait_s)
    if reply is None:
        return None
    return DOWNLOAD if reply == "continue" else COARSER


def download_allowed(code, needs_bytes, subject, better, coarser,
                     wait_s=ASK_WAIT_S):
    """May source ``code`` download ``needs_bytes`` for ``subject`` (an
    airport ident)?  ``better`` names what the download brings ("2019
    lidar, QL1, 1 m"), ``coarser`` what the build uses instead.  True:
    download; False: take the coarser data (the caller declines)."""
    if needs_bytes < LARGE_DOWNLOAD_BYTES:
        return True
    size = _size_text(needs_bytes)
    remembered = _remembered_answer(code)
    if remembered is not None:
        UI.vprint(1, "   [inset] %s: %s %s needs %s - remembered answer: %s."
                  % (subject, code, better, size, remembered))
        return remembered == DOWNLOAD
    words = {
        "subject": subject,
        "title": "%s: better elevation needs a %s download" % (subject,
                                                                size),
        "what": "%s has no usable data from the default elevation source. "
                "%s (%s) covers it; it needs a %s download, kept for later "
                "builds." % (subject, code, better, size),
        "why": "Without it %s uses %s. Your answer is remembered for %s."
               % (subject, coarser, code),
        "continue_label": "Download %s" % size,
        "coarser_label": "Use %s now" % coarser,
    }
    reply = (_ask(code, words, wait_s) if someone_listening() else None)
    if reply is None:
        UI.vprint(1, "   [inset] %s: %s %s needs a %s download; nobody "
                  "answered, so this build uses %s. To download it, answer "
                  "in the app, or set {\"%s\": {\"answer\": \"download\"}} "
                  "in %s." % (subject, code, better, size, coarser, code,
                              _answers_path() or ANSWERS_FILE))
        return False
    _remember(code, reply)
    UI.vprint(1, "   [inset] %s: %s %s (%s) - answered: %s (remembered)."
              % (subject, code, better, size, reply))
    return reply == DOWNLOAD


def _reset_for_tests():
    with _LOCK:
        _MEMORY.clear()

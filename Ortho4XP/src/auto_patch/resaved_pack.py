"""THE BUILD'S HALF OF ``derived_dsf`` (issue #2367): before anything reads
a pack's original, a DSF that names this app's split bodies — the user's
re-save of our output, or a backup adopted from one — is mapped back to
the objects the bodies were cut from (``derived_dsf.mend``).

Called where the build first reads the pack (``engine_v2.
fresh_pack_dump``), by the missing-art check that may offer to omit what
is missing (``object_stage._pack_art``) and by "restore originals"
(``object_rebake.restore_detail``); the writers mend on their own
(``dsf_write``, ``placement_write``).  Under the pack's write lock, and
never with a lane's pack copy armed: that run writes no installed pack.
Never raises — a pack that cannot be mended is left as it is and the
missing-art check names it.
"""
from __future__ import annotations

import traceback

__all__ = ["mend_before_read"]


def mend_before_read(pack_root: str, dsf_path: str) -> str:
    """Mend ``dsf_path`` (module doc); returns the build-log line said, or
    ``""`` when there was nothing to do."""
    import O4_UI_Utils as UI
    from auto_patch_v2.airport import backup_state as _bs
    from auto_patch_v2.airport import derived_dsf as _dd
    from auto_patch_v2.airport import pack_lock as _lock
    from auto_patch_v2.model.placement import BACKUP_SUFFIX

    from . import dsf_reader as _DSFR
    from . import pack_copy as _copy
    try:
        if _copy.copy_dir() is not None:
            return ""
        if _bs.classify_dsf(dsf_path).state is not _bs.State.DERIVED and \
                not _bs.names_body_files(dsf_path + BACKUP_SUFFIX):
            return ""                       # the fast path: two scans
        with _lock.hold(pack_root, allow_live_install=_copy.write_guard(pack_root)):
            mended = _dd.mend(pack_root, dsf_path, _DSFR._dsftool_path() or "")
    except Exception as exc:                # noqa: BLE001 — never fails a build
        UI.vprint(1, f"  [pack] {dsf_path}: names this app's split object "
                     f"files and could not be mapped back ({exc})")
        UI.vprint(2, traceback.format_exc())
        return ""
    if mended is None:
        return ""
    line = f"  [pack] {mended.line()}"
    UI.vprint(0, line)
    return line

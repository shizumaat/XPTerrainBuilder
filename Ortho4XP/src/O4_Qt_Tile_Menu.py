"""The map's tile right-click menu in the Qt app (#938).

Show the tile's folder in the platform's file manager (Finder, Explorer,
or the default file manager; ``O4_Reveal``), greyed out while the tile has
no folder yet.  The patch editor adds its own items for the selection
(``extra``: "Set elevation…" on selected shapes, #1357).  "Use
XPTerrainBuilder here" (#2100), checked while the tile is on, follows
for a tile the World pack holds (``use_here``).  "Export Package…" ends
it (#2014): File ▸ Export Package… for the clicked tile or the
selection.  (Mac: ``TileContextMenu``, the same items in this order.)
"""

from __future__ import annotations

import os
import typing as _t

import O4_File_Names as FNAMES
import O4_Reveal as REVEAL
from PySide6.QtWidgets import QMenu, QMessageBox

__all__ = ["tile_menu"]


def tile_menu(parent, lat: int, lon: int, build_dir: str,
              extra: _t.Sequence[tuple[str, _t.Callable[[], _t.Any]]] = (),
              export_package: _t.Callable[[], _t.Any] | None = None,
              use_here: tuple[bool, _t.Callable[[bool], _t.Any]] | None = None
              ) -> QMenu:
    """The menu for tile (lat, lon) whose folder (or World pack DSF,
    #2027) is ``build_dir``; each
    ``(title, run)`` of ``extra`` comes first, above a separator;
    ``use_here`` ``(on, set_use)`` adds the checkable "Use
    XPTerrainBuilder here" (#2100; ``set_use(checked)``);
    ``export_package`` adds File ▸ Export Package… last (#2014)."""
    menu = QMenu(parent)
    # Item tooltips show in every mode, as the Mac's menu items' do (the
    # parity census found them only in patch Edit mode).
    menu.setToolTipsVisible(True)
    for title, run in extra:
        menu.addAction(title).triggered.connect(lambda _c=False, run=run: run())
    if extra:
        menu.addSeparator()
    menu.setTitle(FNAMES.short_latlon(lat, lon))
    action = menu.addAction(REVEAL.menu_label())
    exists = bool(build_dir) and os.path.exists(build_dir)
    action.setEnabled(exists)
    action.setToolTip(build_dir if exists else
                      "Tile %s has no folder yet: build it first."
                      % FNAMES.short_latlon(lat, lon))

    def _reveal():
        try:
            REVEAL.reveal(build_dir)
        except OSError as exc:
            QMessageBox.warning(
                parent, REVEAL.menu_label(),
                "Could not show %s: %s" % (build_dir, exc))

    action.triggered.connect(_reveal)
    if use_here is not None:
        import O4_World_State_Text as WORLD_TEXT
        on, set_use = use_here
        use = menu.addAction(WORLD_TEXT.USE_HERE)
        use.setCheckable(True)
        use.setChecked(bool(on))
        use.triggered.connect(lambda checked, run=set_use: run(bool(checked)))
    if export_package is not None:
        import O4_Qt_Tile_Package as QTPKG
        menu.addAction(QTPKG.EXPORT_TITLE).triggered.connect(
            lambda _c=False: export_package())
    return menu

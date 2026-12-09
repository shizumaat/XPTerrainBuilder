"""A confirmation that names its action, as the Mac's alerts do (#1244;
the parity census of 2026-12-09 found seven Qt boxes asking Yes / No).

The action button carries the Mac's word ("Delete", "Convert…", "Update
Imagery"), Cancel is the other.  The platform's style orders them
(``QMessageBox`` button roles: the action left of Cancel on Windows and
KDE, right of it on GNOME and macOS) and Esc cancels.  A destructive
action leaves Cancel the default, so Enter never deletes.
"""

from PySide6.QtWidgets import QMessageBox

__all__ = ["confirm"]


def confirm(parent, title: str, text: str, action: str,
            destructive: bool = False) -> bool:
    """Ask ``title`` / ``text``; True when the user chose ``action``."""
    box, chosen = _box(parent, title, text, action, destructive)
    box.exec()
    return box.clickedButton() is chosen


def _box(parent, title, text, action, destructive):
    """``(box, action button)``, not yet shown (``tools/qt_screens.py``
    shows it)."""
    icon = QMessageBox.Warning if destructive else QMessageBox.Question
    box = QMessageBox(icon, title, text, QMessageBox.NoButton, parent)
    chosen = box.addButton(action, QMessageBox.AcceptRole)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel if destructive else chosen)
    box.setEscapeButton(cancel)
    return box, chosen

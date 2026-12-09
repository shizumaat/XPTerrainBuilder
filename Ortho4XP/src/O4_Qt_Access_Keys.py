"""Access keys for the menu bar (spec ``qt-native-platform-20261208``
4.1b; RULINGS 2026-12-08t): on Windows and Linux every menu and every
item has one underlined letter, unique within its menu, so Alt, a menu's
letter, then an item's letter reaches every command.  macOS shows none
(Qt drops the ampersands from its native menu bar).

The words stay the Mac's (#1244): a key is an ``&`` placed in front of a
letter the item already says, chosen each time the menu opens, so an
item whose words change (Undo <action>, Link / Unlink) keeps a key.
"""

from __future__ import annotations

__all__ = ["HEADER_PROPERTY", "follow", "assign", "access_key"]

#: An action carrying this dynamic property is a section title (the
#: Filter menu's Airports / Ortho Tiles / Patch): never a key.
HEADER_PROPERTY = "o4_menu_header"
#: Windows' standard keys that are not the item's first letter.
_STANDARD = {"exit": "x"}


def access_key(text: str) -> str:
    """The letter after the single ``&`` of ``text`` (lower case), or ""."""
    index = 0
    while True:
        index = text.find("&", index)
        if index < 0 or index + 1 >= len(text):
            return ""
        if text[index + 1] != "&":
            return text[index + 1].lower()
        index += 2                       # "&&" is a literal ampersand


def _plain(text: str) -> str:
    key = access_key(text)
    if not key:
        return text
    index = 0
    while True:
        index = text.find("&", index)
        if text[index + 1] != "&":
            return text[:index] + text[index + 1:]
        index += 2


def _candidates(text: str):
    """Letter positions, best first: the standard key, each word's first
    letter, then every other letter or digit."""
    standard = _STANDARD.get(text.lower().rstrip(".…"))
    if standard:
        yield text.lower().index(standard)
    starts = [i for i, ch in enumerate(text)
              if ch.isalnum() and (i == 0 or not text[i - 1].isalnum())]
    yield from starts
    yield from (i for i, ch in enumerate(text)
                if ch.isalnum() and ch.isascii() and i not in starts)


def _with_key(text: str, taken: set) -> str:
    for index in _candidates(text):
        letter = text[index].lower()
        if letter.isascii() and letter not in taken:
            taken.add(letter)
            return text[:index] + "&" + text[index:]
    return text                          # every letter taken: none


def assign(menu) -> None:
    """Give every item of ``menu`` (and its submenus' titles) a key of its
    own; a key already set stays when no earlier item has it."""
    taken: set = set()
    pending = []
    for action in menu.actions():
        if action.isSeparator() or not action.text() \
                or action.property(HEADER_PROPERTY):
            continue
        key = access_key(action.text())
        if key and key not in taken:
            taken.add(key)
        else:
            pending.append(action)
    for action in pending:
        action.setText(_with_key(_plain(action.text()), taken))


def follow(menu) -> None:
    """Assign ``menu``'s keys each time it opens (Alt and its letter open
    it first), and so for its submenus.  Until then the items read the
    plain words other code and the tests compare."""
    menu.aboutToShow.connect(lambda: assign(menu))
    for action in menu.actions():
        if action.menu() is not None:
            follow(action.menu())

"""One member of a remote zip, found and fetched by byte range (#2229).

The Montana State Library serves its lidar DEMs as 7.5-minute quad zips
of 1-2.5 GB, one folder per survey inside: KMSO's quad ``46114h1.zip``
(2.1 GB) holds the 2019 Missoula survey's DEM as ONE deflated member of
207 MB.  The server accepts ``Range``, so the engine reads the zip's
central directory (a few kilobytes at its end), then the member's local
header (its data starts after a name and an extra field of their own
length), and downloads only the member's compressed bytes, inflating
them on the way to disk (:func:`elevation_access.downloads.download_whole`
with ``byte_range`` and ``inflate``).

GDAL's ``/vsizip//vsicurl/`` lists such a zip as cheaply, but a deflated
member read through it re-reads the stream from its start for every
seek: a window of a 470 MB raster costs the whole member, every time.

:func:`member_entry` is the locator; :func:`member_validator` the check
the download runs on the inflated file (its size and CRC-32).
"""

from __future__ import annotations

import io
import struct
import threading
import zipfile
import zlib

from elevation_access.base import ProviderUnavailable, TransientFetchError
from elevation_access.discovery import discovery_status_is_transient

__all__ = [
    "member_entry",
    "member_validator",
]

#: The zip local file header: signature, version, flags, method, time,
#: date, CRC-32, sizes, then the name and extra-field LENGTHS.
_LOCAL_HEADER = struct.Struct("<4s5H3I2H")
_LOCAL_SIGNATURE = b"PK\x03\x04"

#: Seconds for one ranged request.
REQUEST_TIMEOUT_S = 60

# url -> {member name: (header_offset, compress_size, file_size, crc,
# method)} or None (no such zip); a quad zip is listed once per process.
_DIRECTORIES: dict = {}
_LOCK = threading.Lock()


class _RangedFile(io.RawIOBase):
    """A remote file read by ``Range`` requests: what :mod:`zipfile`
    needs to read a central directory without the archive."""

    def __init__(self, url, size, get):
        super().__init__()
        self.url, self.size, self._get = url, int(size), get
        self.position = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.position,
                io.SEEK_END: self.size}[whence]
        self.position = max(0, base + int(offset))
        return self.position

    def read(self, count=-1):
        if count is None or count < 0:
            count = self.size - self.position
        count = min(count, self.size - self.position)
        if count <= 0:
            return b""
        data = _ranged_get(self._get, self.url, self.position, count)
        self.position += len(data)
        return data

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def _http():
    import requests

    return requests.get


def _ranged_request(get, url, start, count, what):
    """The response to one ``Range`` request (status checked by the
    caller); a network failure or a 5xx / 429 is transient."""
    try:
        response = get(url, headers={"Range": "bytes=%d-%d"
                                     % (start, start + count - 1)},
                       timeout=REQUEST_TIMEOUT_S)
    except Exception as error:
        raise TransientFetchError("%s of %s failed: %s"
                                  % (what, url, error)) from error
    status = int(getattr(response, "status_code", 0) or 0)
    if discovery_status_is_transient(status):
        raise TransientFetchError("%s of %s answered HTTP %d"
                                  % (what, url, status))
    return response, status


def _ranged_get(get, url, start, count):
    """``count`` bytes of ``url`` from ``start``.  A server that ignores
    ``Range`` (a 200 with the whole file) is unavailable: the member
    fetch needs ranges."""
    (response, status) = _ranged_request(get, url, start, count,
                                         "ranged read")
    if status != 206:
        raise ProviderUnavailable(
            "%s answered HTTP %d to a byte-range read (206 needed)"
            % (url, status))
    return response.content


def _content_length(url, get):
    """The size of ``url``, or ``None`` for a 404 (no such zip)."""
    (response, status) = _ranged_request(get, url, 0, 1, "size probe")
    if status == 404:
        return None
    content_range = str((getattr(response, "headers", None) or {})
                        .get("Content-Range", ""))
    if status != 206 or "/" not in content_range:
        raise ProviderUnavailable(
            "%s answered HTTP %d with no Content-Range to a byte-range "
            "probe (206 needed)" % (url, status))
    return int(content_range.rsplit("/", 1)[1])


def _directory(url, get):
    """``{name: (header_offset, compress_size, file_size, crc, method)}``
    of the zip at ``url`` (``None`` when there is no such zip), read once
    per process."""
    with _LOCK:
        if url in _DIRECTORIES:
            return _DIRECTORIES[url]
    size = _content_length(url, get)
    listing = None
    if size is not None:
        try:
            with zipfile.ZipFile(_RangedFile(url, size, get)) as archive:
                listing = {
                    info.filename: (info.header_offset, info.compress_size,
                                    info.file_size, info.CRC,
                                    info.compress_type)
                    for info in archive.infolist()}
        except zipfile.BadZipFile as error:
            raise TransientFetchError("%s is not a readable zip: %s"
                                      % (url, error)) from error
    with _LOCK:
        _DIRECTORIES[url] = listing
    return listing


def member_entry(url, member, get=None):
    """Where ``member``'s bytes lie in the remote zip at ``url``:
    ``{"data_offset", "compressed_size", "size", "crc", "inflate"}``
    (``inflate`` "deflate", or ``None`` for a stored member), or ``None``
    when the zip or the member does not exist.  Raises
    :class:`TransientFetchError` for a network failure and
    :class:`ProviderUnavailable` for a server without byte ranges or a
    compression this reader does not inflate."""
    get = get or _http()
    listing = _directory(url, get)
    if listing is None or member not in listing:
        return None
    (offset, compressed, size, crc, method) = listing[member]
    if method not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ProviderUnavailable("%s: member %s uses compression %d"
                                  % (url, member, method))
    header = _ranged_get(get, url, offset, _LOCAL_HEADER.size)
    fields = _LOCAL_HEADER.unpack(header[:_LOCAL_HEADER.size])
    if fields[0] != _LOCAL_SIGNATURE:
        raise TransientFetchError("%s: no local header at %d for %s"
                                  % (url, offset, member))
    (name_length, extra_length) = fields[-2:]
    return {
        "data_offset": offset + _LOCAL_HEADER.size + name_length
        + extra_length,
        "compressed_size": compressed,
        "size": size,
        "crc": crc,
        "inflate": "deflate" if method == zipfile.ZIP_DEFLATED else None,
    }


def member_validator(entry):
    """The download's check of one inflated member: ``None`` when the
    file on disk has the member's size and CRC-32, else the problem."""

    def _validate(path):
        crc, size = 0, 0
        try:
            with open(path, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 22), b""):
                    crc = zlib.crc32(block, crc)
                    size += len(block)
        except OSError as error:
            return str(error)
        if size != entry["size"]:
            return "%d bytes, %d expected" % (size, entry["size"])
        if crc != entry["crc"]:
            return "CRC-32 %08x, %08x expected" % (crc, entry["crc"])
        return None

    return _validate


def _reset_for_tests():
    with _LOCK:
        _DIRECTORIES.clear()

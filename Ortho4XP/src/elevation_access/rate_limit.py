"""A provider's rate limit on ONE transfer: wait it out, fewer connections.

HTTP 429 (and a 503 carrying ``Retry-After``) is the server saying "too
many of you, come back later" -- never "this tile does not exist" and
never "give this rung up" (#2295: TIST's USGS lidar point-cloud rung
started 12 LAS tiles over 4 connections, one GET answered 429, and the
whole rung was dropped for 1/3 arc-second (10 m) fill).

:func:`rate_limit_wait` is the answer a transfer gives a 429: the
``Retry-After`` the server asked for (else the next wait of
:data:`RATE_LIMIT_WAITS_S`), the PROVIDER paused for every connection
meanwhile (``O4_Http_Pushback.pause_host``, keyed on the provider like
``fetch_retry``), a progress line at least every
:data:`RATE_LIMIT_PROGRESS_S` while it waits (the app's stuck detector
reads silence as a hang), and the provider THROTTLED: from then on
:func:`throttled_connection` lets one transfer at a time reach it.
``False`` when the waits are spent or Stop was pressed -- the caller then
raises its transient error, as before.

A QUOTA is not waited out (#2394): the Environment Agency answers a
client over its WCS quota with HTTP 429 and no ``Retry-After`` on every
request for hours, and each wait-and-ask-again kept the quota tripped.
A route that hears such an answer (:func:`rest_route`) RESTS for
:data:`ROUTE_REST_S` in this process -- one line says so -- and every
later asking raises :class:`ProviderRateLimited` without a request
(:func:`raise_if_resting`).  It is transient (never a coverage answer)
and never retried (``fetch_retry``): the provider's next route, else the
next provider, answers meanwhile.
"""

import contextlib
import threading
import time

import O4_Http_Pushback as PUSHBACK
import O4_UI_Utils as UI

from elevation_access.base import ProviderRateLimited, TransientFetchError
from elevation_access.fetch_retry import _provider_pause_key as _key

__all__ = [
    "RATE_LIMIT_PROGRESS_S",
    "RATE_LIMIT_WAITS_S",
    "ROUTE_REST_S",
    "is_rate_limited",
    "raise_if_resting",
    "rest_route",
    "rate_limit_wait",
    "rate_limited_get",
    "throttled_connection",
    "wait_for_provider",
]

#: Seconds to wait after each rate-limit answer without a ``Retry-After``;
#: then the transfer gives up (about 7.5 minutes in all).
RATE_LIMIT_WAITS_S = (30.0, 60.0, 120.0, 240.0)
#: The longest a ``Retry-After`` is obeyed for one wait.
RATE_LIMIT_MAX_WAIT_S = 300.0
#: At most this long between two "still waiting" lines.
RATE_LIMIT_PROGRESS_S = 10.0

#: How long a route that answered a quota 429 is not asked again in this
#: process: the rest of a tile build (a long-lived engine asks again after).
ROUTE_REST_S = 3600.0

_LOCK = threading.Lock()
_THROTTLED = {}
_RESTING = {}         # (code, route) -> (since epoch s, reason)


def rest_route(code, route, reason, now=None):
    """Rest ``route`` of ``code`` for :data:`ROUTE_REST_S` (one line, the
    first time) and return the :class:`ProviderRateLimited` to raise."""
    now = time.time() if now is None else now
    key = (str(code), str(route))
    with _LOCK:
        fresh = key not in _RESTING or (
            now - _RESTING[key][0] > ROUTE_REST_S)
        if fresh:
            _RESTING[key] = (now, str(reason)[:200])
    if fresh:
        UI.vprint(1, "    [insets] %s: the %s route answered HTTP 429 (too "
                  "many requests) - not asked again for %.0f min; the next "
                  "route, else the next provider, is used meanwhile."
                  % (code, route, ROUTE_REST_S / 60.0))
    return ProviderRateLimited(code, route, reason)


def raise_if_resting(code, route, now=None):
    """Raise :class:`ProviderRateLimited` while ``route`` of ``code``
    rests; nothing is asked."""
    now = time.time() if now is None else now
    with _LOCK:
        record = _RESTING.get((str(code), str(route)))
    if record is not None and now - record[0] <= ROUTE_REST_S:
        raise ProviderRateLimited(code, route, record[1])


def is_rate_limited(status, headers=None) -> bool:
    """A 429, or a 503 that names when to come back."""
    status = int(status)
    return status == 429 or (
        status == 503 and PUSHBACK.retry_after_seconds(headers) is not None)


def throttled_connection(code):
    """A context: one transfer at a time to ``code`` once it has rate
    limited us (a no-op before)."""
    with _LOCK:
        lock = _THROTTLED.get(str(code))
    return lock if lock is not None else contextlib.nullcontext()


def wait_for_provider(code, label) -> bool:
    """Wait out ``code``'s pause, a line at least every
    :data:`RATE_LIMIT_PROGRESS_S`; False on Stop."""
    remaining = PUSHBACK.host_pause_remaining(_key(code))
    while remaining > 0:
        UI.vprint(1, "    [inset] %s: waiting %.0f s more for %s's rate limit"
                  % (label, remaining, code))
        if not PUSHBACK.interruptible_sleep(
                min(remaining, RATE_LIMIT_PROGRESS_S)):
            return False
        remaining = PUSHBACK.host_pause_remaining(_key(code))
    return not UI.red_flag


def rate_limit_wait(code, headers, attempt, label) -> bool:
    """Wait after rate-limit answer number ``attempt`` (0-based); True to
    ask again, False when the waits are spent or on Stop."""
    if attempt >= len(RATE_LIMIT_WAITS_S):
        return False
    asked = PUSHBACK.retry_after_seconds(headers)
    wait = (RATE_LIMIT_WAITS_S[attempt] if asked is None
            else min(max(asked, 1.0), RATE_LIMIT_MAX_WAIT_S))
    with _LOCK:
        _THROTTLED.setdefault(str(code), threading.Lock())
    PUSHBACK.pause_host(_key(code), wait)
    UI.vprint(1, "    [inset] %s: %s is rate limiting us -- waiting %.0f s%s,"
              " then asking again over one connection (retry %d of %d)"
              % (label, code, wait, " as it asked" if asked is not None
                 else "", attempt + 1, len(RATE_LIMIT_WAITS_S)))
    return wait_for_provider(code, label)


def rate_limited_get(code, get, label):
    """``get`` (``requests.get``-like) wrapped for many small GETs to
    ``code`` (#2362): each waits out the provider's pause, goes over the
    throttled connection once ``code`` has limited us, and a 429 or 503
    is waited out by :func:`rate_limit_wait` (``Retry-After`` obeyed) and
    asked again.  When the waits are spent the last answer is returned
    for the caller to judge (a transient failure)."""
    def asked(url, **request):
        limited = 0
        while True:
            if not wait_for_provider(code, label):
                raise TransientFetchError(
                    "%s tile download stopped with the build" % code)
            with throttled_connection(code):
                response = get(url, **request)
            status = int(getattr(response, "status_code", 0) or 0)
            if status not in (429, 503) or not rate_limit_wait(
                    code, getattr(response, "headers", None) or {},
                    limited, label):
                return response
            limited += 1

    return asked

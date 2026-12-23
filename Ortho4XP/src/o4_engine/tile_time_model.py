"""Learned per-step wall-clock estimates for whole-tile builds.

The Qt progress display wants to answer "about how long will this tile
take, step by step?" BEFORE any elapsed-time extrapolation is
meaningful (the early steps finish fast and a naive extrapolation locks
in a wrong total, exactly the failure the auto-patch build-time model
was written to cure).  This module is the tile-level sibling of
``auto_patch.build_time_model`` and follows the same philosophy:

* every finished tile build records its features (zoom level, provider,
  texture counts, airport counts, and whatever the auto-patch model
  already predicted for its airports) plus the measured wall seconds of
  each executed step — one small JSON file per tile under
  ``~/.ortho4xp/tile_build_times/`` named by ``short_latlon``;
* a REBUILD of the same tile predicts from that tile's own recent
  history first, because a user who rebuilds a tile is the strongest
  possible signal for how long the next rebuild takes;
* a first-time tile predicts from cross-tile rates fit over every other
  recorded tile — for imagery this is a genuine linear model in the
  texture counts (fetch cost scales with textures still missing,
  convert cost with textures total), because a fully cached tile is
  dramatically cheaper than a cold one at the same size;
* the airport/vector step deliberately does NOT re-model airports.  The
  auto-patch model already predicts airport build time; this module
  only learns the residual OSM/vector overhead and adds the auto-patch
  prediction on top, so the two models compose instead of competing.

Everything here is advisory and cosmetic.  Every function swallows its
own errors: ``record_build`` silently no-ops and ``predict_step_seconds``
always returns a usable dict (falling back to fixed constants), so a
corrupt store or a missing home directory can never take down a build.
"""

import contextlib
import json
import math
import os
import statistics
import time

# One JSON file per tile lives here.  Kept module-level and mutable so
# the tests can monkeypatch it at a ``tmp_path`` without touching a real
# user's history.
STORE_DIRECTORY = os.path.join(
    os.path.expanduser("~"), ".ortho4xp", "tile_build_times")

# Per-tile history kept (newest last).  Old records age out so that a
# one-off slow build (a cold cache, a throttled provider) stops skewing
# the estimate after a handful of rebuilds.
RECORDS_KEPT_PER_TILE = 8

# The build steps this model knows about, in pipeline order.  A given
# build executes a subset of these (a mesh-only rebuild records only
# "mesh", for example), and prediction is asked for whatever subset the
# caller plans to run.
STEP_KEYS = ("vector", "mesh", "masks", "imagery", "overlays")

# Last-resort per-step seconds when there is no history and no
# cross-tile basis at all (an empty store on a fresh install).  These
# are deliberately coarse ballparks, not precise figures — as soon as a
# single build is recorded the learned values take over.
DEFAULT_STEP_SECONDS = {
    "vector": 30.0,
    "mesh": 60.0,
    "masks": 30.0,
    "imagery": 300.0,
    "overlays": 60.0,
}

# When a running step outlives its prediction, the prediction is
# known-broken — but remaining time must NOT pin at "almost done" (the
# old zero floor showed "less than a minute" for however long the
# overrun lasted).  Instead the underestimate is assumed proportional
# to the overrun: remaining grows at this fraction of the time run
# past the estimate.  Continuous at the boundary (both sides reach 0).
OVERRUN_REMAINING_FRACTION = 0.5


def remaining_step_seconds(estimate_seconds, elapsed_seconds):
    """Remaining seconds for a step given its prediction and elapsed run.

    Under the estimate: the plain difference.  Past it (or with no
    estimate at all — ``None`` prices as zero, i.e. pure elapsed
    extrapolation), remaining is ``OVERRUN_REMAINING_FRACTION`` of the
    overrun, so an underestimated step reads as steadily receding
    rather than perpetually finished.
    """
    estimate = float(estimate_seconds) if estimate_seconds else 0.0
    elapsed = max(float(elapsed_seconds), 0.0)
    if elapsed < estimate:
        return estimate - elapsed
    return OVERRUN_REMAINING_FRACTION * (elapsed - estimate)


# Learned OSM/vector overhead is floored here.  The vector step always
# does some fixed parsing/serialization work even when the tile has no
# airports, so a learned overhead below this is treated as noise.
MINIMUM_VECTOR_OVERHEAD_S = 5.0

# How many of a tile's most recent records feed the same-tile median.
# A short window keeps the estimate responsive to recent perf changes,
# matching the auto-patch model's own [-3:] window.
_SAME_TILE_WINDOW = 3


def features_for_record(*, zoomlevel: int, provider: str,
                        textures_total: int = 0, textures_missing: int = 0,
                        airports: int = 0, autopatch_prediction_s: float = 0.0,
                        autopatch_seconds: float = 0.0) -> dict:
    """Build the canonical feature dictionary for one tile build.

    Callers (the build driver) and the store must agree on exact key
    names, so this constructor is the single place those names are
    spelled.  The output is a plain ``dict`` and readers tolerate extra
    keys, which lets the record format grow new features without
    breaking older stored records or older readers.

    ``zoomlevel`` and ``provider`` identify the imagery bucket a record
    belongs to; ``textures_total`` / ``textures_missing`` drive the
    linear imagery model; ``airports`` is informational; and the two
    ``autopatch_*`` fields let the vector step lean on the auto-patch
    model instead of re-predicting airport time (``autopatch_prediction_s``
    is that model's estimate for a build about to run, ``autopatch_seconds``
    is the measured airport time of a build that already finished).
    """
    return {
        "zoomlevel": int(zoomlevel),
        "provider": str(provider),
        "textures_total": int(textures_total),
        "textures_missing": int(textures_missing),
        "airports": int(airports),
        "autopatch_prediction_s": float(autopatch_prediction_s),
        "autopatch_seconds": float(autopatch_seconds),
    }


def estimate_texture_features(lat: int, lon: int, zoomlevel: int,
                              provider: str,
                              textures_directory: str,
                              jpeg_directory=None) -> dict:
    """Pre-build ``textures_total`` / ``textures_missing`` estimate.

    The cold/warm cache signal BEFORE the build runs: ``textures_total``
    comes from this tile's newest record at the same provider and zoom
    level (the DSF references the same textures build after build), and
    ``textures_missing`` is that total minus the matching ``.dds`` files
    already present in the tile's textures directory — a fully warm
    rebuild estimates zero missing and collapses the imagery prediction
    to convert-only time.  Both fall back to zero when unknown (a tile
    never built at this provider/zoom), which the prediction model treats
    as "no texture basis".  Never raises.
    """
    total = 0
    try:
        total = _texture_total_estimate(lat, lon, int(zoomlevel), provider)
    except Exception:
        total = 0
    present = 0
    try:
        # Standard texture names end with "_<provider><zoomlevel>.dds"
        # (O4_File_Names.dds_file_name_from_attributes).
        suffix = "_%s%d.dds" % (provider, int(zoomlevel))
        present = sum(
            1 for file_name in os.listdir(textures_directory)
            if file_name.endswith(suffix)
        )
    except Exception:
        present = 0
    missing = max(total - present, 0) if total else 0
    estimate = {"textures_total": total, "textures_missing": missing}
    if jpeg_directory is not None and total:
        # A texture whose orthophoto is in the imagery cache is converted,
        # not downloaded (#622): the download share of the bar counts
        # only the textures neither on disk as DDS nor cached as JPEG.
        cached = 0
        try:
            jpeg_suffix = "_%s%d.jpg" % (provider, int(zoomlevel))
            cached = sum(1 for file_name in os.listdir(jpeg_directory)
                         if file_name.endswith(jpeg_suffix))
        except Exception:
            cached = 0
        estimate["textures_to_download"] = max(
            total - max(present, cached), 0)
    return estimate


def _texture_total_estimate(lat: int, lon: int, zoomlevel: int,
                            provider: str) -> int:
    """How many textures this tile's scenery file names at ``zoomlevel``.

    The texture grid is the zoom level's, the same for every imagery
    source: this tile's newest record at the same source and zoom, else
    at the same zoom from another source, else the median over every
    recorded tile at that zoom (a first build: without it the count was
    zero, the imagery step was priced as free and the bar read ~98 %
    when the downloads began, #622).  ``0`` when nothing is known.
    """
    same_zoom = []
    for record in reversed(_load_tile_records(lat, lon)):
        record_features = record.get("features") or {}
        candidate = record_features.get("textures_total")
        if (record_features.get("zoomlevel") != zoomlevel
                or not isinstance(candidate, (int, float)) or candidate <= 0):
            continue
        if record_features.get("provider") == provider:
            return int(candidate)
        same_zoom.append(int(candidate))
    if same_zoom:
        return same_zoom[0]
    totals = [
        (record.get("features") or {}).get("textures_total")
        for record in _load_all_records()
        if (record.get("features") or {}).get("zoomlevel") == zoomlevel
    ]
    median = _median([t for t in totals
                      if isinstance(t, (int, float)) and t > 0])
    return int(median) if median else 0


def _tile_record_path(lat: int, lon: int) -> str:
    """Absolute path of the JSON history file for one tile.

    The file name is ``short_latlon`` (``+XX+YYY``) so the store is
    human-browsable and lines up with the tile naming used everywhere
    else in Ortho4XP.  ``short_latlon`` is imported defensively: if the
    heavier ``O4_File_Names`` module (which pulls in UI helpers) cannot
    be imported in a bare environment, a local reimplementation of the
    identical format is used so this module never hard-depends on it.
    """
    try:
        from O4_File_Names import short_latlon
        name = short_latlon(lat, lon)
    except Exception:
        name = "{:+03.0f}{:+04.0f}".format(lat, lon)
    return os.path.join(STORE_DIRECTORY, name + ".json")


def _load_tile_records(lat: int, lon: int) -> list:
    """This tile's build records, oldest first; ``[]`` on any problem.

    A corrupt or unreadable file is treated as no history rather than an
    error, so a single damaged file never blocks a prediction — the
    prediction simply falls through to the cross-tile or constant basis.
    """
    try:
        with open(_tile_record_path(lat, lon)) as record_file:
            records = json.load(record_file)
        return records if isinstance(records, list) else []
    except Exception:
        return []


def _load_all_records() -> list:
    """Every record from every tile file in the store (flat list).

    Cross-tile rate fitting wants as many data points as it can get, so
    unlike the same-tile path this pools all records rather than only
    the newest per tile.  Each unreadable file is skipped individually,
    so one corrupt file cannot poison the whole cross-tile basis.

    Inside :func:`batch_reads` the store is read once for the whole batch
    (#1225: a queue of thousands of tiles re-read every file twice per
    tile).
    """
    if _BATCH_MEMO:
        if "records" not in _BATCH_MEMO:
            _BATCH_MEMO["records"] = _read_all_records()
        return list(_BATCH_MEMO["records"])
    return _read_all_records()


_BATCH_MEMO: dict = {}


@contextlib.contextmanager
def batch_reads():
    """Read the record store once for every prediction made inside."""
    if _BATCH_MEMO:
        yield
        return
    _BATCH_MEMO["open"] = True
    try:
        yield
    finally:
        _BATCH_MEMO.clear()


def _read_all_records() -> list:
    all_records: list = []
    try:
        file_names = os.listdir(STORE_DIRECTORY)
    except Exception:
        return all_records
    for file_name in file_names:
        if not file_name.endswith(".json"):
            continue
        try:
            with open(os.path.join(STORE_DIRECTORY, file_name)) as record_file:
                records = json.load(record_file)
        except Exception:
            continue
        if isinstance(records, list):
            for record in records:
                if isinstance(record, dict):
                    all_records.append(record)
    return all_records


def record_build(lat: int, lon: int, features: dict, step_seconds: dict) -> None:
    """Append one finished tile build to that tile's history file.

    ``step_seconds`` maps a subset of :data:`STEP_KEYS` to measured wall
    seconds; only finite, non-negative values are kept.  The write is
    atomic (temp file then :func:`os.replace`) so a crash mid-write can
    never leave a half-written, unparseable history behind.  Being purely
    advisory data, any failure is swallowed rather than raised.
    """
    try:
        clean_steps = {}
        for step_key, seconds in (step_seconds or {}).items():
            if step_key not in STEP_KEYS:
                continue
            if not isinstance(seconds, (int, float)):
                continue
            if seconds < 0 or not math.isfinite(seconds):
                continue
            clean_steps[step_key] = round(float(seconds), 2)
        if not clean_steps:
            return
        records = _load_tile_records(lat, lon)
        records.append({
            "finished_at": time.time(),
            "features": dict(features or {}),
            "step_seconds": clean_steps,
        })
        records = records[-RECORDS_KEPT_PER_TILE:]
        os.makedirs(STORE_DIRECTORY, exist_ok=True)
        path = _tile_record_path(lat, lon)
        temporary_path = path + ".tmp"
        with open(temporary_path, "w") as record_file:
            json.dump(records, record_file, indent=1)
        os.replace(temporary_path, path)
    except Exception:
        pass


def record_step_peak(lat: int, lon: int, step_key: str, gigabytes: float,
                     since: float, growth: "float | None" = None) -> None:
    """Add a step's measured peak resident memory (``gigabytes``, the step
    process and its workers, sampled by the parallel scheduler) to the
    record that step wrote — the newest record holding ``step_key`` that
    finished at or after ``since`` (the step's start).  A step that wrote
    no record (it failed, or ran outside the store) records nothing.  The
    scheduler projects the tile's next build of that step from it (#2083).
    ``growth`` (#2428): what the step itself grew the tree by — its peak
    over the lowest the tree stood before it, so memory earlier steps left
    in the worker is not counted — kept as ``step_growth_gb``.
    Advisory: failures are swallowed, like :func:`record_build`."""
    try:
        gigabytes = float(gigabytes)
        if step_key not in STEP_KEYS or not (gigabytes > 0.0) \
                or not math.isfinite(gigabytes):
            return
        records = _load_tile_records(lat, lon)
        for record in reversed(records):
            if not isinstance(record, dict) \
                    or step_key not in (record.get("step_seconds") or {}):
                continue
            if float(record.get("finished_at") or 0.0) < since:
                return
            _merge_step_value(record, "step_peak_gb", step_key, gigabytes)
            if growth is not None and math.isfinite(growth) and growth >= 0:
                _merge_step_value(record, "step_growth_gb", step_key,
                                  float(growth))
            path = _tile_record_path(lat, lon)
            temporary_path = path + ".tmp"
            with open(temporary_path, "w", encoding="utf-8",
                      newline="\n") as record_file:
                json.dump(records, record_file, indent=1)
            os.replace(temporary_path, path)
            return
    except Exception:
        pass


def _merge_step_value(record: dict, field: str, step_key: str,
                      gigabytes: float) -> None:
    values = dict(record.get(field) or {})
    values[step_key] = round(max(gigabytes,
                                 float(values.get(step_key) or 0.0)), 2)
    record[field] = values


def _largest_per_step(lat: int, lon: int, field: str) -> dict:
    out: dict = {}
    for record in _load_tile_records(lat, lon):
        if not isinstance(record, dict):
            continue
        for step_key, value in (record.get(field) or {}).items():
            if isinstance(value, (int, float)) and math.isfinite(value) \
                    and value > 0:
                out[step_key] = max(float(value), out.get(step_key, 0.0))
    return out


def step_peaks(lat: int, lon: int) -> dict:
    """``{step_key: gigabytes}``: the largest peak each step reached over
    this tile's kept records (``{}`` when none was measured) — the WHOLE
    worker tree, memory earlier steps left in it included."""
    return _largest_per_step(lat, lon, "step_peak_gb")


def step_growths(lat: int, lon: int) -> dict:
    """``{step_key: gigabytes}``: the largest GROWTH each step made over
    this tile's kept records (#2428, ``record_step_peak``'s ``growth``);
    records written before it carry none."""
    return _largest_per_step(lat, lon, "step_growth_gb")


def _median(values):
    """Median of a sequence, or ``None`` when it is empty."""
    numbers = [value for value in values
               if isinstance(value, (int, float)) and math.isfinite(value)]
    if not numbers:
        return None
    return statistics.median(numbers)


def _record_step_seconds(record: dict, step_key: str):
    """Measured seconds of one step in a record, or ``None`` if absent."""
    seconds = (record.get("step_seconds") or {}).get(step_key)
    if isinstance(seconds, (int, float)) and math.isfinite(seconds) \
            and seconds >= 0:
        return float(seconds)
    return None


def _same_tile_compatible(record: dict, features: dict, step_key: str) -> bool:
    """Whether a past record is comparable to the planned build for a step.

    A record of the retired ``light`` profile (World spec §17, RULINGS
    2026-11-11j; a record without a profile is a normal build) never is.  Only imagery is
    zoom-sensitive: a tile rebuilt at a different zoom
    level fetches and converts a completely different number of textures,
    so its imagery time is not a valid predictor.  Every other step is
    zoom-independent, so any record of the same tile is compatible.
    """
    if ((record.get("features") or {}).get("profile") or "full") != "full":
        return False
    if step_key != "imagery":
        return True
    record_zoom = (record.get("features") or {}).get("zoomlevel")
    planned_zoom = (features or {}).get("zoomlevel")
    return record_zoom == planned_zoom


def _fit_imagery_rates(records: list):
    """Least-squares (fetch_rate, convert_rate) for the imagery model.

    Fits ``seconds ≈ fetch_rate × textures_missing + convert_rate ×
    textures_total`` with no intercept (a zero-size tile costs nothing)
    via the 2×2 normal equations, then clamps both rates to be
    non-negative because negative fetch or convert costs are physically
    meaningless.  Returns ``None`` when the system is degenerate (too few
    points, or the two columns are collinear so the rates cannot be
    separated).
    """
    points = []
    for record in records:
        seconds = _record_step_seconds(record, "imagery")
        if seconds is None:
            continue
        record_features = record.get("features") or {}
        missing = record_features.get("textures_missing")
        total = record_features.get("textures_total")
        if not isinstance(missing, (int, float)) \
                or not isinstance(total, (int, float)):
            continue
        points.append((float(missing), float(total), seconds))
    if len(points) < 2:
        return None
    sum_mm = sum(m * m for m, _t, _s in points)
    sum_mt = sum(m * t for m, t, _s in points)
    sum_tt = sum(t * t for _m, t, _s in points)
    sum_ms = sum(m * s for m, _t, s in points)
    sum_ts = sum(t * s for _m, t, s in points)
    determinant = sum_mm * sum_tt - sum_mt * sum_mt
    if abs(determinant) < 1e-9:
        return None
    fetch_rate = (sum_ms * sum_tt - sum_ts * sum_mt) / determinant
    convert_rate = (sum_mm * sum_ts - sum_mt * sum_ms) / determinant
    return (max(0.0, fetch_rate), max(0.0, convert_rate))


def _global_median_imagery_rates(records: list):
    """Robust median (fetch_rate, convert_rate) across all imagery records.

    The fallback when no provider+zoom bucket is large enough to fit.  A
    fully cached record (``textures_missing == 0``) exposes the convert
    rate directly (``seconds / textures_total``); with the convert rate
    in hand, every other record's residual over its missing textures
    exposes the fetch rate.  Medians are used rather than a fit so a
    single outlier build cannot dominate this coarse global estimate.
    Returns ``None`` when there is not enough to learn either rate.
    """
    convert_samples = []
    fetch_candidates = []
    for record in records:
        seconds = _record_step_seconds(record, "imagery")
        if seconds is None:
            continue
        record_features = record.get("features") or {}
        missing = record_features.get("textures_missing")
        total = record_features.get("textures_total")
        if not isinstance(missing, (int, float)) \
                or not isinstance(total, (int, float)):
            continue
        missing = float(missing)
        total = float(total)
        if missing <= 0 and total > 0:
            convert_samples.append(seconds / total)
        elif missing > 0:
            fetch_candidates.append((missing, total, seconds))
    convert_rate = _median(convert_samples)
    if convert_rate is None:
        # No cached record to isolate the convert rate; fall back to a
        # single-variable fit that lumps all cost onto fetched textures.
        rates = _fit_imagery_rates(records)
        return rates
    fetch_samples = []
    for missing, total, seconds in fetch_candidates:
        residual = seconds - convert_rate * total
        fetch_samples.append(max(0.0, residual / missing))
    fetch_rate = _median(fetch_samples)
    if fetch_rate is None:
        fetch_rate = 0.0
    return (fetch_rate, convert_rate)


def _predict_imagery_cross_tile(features: dict, all_records: list):
    """Cross-tile imagery seconds from the linear texture-count model.

    Prefers rates fit within this build's own provider+zoom bucket once
    at least three records exist there (the tightest, most relevant
    sample), then global median rates, then ``None`` so the caller can
    apply the constant fallback.  Because the prediction is
    ``fetch_rate × missing + convert_rate × total``, a fully cached tile
    (missing zero) collapses to convert-only time — materially cheaper
    than a cold tile of the same size.
    """
    imagery_records = [r for r in all_records
                       if _record_step_seconds(r, "imagery") is not None]
    if not imagery_records:
        return None
    provider = (features or {}).get("provider")
    zoomlevel = (features or {}).get("zoomlevel")
    bucket = [r for r in imagery_records
              if (r.get("features") or {}).get("provider") == provider
              and (r.get("features") or {}).get("zoomlevel") == zoomlevel]
    rates = None
    if len(bucket) >= 3:
        rates = _fit_imagery_rates(bucket)
    if rates is None:
        rates = _global_median_imagery_rates(imagery_records)
    if rates is None:
        return None
    fetch_rate, convert_rate = rates
    missing = float((features or {}).get("textures_missing", 0) or 0)
    total = float((features or {}).get("textures_total", 0) or 0)
    if total <= 0:
        # No texture count known: "free" would price the step at zero and
        # the bar would read done when the downloads begin (#622).
        return None
    seconds = fetch_rate * missing + convert_rate * total
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


# Seconds per DOWNLOADED texture when no build has measured one yet: the
# median of the owner's 22 cold ZL16 imagery steps on record 2026-10-13
# (whole-step seconds / textures queued, 2.4–6.7, median ~3.5).  A
# texture is 4096 px square at every zoom, so the figure is zoom-free.
DEFAULT_SECONDS_PER_DOWNLOADED_TEXTURE = 3.5

# The imagery step's LOCAL work (scenery-file render) when no record of
# the tile isolates it.
DEFAULT_IMAGERY_LOCAL_SECONDS = 60.0

# Seconds per texture CONVERTED from a cached orthophoto (no download).
# No build on record isolates it (2026-10-13: none of the owner's 122
# imagery records converted from a warm JPEG cache), so this is a
# ballpark: DDS conversion runs on every core at once.
DEFAULT_SECONDS_PER_CONVERTED_TEXTURE = 0.5


def _predict_imagery(features: dict, same_tile_records: list,
                     all_records: list) -> float:
    """Imagery seconds: the sum of :func:`_imagery_components`."""
    return sum(_imagery_components(features, same_tile_records,
                                   all_records).values())


def _imagery_components(features: dict, same_tile_records: list,
                        all_records: list) -> dict:
    """``{"render", "convert", "download"}`` seconds of the imagery step:
    the scenery-file render, the textures converted from cached
    orthophotos, and the downloads at the measured seconds per downloaded
    texture (#622).

    ``features["textures_to_download"]`` is the planned download count
    (0 when every texture is on disk or cached, or the scenery uses
    X-Plane's default textures).  The render is this tile's own records
    that built no texture (same zoom), else the cross-tile convert rate
    times the texture count, else a constant.  The per-texture download
    time is measured by every build that downloaded (same source first),
    then the fitted fetch rate, then a constant.
    """
    downloads = float(features.get("textures_to_download") or 0)
    converts = max(0.0, float(features.get("textures_missing") or 0)
                   - downloads)
    render = _median([
        seconds for seconds in (
            _record_step_seconds(r, "imagery") for r in same_tile_records
            if not (r.get("features") or {}).get("textures_missing"))
        if seconds is not None][-_SAME_TILE_WINDOW:])
    rates = None
    if render is None or downloads:
        rates = _global_median_imagery_rates(
            [r for r in all_records
             if _record_step_seconds(r, "imagery") is not None])
    if render is None:
        total = float(features.get("textures_total") or 0)
        render = (rates[1] * total if rates and total
                  else DEFAULT_IMAGERY_LOCAL_SECONDS)
    components = {"render": render,
                  "convert": converts * DEFAULT_SECONDS_PER_CONVERTED_TEXTURE,
                  "download": 0.0}
    if downloads:
        seconds = _download_seconds(features.get("provider"), downloads,
                                    all_records)
        if seconds is None:
            per_texture = (rates[0] if rates and rates[0] > 0
                           else DEFAULT_SECONDS_PER_DOWNLOADED_TEXTURE)
            seconds = downloads * per_texture
        components["download"] = seconds
    return components


def imagery_components(lat: int, lon: int, features: dict):
    """The planned imagery step's ``{"render", "convert", "download"}``
    seconds, or None without a download plan (``textures_to_download``).
    The session weights the step's three progress bars by them, so a
    cached tile's bar does not leap when its empty download queue
    reports done.  Never raises."""
    if "textures_to_download" not in (features or {}):
        return None
    try:
        same_tile = [r for r in _load_tile_records(lat, lon)
                     if _same_tile_compatible(r, features, "imagery")]
        return _imagery_components(features, same_tile, _load_all_records())
    except Exception:
        return None


#: Download records the fit reads: the newest of this source, so a
#: faster network or a changed provider is learned within a few builds.
DOWNLOAD_FIT_WINDOW = 30


def _download_samples(provider, all_records: list) -> list:
    """``[(textures_downloaded, download_seconds)]`` of the newest builds
    that downloaded — this imagery source's when two or more exist."""
    by_source, every = [], []
    for record in sorted(all_records,
                         key=lambda r: float(r.get("finished_at") or 0)):
        record_features = record.get("features") or {}
        count = record_features.get("textures_downloaded")
        seconds = record_features.get("download_seconds")
        if not (isinstance(count, (int, float)) and count > 0
                and isinstance(seconds, (int, float)) and seconds > 0
                and math.isfinite(seconds)):
            continue
        every.append((float(count), float(seconds)))
        if record_features.get("provider") == provider:
            by_source.append((float(count), float(seconds)))
    chosen = by_source if len(by_source) >= 2 else every
    return chosen[-DOWNLOAD_FIT_WINDOW:]


def _download_seconds(provider, downloads: float, all_records: list):
    """Wall seconds to download ``downloads`` textures, or ``None`` before
    any build measured a download (#2045).

    Downloads run CONCURRENTLY, so a build's download time is a latency
    plus a per-texture share, not a per-texture rate: the owner's 307
    textures took 58.6 s (0.19 s each) where single-texture builds took
    35-100 s.  The fit is Theil-Sen (the median pairwise slope, then the
    median intercept, both floored at zero) over the newest
    :data:`DOWNLOAD_FIT_WINDOW` downloads — robust to one throttled
    build.  Replayed over the owner's 225 recorded downloads it cut the
    p90 error from 8.5x (median seconds per texture) to 3.8x.  One
    sample, or samples of one size, price at their seconds per texture.
    """
    samples = _download_samples(provider, all_records)
    if not samples:
        return None
    slopes = [(b[1] - a[1]) / (b[0] - a[0])
              for i, a in enumerate(samples) for b in samples[i + 1:]
              if b[0] != a[0]]
    if not slopes:
        return downloads * _median([s / c for c, s in samples])
    slope = max(0.0, _median(slopes))
    intercept = max(0.0, _median([s - slope * c for c, s in samples]))
    return intercept + slope * downloads


def _learned_vector_overhead(same_tile_records: list, all_records: list):
    """Median residual vector seconds after removing airport build time.

    The vector step's time is airport build time (already predicted by
    the auto-patch model) plus a residual OSM/vector overhead.  Each
    past record exposes that residual as its recorded vector seconds
    minus its recorded ``autopatch_seconds`` (when that feature is
    present; otherwise the whole vector time is treated as overhead).
    Same-tile records are preferred; the cross-tile pool is the
    fallback.  The result is floored at :data:`MINIMUM_VECTOR_OVERHEAD_S`
    because the step never truly costs nothing.
    """
    for source_records in (same_tile_records, all_records):
        overhead_samples = []
        for record in source_records:
            vector_seconds = _record_step_seconds(record, "vector")
            if vector_seconds is None:
                continue
            autopatch_seconds = (record.get("features") or {}).get(
                "autopatch_seconds")
            if isinstance(autopatch_seconds, (int, float)) \
                    and math.isfinite(autopatch_seconds):
                overhead_samples.append(vector_seconds - float(autopatch_seconds))
            else:
                overhead_samples.append(vector_seconds)
        overhead = _median(overhead_samples)
        if overhead is not None:
            return max(MINIMUM_VECTOR_OVERHEAD_S, overhead)
    return None


def _planned_autopatch_seconds(features: dict, all_records: list,
                               before=None):
    """The airport solves' wall seconds this build will spend, or None
    without a basis: the caller's own prediction
    (``autopatch_prediction_s``), else the planned airports
    (``airports_planned``: ICAO -> runway count or None, ``{}`` = none)
    priced by :mod:`o4_engine.airport_time_model` (#2045)."""
    given = (features or {}).get("autopatch_prediction_s")
    if isinstance(given, (int, float)) and math.isfinite(given) \
            and given > 0:
        return float(given)
    planned = (features or {}).get("airports_planned")
    if not isinstance(planned, dict):
        return None
    from . import airport_time_model
    return airport_time_model.wall_seconds(planned, all_records,
                                           before=before)


def _predict_one_step(step_key: str, features: dict,
                      same_tile_records: list, all_records: list,
                      before=None):
    """Predicted seconds for a single step, or ``None`` for no basis.

    Applies the shared prediction order — same-tile history, then a
    cross-tile model — leaving the constant fallback to the caller.  The
    two special-cased steps (vector leaning on the auto-patch model,
    imagery using the linear texture model) are handled here so
    :func:`predict_step_seconds` stays a thin loop.
    """
    compatible = [r for r in same_tile_records
                  if _same_tile_compatible(r, features, step_key)]

    if step_key == "vector":
        autopatch = _planned_autopatch_seconds(features, all_records, before)
        if autopatch is not None:
            overhead = _learned_vector_overhead(compatible, all_records)
            if overhead is None:
                overhead = MINIMUM_VECTOR_OVERHEAD_S
            return overhead + autopatch

    if step_key == "imagery" and "textures_to_download" in (features or {}):
        return _predict_imagery(features, compatible, all_records)

    # Source 1: this tile's own recent, compatible history for the step
    # — its newest records OF THIS STEP: a phase-aware run records each
    # step on its own, and windowing every record first left a mesh
    # estimate with no mesh record in its window (#2045).
    same_tile_samples = [value for value in (
        _record_step_seconds(r, step_key) for r in compatible)
        if value is not None][-_SAME_TILE_WINDOW:]
    same_tile_median = _median(same_tile_samples)
    if same_tile_median is not None:
        return same_tile_median

    # Source 2: cross-tile model.
    if step_key == "imagery":
        imagery_seconds = _predict_imagery_cross_tile(features, all_records)
        if imagery_seconds is not None:
            return imagery_seconds
    else:
        cross_tile_samples = [_record_step_seconds(r, step_key)
                              for r in all_records]
        cross_tile_median = _median(
            [value for value in cross_tile_samples if value is not None])
        if cross_tile_median is not None:
            return cross_tile_median

    return None


def predict_step_seconds(lat: int, lon: int, features: dict,
                         steps: list) -> dict:
    """Best-effort ``{step_key: seconds}`` for the planned steps.

    Never returns ``None`` and never raises: every requested step gets a
    value, falling back to :data:`DEFAULT_STEP_SECONDS` when neither the
    tile's own history nor any cross-tile model can supply one.  See the
    module docstring for the per-step prediction sources and the two
    special cases (vector composing with the auto-patch model, imagery
    fit linearly in the texture counts).
    """
    predictions = {}
    try:
        same_tile_records = _load_tile_records(lat, lon)
        all_records = _load_all_records()
    except Exception:
        same_tile_records = []
        all_records = []
    for step_key in (steps or ()):
        predictions[step_key] = predict_for_replay(
            step_key, features or {}, same_tile_records, all_records)
    return predictions


def predict_for_replay(step_key: str, features: dict,
                       same_tile_records: list, all_records: list,
                       before=None) -> float:
    """One step's seconds from the history GIVEN — the prediction
    :func:`predict_step_seconds` makes, constant fallback included, with
    the records injected (``o4_engine.estimate_error`` replays every
    recorded build from the records that existed before it; ``before``
    limits the per-airport store the same way).  Never raises."""
    try:
        estimate = _predict_one_step(
            step_key, features or {}, same_tile_records, all_records,
            before)
    except Exception:
        estimate = None
    if estimate is None or not math.isfinite(estimate) or estimate < 0:
        estimate = DEFAULT_STEP_SECONDS.get(step_key, 60.0)
    return float(estimate)


# What grading one airport costs when no build has been recorded yet: a
# deliberately wide ballpark (a small field solves in about a minute, a
# large hub in several), replaced by the learned range after one build.
DEFAULT_AIRPORT_SECONDS_RANGE = (60.0, 600.0)

# A range learned from ONE sample is widened around it by these factors:
# a single build says roughly how long, never how precisely.
SINGLE_SAMPLE_SPREAD = (0.6, 1.6)


def _airport_seconds_samples(records: list) -> list:
    """Seconds per airport of each record that graded airports."""
    samples = []
    for record in records:
        features = record.get("features") or {}
        airports = features.get("airports")
        seconds = features.get("autopatch_seconds")
        if (isinstance(airports, (int, float)) and airports > 0
                and isinstance(seconds, (int, float))
                and math.isfinite(seconds) and seconds > 0):
            samples.append(float(seconds) / float(airports))
    return samples


def airport_seconds_range(lat: int, lon: int) -> tuple:
    """``(low, high)`` seconds to grade ONE airport of this tile (#818).

    The Build pane says "about N–M min" from this, never a single number:
    the auto-patch time each build records (``autopatch_seconds`` over its
    ``airports``) of this tile's recent builds first, else of every
    recorded tile, else :data:`DEFAULT_AIRPORT_SECONDS_RANGE`.  Four or
    more samples give their middle half (a hub elsewhere must not stretch
    a small field's range); one sample is widened by
    :data:`SINGLE_SAMPLE_SPREAD`.  Never raises.
    """
    try:
        same_tile = _airport_seconds_samples(
            _load_tile_records(lat, lon)[-_SAME_TILE_WINDOW:])
        samples = same_tile or _airport_seconds_samples(_load_all_records())
    except Exception:
        samples = []
    if not samples:
        return DEFAULT_AIRPORT_SECONDS_RANGE
    if len(samples) >= 4:
        quartiles = statistics.quantiles(samples, n=4)
        (low, high) = (quartiles[0], quartiles[2])
    else:
        (low, high) = (min(samples), max(samples))
    if len(samples) == 1 or high <= low:
        middle = statistics.median(samples)
        (low, high) = (middle * SINGLE_SAMPLE_SPREAD[0],
                       middle * SINGLE_SAMPLE_SPREAD[1])
    return (float(low), float(high))


#: A tile's newest vector-step records whose solved airports form its
#: planned list.
PLANNED_AIRPORT_WINDOW = 3


def planned_airports(lat: int, lon: int, only=None):
    """The airports a build of this tile is planned to solve
    (``{icao: None}``), or None with no record of its airports (#2045):
    every airport its newest :data:`PLANNED_AIRPORT_WINDOW` vector-step
    records solved (a phase-aware run records each step on its own, so
    the window counts vector records, never the mesh or imagery ones).
    A union, not the last build's list — a rebuild that reused
    every patch solves none, and the next code change solves them all
    again; pricing those as free kept the bar still for KDEN's 22 min.
    An airport that turns out current only makes the bar move faster.
    ``only``: the airports the user chose for the tile
    (``O4_Airport_Modes.detail_airports``) — exactly those that lie on it,
    whatever earlier builds solved."""
    if only is not None:
        return dict.fromkeys(sorted(_on_tile(only, (lat, lon))))
    try:
        seen, known = {}, False
        vector = [r for r in _load_tile_records(lat, lon)
                  if "vector" in (r.get("step_seconds") or {})]
        for record in vector[-PLANNED_AIRPORT_WINDOW:]:
            solved = (record.get("features") or {}).get("airport_seconds")
            if isinstance(solved, dict):
                known = True
                seen.update({str(icao): None for icao in solved})
        return seen if known else None
    except Exception:
        return None


def _on_tile(codes, tile):
    """``codes`` without those the airport index places on other tiles only:
    a tile with none of its own airports checked names another tile's
    (``detail_airports.tile_choice``), and that one is priced there."""
    try:
        import O4_Airport_Batch as APTBATCH
        import O4_Airport_Index as AIRPORT_INDEX
        import O4_File_Names as FNAMES

        elsewhere = {
            str(e.code).upper() for e in AIRPORT_INDEX.load_index_cached(
                FNAMES.airport_index_cache())
            if str(e.code).upper() in codes and tuple(tile) not in
            APTBATCH.airport_tiles(e.lat, e.lon, e.extent)}
    except Exception:
        return codes
    return set(codes) - elsewhere


def tile_records(lat: int, lon: int) -> list:
    """This tile's recorded builds, oldest first (``[]`` on any problem):
    what a package estimate prices the recipient's steps from
    (``tile_bundle.recipient_time``)."""
    return _load_tile_records(lat, lon)


def every_record() -> list:
    """Every recorded build of every tile (``[]`` on any problem)."""
    return _load_all_records()

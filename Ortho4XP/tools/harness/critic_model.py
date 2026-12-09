"""LIBRARY of ``tools/harness/critic.py``: the vision model's rubric and call.

One request per site: every view of the site in one user turn, a fixed
rubric as the (cached) system prompt, and a strict JSON schema
(structured outputs), so the answer is data the tool maps back to lat/lon.
The goal is a PLAUSIBLE, NAVIGABLE airport (owner 2026-12-09), never a
centimetre replica: the rubric asks only for what a pilot or driver would
notice.

The key is read by the SDK from ``ANTHROPIC_API_KEY``; without it (or
without the ``anthropic`` package) the tool renders and writes the
requests but sends nothing.
"""
from __future__ import annotations

import base64
import json
import os

MODEL = "claude-opus-5-5"
#: USD per million tokens (input, output), for the cost line
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0),
          "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0)}
#: image tokens ~ width x height / 750 (the API's sizing rule)
PIXELS_PER_TOKEN = 750
MAX_TOKENS = 16000
CATEGORIES = ["floating_object", "buried_object", "terrain_step_across_road_or_path",
              "road_into_wall", "blocked_tunnel_or_portal", "unsupported_vehicle_or_person",
              "implausible_apron_slope", "other"]
SEVERITIES = ["minor", "major", "critical"]

RUBRIC = """You review renders of an X-Plane airport scenery build for PLAUSIBILITY.
The goal is a plausible, navigable airport -- not a centimetre-exact replica.
Report only what a pilot taxiing, or a driver on a service road, would notice.

How the images are drawn (all views of one site come together):
- Ground: the terrain mesh X-Plane draws, textured with the aerial orthophoto.
  The photo has its own baked-in shadows, painted markings and photographed
  buildings; a building seen only in the photo is NOT a defect.
- Objects: untextured. Light grey = structures (buildings, bridges, walls,
  tunnels). Orange = small objects under 4 m (people, vehicles, equipment).
- Lighting: sun from the south-east, 45 degrees up, with cast shadows. A
  shadow separated from its object means the object is off the ground.
- The scene is clipped: terrain ends at a ragged edge far from the site and
  sky shows through past it; objects are drawn only near the site. Neither
  is a defect.
- View "top": straight down, north up; the image spans the site's square.
  Oblique views: the camera stands at the named compass point looking at the
  site centre; "lo_" views are low (12 degrees), the others 35 degrees.
  "bare_" views show the ground ALONE, every object hidden: judge there the
  terrain under roofs, decks and portals (steps, cliffs, pits across a road);
  a flat cut-out where a building stood is not a defect.

Defect classes (use exactly these category names):
- floating_object: a structure whose base hangs visibly above the ground.
- buried_object: a structure sunk into the ground (doors, lower floors or
  wheels under the terrain; terrain poking through a floor).
- terrain_step_across_road_or_path: a cliff, wall or sudden step in the
  terrain across a road, taxiway, apron or footpath.
- road_into_wall: a road or taxiway that runs into a wall, embankment or
  building face with no way through.
- blocked_tunnel_or_portal: a tunnel or underpass mouth that is closed,
  filled with terrain, or has no road reaching it.
- unsupported_vehicle_or_person: an orange object in mid-air, on a roof
  it cannot have reached, or sunk into the ground.
- implausible_apron_slope: an apron, taxiway or runway that visibly tilts,
  ramps or bends where it should be near-flat.
- other: anything else clearly implausible.

For each defect give the view it is clearest in, a box around it in that
image as [x0, y0, x1, y1] in 0..1000 of the image width and height (top-left
origin), severity (minor: visible on close look; major: obvious to a pilot or
driver; critical: blocks a route or breaks the scene), confidence 0..1, and
one sentence. Report each defect once. If the site looks plausible, return an
empty list. Do not report rendering limits (no textures on objects, no
vegetation, photo shadows, the clip edge)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "plausible": {"type": "boolean"},
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": CATEGORIES},
                "view": {"type": "string"},
                "box": {"type": "array", "items": {"type": "integer"}},
                "severity": {"type": "string", "enum": SEVERITIES},
                "confidence": {"type": "number"},
                "description": {"type": "string"},
            },
            "required": ["category", "view", "box", "severity", "confidence", "description"],
            "additionalProperties": False,
        }},
    },
    "required": ["plausible", "summary", "findings"],
    "additionalProperties": False,
}


def image_tokens(width: int, height: int) -> int:
    return int(round(width * height / PIXELS_PER_TOKEN))


def content(site_line: str, views: list[tuple[str, bytes]]) -> list[dict]:
    """The user turn: each view's label and PNG, then the site line."""
    out: list[dict] = []
    for name, png in views:
        out.append({"type": "text", "text": f"view {name}:"})
        out.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.standard_b64encode(png).decode()}})
    out.append({"type": "text", "text": site_line})
    return out


def request(model: str, effort: str, site_line: str, views) -> dict:
    """The ``beta.messages.create`` keyword arguments for one site."""
    return {
        "model": model, "max_tokens": MAX_TOKENS,
        "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default",
        "system": [{"type": "text", "text": RUBRIC, "cache_control": {"type": "ephemeral"}}],
        "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": content(site_line, views)}],
    }


def client_or_reason():
    """``(client, None)`` or ``(None, why no call is made)``.  The key is
    never read here beyond its presence; the SDK reads it."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, "ANTHROPIC_API_KEY absent: rendered only, no model call"
    try:
        import anthropic
    except ImportError:
        return None, ("the anthropic SDK is not in the venv "
                      "(venv/bin/python -m pip install anthropic)")
    return anthropic.Anthropic(), None


def ask(client, kwargs: dict) -> tuple[dict, dict]:
    """``(answer, usage)`` for one site's request; a refusal, a truncated
    answer or an API error is an answer with ``error`` set."""
    import anthropic
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.APIError as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}, {}
    u = resp.usage
    usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
             "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
             "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
             "model": resp.model}
    if resp.stop_reason in ("refusal", "max_tokens"):
        return {"error": f"stop_reason {resp.stop_reason}"}, usage
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        return json.loads(text), usage
    except json.JSONDecodeError as exc:
        return {"error": f"unparsable answer: {exc}"}, usage


def cost_usd(model: str, usage: dict) -> float | None:
    """Spend of ``usage`` at list prices (cache reads at a tenth, writes at
    1.25x); ``None`` for a model without a price row."""
    if model not in PRICES:
        return None
    pin, pout = PRICES[model]
    tin = (usage.get("input_tokens", 0) + 0.1 * usage.get("cache_read_input_tokens", 0)
           + 1.25 * usage.get("cache_creation_input_tokens", 0))
    return (tin * pin + usage.get("output_tokens", 0) * pout) / 1e6

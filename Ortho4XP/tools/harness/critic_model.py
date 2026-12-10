"""LIBRARY of ``tools/harness/critic.py``: the reviewer's rubric, the
answer shape and its check.

The reviewer is a Claude Code session that VIEWS the rendered PNGs itself
(the Read tool, under the subscription) -- never an API call from this
tool or from the app (owner RULINGS 2026-12-10a: the critic is a local dev
tool to refine our models, never shipped).  ``review_md`` writes what that
session reads: the rubric, then per site its images in order and the exact
answer to write; ``check`` validates the answer it wrote before
``critic.py --answers`` maps the findings to lat/lon.  The goal is a
PLAUSIBLE, NAVIGABLE airport (owner 2026-12-09), never a centimetre
replica: the rubric asks only for what a pilot or driver would notice.
"""
from __future__ import annotations

import json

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


def empty_answer() -> dict:
    """The answer of a site that looks plausible (the template's value)."""
    return {"plausible": True, "summary": "", "findings": []}


def _type_ok(value, spec: dict) -> bool:
    t = spec["type"]
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, {"object": dict, "array": list, "string": str,
                              "boolean": bool}[t])


def _check(value, spec: dict, where: str) -> list[str]:
    """``SCHEMA``'s own subset (type, enum, required, additionalProperties,
    items) -- the venv has no jsonschema."""
    if not _type_ok(value, spec):
        return [f"{where}: expected {spec['type']}"]
    if "enum" in spec and value not in spec["enum"]:
        return [f"{where}: {value!r} not in {spec['enum']}"]
    errs: list[str] = []
    if spec["type"] == "object":
        props = spec["properties"]
        errs += [f"{where}: missing {k}" for k in spec["required"] if k not in value]
        errs += [f"{where}: unknown key {k}" for k in value if k not in props]
        for k, v in value.items():
            if k in props:
                errs += _check(v, props[k], f"{where}.{k}")
    elif spec["type"] == "array":
        for i, v in enumerate(value):
            errs += _check(v, spec["items"], f"{where}[{i}]")
    return errs


def check(answer, views: list[str], where: str = "answer") -> list[str]:
    """Why ``answer`` is not a valid site answer (empty when it is): the
    schema, a box of four values in 0..1000, a view the site rendered, a
    confidence in 0..1."""
    errs = _check(answer, SCHEMA, where)
    if errs:
        return errs
    for i, f in enumerate(answer["findings"]):
        at = f"{where}.findings[{i}]"
        b = f["box"]
        if len(b) != 4 or not all(0 <= v <= 1000 for v in b):
            errs.append(f"{at}.box: four values in 0..1000, got {b}")
        if f["view"] not in views:
            errs.append(f"{at}.view: {f['view']!r} not rendered ({views})")
        if not 0.0 <= f["confidence"] <= 1.0:
            errs.append(f"{at}.confidence: {f['confidence']} not in 0..1")
    return errs


def review_md(label: str, out_dir: str, sites: list[dict]) -> str:
    """The reviewer's page: what to do, the rubric, the answer schema, then
    per site its line, its images in order and the answer to write."""
    answers = f"{out_dir}/answers.json"
    lines = [f"# Plausibility review: {label}", "",
             "You are the reviewer. For each site below, view every image with the Read "
             "tool, in order, and judge it by the rubric. Copy `answers.template.json` to "
             f"`{answers}`, fill each site's answer, then run",
             "", "    venv/bin/python tools/harness/critic.py "
             f"--answers {answers} --out {out_dir}", "",
             "which validates the answers and maps each box to lat/lon on the contact sheet.",
             "", "## Rubric", "", RUBRIC, "", "## Answer schema (per site)", "", "```json",
             json.dumps(SCHEMA, indent=1), "```", ""]
    for s in sites:
        lines += [f"## Site `{s['name']}`", "", s["line"], "",
                  f"- lat/lon {s['lat']:.6f},{s['lon']:.6f}; radius {s['radius_m']:.0f} m",
                  "- images, in order:"]
        lines += [f"  {k + 1}. view `{v}`: `{out_dir}/{rel}`"
                  for k, (v, rel) in enumerate(s["images"].items())]
        lines += ["", "Answer (the value of `sites[\"" + s["name"] + "\"]`; a finding is "
                  "`{\"category\", \"view\", \"box\": [x0, y0, x1, y1] in 0..1000, "
                  "\"severity\", \"confidence\", \"description\"}`):", "", "```json",
                  json.dumps(empty_answer(), indent=1), "```", ""]
    return "\n".join(lines)

"""Per-cluster object seating — the seat-disagreement cut, bake-and-pad,
and the bridge rule.

Design: ``docs/specs/per-cluster-object-seating-spec.md`` sections 3.2,
4.2, 4.3 and 5.1.  Origin (owner, 2026-07-26, HECA "a ton of floating
objects"): a heavy payware pack welds its whole terminal complex into
ONE km-scale contact component.  On flat ground (KCLT 0.022 m / KBNA
0.005 m of ground-contact relief) one rigid seat serves it perfectly; at
HECA the same topology sits on 26 m of REAL relief, the rigid-seat span
limit refuses the lot, and — with supporter fate — the refusal cascades
to 6,339 inheritors.  Correct, and useless.

What these tests pin, all hermetic (synthetic geometry against
hand-written meshes in ``tmp_path``, no network, no X-Plane install):

* THE CUT (section 3.2).  Two four-object groups on a 24 m terrain step,
  chained into one structure by a single ground-to-ground contact: with
  the gate ON the contact is cut and both halves seat on their own
  plateau; with the gate OFF the whole structure is refused, exactly as
  it is today.  Byte-for-byte legacy behaviour when the gate is off is
  the primary regression guarantee, and a structure whose relief is
  small at the T scale must produce IDENTICAL deltas with the gate on
  (the KCLT/KBNA degeneracy guarantee, section 2).
* BAKE-AND-PAD (section 4.3).  A cluster that no single offset can seat
  — a long building climbing a gentle slope, every contact edge under T
  — is no longer refused: it seats at its median and raises
  ``ClusterPadRequest``s for the residual groups terrain must close.
* THE BRIDGE RULE (section 4.2a).  An elevated component contacting two
  clusters joins its majority-contact side and the residual toward the
  other is REPORTED, never averaged across.
* THE PAD LAW's clip (section 5.1 clause 2, owner ruling R2): pavement
  wins absolutely — a pad footprint is differenced against the airside
  polygons before it can be emitted, and a pad wholly inside pavement is
  inadmissible rather than shrunken.
"""

from __future__ import annotations

import math


from auto_patch import (
    config,
    obj8_reader,
)


METRES_PER_DEGREE_LATITUDE = obj8_reader.METRES_PER_DEGREE_LATITUDE

# ── mesh construction ─────────────────────────────────────────────────


# ── pool construction ─────────────────────────────────────────────────


_COURTYARD_RESOURCES = (
    "bottom.obj", "right_s.obj", "right_m.obj", "right_n.obj", "top.obj",
)


# ── the reseat threshold, per CLUSTER ─────────────────────────────────


def test_the_tolerance_guard_holds():
    """Spec section 3.3: T must exceed the contact epsilon it partitions
    across (config asserts this at import; pin it here so a future edit
    to either number is caught by the suite, not by a build)."""
    assert (
        config.DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M
        > config.DSF_OBJECT_CONTACT_EPSILON_M
    )
    assert math.isfinite(config.DSF_OBJECT_PAD_MAX_RELIEF_M)

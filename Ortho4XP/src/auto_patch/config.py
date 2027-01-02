"""The constants of the v1 pavement builder that something still READS.

SPLIT DOWN with the v1 engine's deletion (stage B round 2, lane ``v1cut``,
2026-10-04): 325 of 681 top-level names — every one that no module under
``src``, no tool and no test named, by attribute, import or string — went
with the modules that read them.  What is left is read by the surviving
``auto_patch`` modules (the drivers, the readers, the object stage), by
``auto_patch_v2``, or by the CENSUS (``tools/check_grade.py`` and
``tools/harness/law_support/``, which price a patch against the FAA / ICAO
rulesets defined here).

It is NOT where new law goes: v2's law is DATA
(``auto_patch_v2/law/*.toml``), and ``tests/auto_patch_v2/test_law_tables.py``
holds those tables against the values below for as long as both exist.
``provenance.config_digest`` hashes every public constant here into the
patch freshness stamp, so adding or removing one invalidates built patches
once.

For user-facing knobs (GUI / cfg-file persistence) register the
variable in O4_Cfg_Vars.py instead.
"""

__all__ = [
    "LOG_VERBOSITY",
    "DSF_OBJECT_FOOTPRINT_UNION",
    "DSF_OBJECT_REANCHOR",
    "DSF_OBJECT_ALLOW_ANIM",
    "DSF_OBJECT_MIN_REACH_M",
    "DSF_OBJECT_CONTACT_EPSILON_M",
    "DSF_OBJECT_WORKLIST_BBOX_MARGIN_M",
    "DSF_OBJECT_FOOTPRINT_HEIGHT_M",
    "DSF_OBJECT_ELEVATED_BASE_M",
    "DSF_OBJECT_MAX_FOOTPRINT_AREA_M2",
    "DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M",
    "DSF_OBJECT_CONNECTOR_PREFILTER",
    "DSF_OBJECT_CONNECTOR_SPAN_M",
    "DSF_OBJECT_CONNECTOR_MAX_FILL",
    "DSF_OBJECT_MAX_STRUCTURE_SPAN_M",
    "DSF_OBJECT_MIN_BUILDING_HEIGHT_M",
    "DSF_OBJECT_BUILDING_EVIDENCE",
    "DSF_OBJECT_NAME_VOUCH_SCOPED",
    "DSF_OBJECT_EVIDENCE_MIN_HEIGHT_M",
    "DSF_OBJECT_EVIDENCE_MIN_COVERAGE",
    "ROAD_APRON_EDGE_CONFORMANCE",
    "PAVEMENT_SCORE_WEIGHTS",
    "ROLE_GRADE_LIMITS",
    # Strict claim at a shared node (owner 2026-08-29c; spec
    # docs/specs/runway-crossing-strict-claim-spec.md)
    "STRICT_CLAIM_CAP",
    "STRICT_CLAIM_VALUE",
    "FLAT_SITE_FAST_PATH",
    "FLAT_SITE_FAST_PATH_QUANTUM_M",
    # HECA apron round 2 (docs/specs/heca-apron-round2-spec.md)
    "APRON_NODELESS_RADIUS_M",
    "APRON_LATTICE_SPACING_M",
    # HECA apron round 3 (docs/specs/heca-apron-round3-spec.md)
    # AIRSIDE NO-STEP LAW (docs/specs/airside-no-step-law-spec.md)
    "AIRSIDE_NO_STEP",
    "AIRSIDE_NO_STEP_WINDOW_M",
    "AIRSIDE_NO_STEP_K",
    "AIRSIDE_NO_STEP_RESEED",
    # HECA ROUND 4 (docs/specs/heca-round4-spec.md §H1-§H4 + Amendment 1:
    # four ship ON; ROAD_EVIDENCE_SEVER is retired-kept-gated OFF)
    "MEMBRANE_LAW_FLOOR",
    "PASS2_RELAXATION",
    "ADOPT_FREEZE_AIRSIDE_ONLY",
    "ROAD_EVIDENCE_SEVER",
    "TRANSVERSE_NO_STEP",
    # THE UNIFIED LAW BAND (docs/specs/unified-law-band-spec.md)
    # PADS AS BAND-BOUNDED VARIABLES
    # (docs/specs/pads-as-band-variables-spec.md)
    # LEMD ROUND 2 (docs/specs/lemd-rim-and-stations-spec.md §A/§B/§C)
    "STATION_EDGE_WELD",
    "TAUT_GRADED_STRIP",
    "ROAD_AIRSIDE_CROSSING_CONFORM",
    "ROAD_AIRSIDE_CONTACT_WIDEN",
    "ROAD_CONTACT_CAP_SCOPE",
    "ROAD_PATH_METRIC",
    "FLATNESS_CERTIFICATE_RATE_FACTOR",
    "FLAT_CERTIFICATE_COVERAGE",
    "BUILDING_SEAT_FLATNESS_TOLERANCE_M",
    "BUILDING_FRONTAGE_NEAR_MISS_M",
    "NEAR_MISS_FRONTAGE_SOFT_ROLES",
    "near_miss_frontage_budget",
    "TAXI_MAX_GRADE",
    "APRON_MAX_GRADE",
    "APRON_TERRACE_MAX_STEP_M",
    "APRON_TERRACE_JOINT_CLEARANCE_M",
    "APRON_TERRACE_CORRIDOR_HALF_WIDTH_M",
    "APRON_TERRACE_FACING_STEP_M",
    "APRON_TERRACE_FACING_PROXIMITY_M",
    "BUILDING_FRONTAGE_MAX_GRADE",
    "TERMINAL_MAX_GRADE",
    "TERMINAL_PADS_SLOPE",
    "PAD_MIN_AREA_M2",
    "TAXIWAY_CURVE_RUN_M",
    "TAXIWAY_MAX_GRADE_CHANGE_PER_M",
    "SERVICE_ROAD_MAX_GRADE",
    "SVC_PROFILE_REVERSAL_MIN_M",
    "SERVICE_ROAD_MAX_TRANSVERSE",
    "ROAD_TRANSVERSE_AXIS_MIN_DEG",
    "SERVICE_APRON_SPINE",
    "EDGE_ALTERNATION_TOL_M",
    "ROAD_CROSS_SECTION_LAW",
    "SVC_SPINE_FIRST",
    "RUNWAY_CROWN_TRANSVERSE",
    "TAXI_CROWN_TRANSVERSE",
    "RUNWAY_CROWN_SEAM_TAPER",
    "SERVICE_ROAD_WIDTH_M",
    "SERVICE_ROAD_PAVEMENT_NEAR_M",
    "RUNWAY_MAX_GRADE",
    "RUNWAY_END_GRADE",
    "RUNWAY_END_FRACTION",
    "TUNNEL_RAMP_MAX_GRADE",
    "STRUCTURE_RAMP_MAX_GRADE",
    "GROUNDSIDE_MAX_GRADE",
    "GROUNDSIDE_PAVEMENT_MAX_GRADE",
    "FAN_RAMP_CAP",
    "FAN_RAMP_LAW",
    "fan_ramp_law_cap",
    "RUNWAY_VERTICAL_CURVE_K_M",
    "RUNWAY_MAX_GRADE_CHANGE_PER_M",
    "RUNWAY_DEM_FOLLOW_LAW_BAND_M",
    "runway_dem_follow_band_m",
    "RUNWAY_FLEX_MAX_ROUNDS",
    "RUNWAY_FLEX_ROUND_DRAIN_FLOOR_M",
    "RUNWAY_FLEX_DEMAND_TOL_M",
    "runway_flex_demand_tol_m",
    "RUNWAY_FLEX_ENDZONE_MATERIALITY",
    "GRADE_VISIBILITY_BUFFER_M",
    "ELEV_ROUNDING_NOISE_M",
    "SLOPED_QUAD_ROUNDING_NOISE_M",
    "ROUTE_FIELD_MODEL",
    "ROUTE_FIELD_LOCAL_WINDOW_M",
    "APRON_BACK_EDGE_GRADE",
    "APRON_TAXI_BLEND",
    "APRON_TAXI_TRANSITION_M",
    "TAXI_SLACK_TERMINALS",
    "CLEARANCE_MAX_REACH_M",
    "CLEARANCE_STATION_STEP_M",
    "RUNWAY_END_CLEARANCE_LENGTH_BY_CODE",
    "CLEARANCE_LATERAL_MAX_SLOPE",
    "RUNWAY_STRIP_HALF_WIDTH_BY_CODE",
    "RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_BY_CODE",
    "RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_FAA",
    "STRIP_PRECEDENCE_ENABLED",
    "WINGSPAN_BY_CODE_LETTER",
    "TAIL_HEIGHT_BY_CODE_LETTER",
    "EAT_SURFACE_CEILING_ENABLED",
    "EAT_FAA_DEPARTURE_SLOPE",
    "EAT_FAA_SETBACK_M",
    "EAT_EASA_TAKEOFF_CLIMB_SLOPE",
    "EAT_EASA_SETBACK_M",
    "EAT_MIN_CROSSING_DIST_M",
    "EAT_MAX_CROSSING_DIST_M",
    "EAT_RECT_SEGMENT_GAP_M",
    "EAT_MIN_RUNWAY_CODE_NUMBER",
    "EAT_RECT_MAX_ALONG_M",
    "EAT_FAA_ICAO_PREFIXES",
    "eat_surface_slope_and_setback",
    "ADJACENT_GROUND_LIP_WIDTH_M",
    "ADJACENT_GROUND_LIP_MIN_DOWN_SLOPE",
    "ADJACENT_GROUND_LIP_MAX_DOWN_SLOPE",
    "RUNWAY_STRIP_BAND_MIN_DOWN_SLOPE",
    "RUNWAY_STRIP_BAND_MAX_DOWN_SLOPE_BY_CODE",
    "TAXIWAY_STRIP_BAND_MIN_DOWN_SLOPE",
    "TAXIWAY_STRIP_BAND_MAX_DOWN_SLOPE",
    "TAXIWAY_STRIP_GRADED_HALF_WIDTH_BY_LETTER",
    "taxiway_strip_graded_half_width_for_letter",
    "ADJACENT_GROUND_UNGRADED_STRIP_MAX_UP_SLOPE",
    "ADJACENT_GROUND_DAYLIGHT_SLOPE_LIMIT",
    "GAP_PAVEMENT_CONFORM_MARGIN_M",
    "ONE_SOLVE_TERRAIN",
    "ONE_SOLVE_TERRAIN_RUNWAY_END_SKIRT",
    "ONE_SOLVE_TERRAIN_RUNWAY_END_RESA",
    "ONE_SOLVE_TERRAIN_GAP_FILL_SPINE",
    "ONE_SOLVE_TERRAIN_GRADED_STRIP",
    "ONE_SOLVE_TERRAIN_GRADED_STRIP_CONSTRUCT",
    "APRON_SHOULDER_WIDTH_M",
    "APRON_SHOULDER_MIN_DOWN_SLOPE",
    "APRON_SHOULDER_MAX_DOWN_SLOPE",
    "APRON_EDGE_WALL_MIN_DROP_M",
    "OLS_CUT_ENABLED",
    "OLS_APPROACH_FIRST_SECTION_SLOPE",
    "OLS_ROAD_REGRADE_ENABLED",
    "OLS_ROAD_RUNWAY_STANDDOWN",
    "OBJECT_BRIDGE_TERRAIN",
    "OBJECT_SPLIT_LEVEL_TERRAIN",
    "OBJECT_BASIN_TRENCH",
    "TUNNEL_FLOOR_BELOW_OBJECT_DECK_M",
    "BRIDGE_ROAD_CLEARANCE_M",
    "BRIDGE_ROAD_CLEARANCE_MINIMUM_M",
    # ── region rulesets (phase B) ──
    "CodeTable",
    "Ruleset",
    "RULESETS",
    "DEFAULT_RULESET",
    "ICAO_RULESET",
    "FAA_RULESET",
    "ADG_BY_CODE_LETTER",
    "FAA_RSA_HALF_WIDTH_M_BY_LETTER",
    "FAA_ROFA_HALF_WIDTH_M_BY_LETTER",
    "FAA_RULESET_FIRST_LETTERS",
    "FAA_RULESET_TWO_LETTER_PREFIXES",
    "RULESET_SPLIT_FAMILIES",
    "GROUNDSIDE_MIN_DRAINAGE_GRADE",
    "GROUNDSIDE_MIN_DRAINAGE_GRADE_PROVISIONAL",
    "CROWN_MINIMUM_BOUND_RUNWAYS",
    "CROWN_MINIMUM_BOUND_TAXIWAYS",
    "resolve_ruleset",
    "get_ruleset",
    "ruleset_runway_max_grade",
    "ruleset_runway_end_grade",
    "ruleset_runway_end_zone_length_m",
    "ruleset_runway_max_grade_change",
    "ruleset_runway_vertical_curve_k_m",
    "ruleset_runway_max_grade_change_per_m",
    "ruleset_runway_vertical_curve_min_change",
    "ruleset_strip_max_longitudinal_slope",
    "ruleset_strip_arc_rate_per_m",
    "ruleset_strip_half_width_m",
    "ruleset_strip_band_max_down_slope",
    "ruleset_taxi_max_grade",
    "ruleset_taxi_transverse_max",
    "ruleset_stand_max_grade",
    "ruleset_apron_min_drainage_grade",
    "ruleset_apron_max_grade_change",
    "ruleset_shoulder_transverse_band",
    "ruleset_shoulder_edge_dropoff",
    # ── the fabric-model reg set (W1, 2026-08-08) ────────────────────
    "FAA_VISIBILITY_MINIMA",
    "FAA_VISIBILITY_DEFAULT",
    "FAA_AAC_GROUPS",
    "FAA_ADG_NUMERALS",
    "FAA_RDC_BY_CODE_LETTER",
    "FAA_RSA_WIDTH_FT_BY_RDC",
    "FAA_ROFA_WIDTH_FT_BY_RDC",
    "FAA_ROFA_WIDTH_FT_SMALL_AIRCRAFT",
    "FAA_RSA_LENGTH_BEYOND_END_FT_BY_RDC",
    "FAA_RSA_LENGTH_PRIOR_TO_THRESHOLD_FT_BY_RDC",
    "FAA_TAXIWAY_SHOULDER_WIDTH_FT_BY_TDG",
    "FAA_TAXIWAY_SHOULDER_WIDTH_M_BY_TDG",
    "FAA_TAXIWAY_SHOULDER_WIDTH_FT_TDG6_FOUR_ENGINE",
    "FAA_TAXIWAY_SHOULDER_WIDTH_M_TDG6_FOUR_ENGINE",
    "ICAO_TAXIWAY_PLUS_SHOULDERS_TOTAL_WIDTH_M",
    "faa_rsa_width_ft",
    "faa_rsa_half_width_m",
    "faa_rofa_width_ft",
    "faa_rofa_half_width_m",
    "faa_rsa_end_length_m",
    "faa_rsa_end_datum_offset_m",
    "faa_rsa_governed_length_beyond_runway_end_m",
    "ruleset_strip_half_width_m_instrument",
    "ruleset_strip_band_authority_min_down_slope",
    "ruleset_strip_band_mandatory_down",
    "ruleset_runway_edge_lip",
    "ruleset_taxiway_edge_lip",
    "ruleset_taxiway_lip_carved_out_of_band",
    "ruleset_tofa_back_slope_ratio",
    "ruleset_taxi_transverse_min_provisional",
    "ruleset_taxi_crown_form_binding",
    "ruleset_taxiway_shoulder_width_m",
    "ruleset_taxiway_shoulder_paved_from_adg",
    "ruleset_taxiway_plus_shoulders_total_width_m",
    "ruleset_resa_length_datum",
    "ruleset_strip_beyond_end_m",
    "ruleset_resa_length_m",
    "RULESET_W2_FLIPS",
    "REG_AUTHORITY_CLASSES",
    "RegEntry",
    "REG_SET_ENTRIES",
    "REG_SET_ENTRY_INDEX",
    "reg_entry",
]


# ── Build logging verbosity ─────────────────────────────────────
# Single knob for how chatty an auto-patch build is.  Auto-patch sets
# ``O4_UI_Utils.verbosity`` to this when it runs.  Build-time
# verification ALWAYS runs (it's how we surface "this airport has
# errors") — this only controls how much else is printed.
#   2 = debug  : every progress / diagnostic message.
#   1 = normal : per-airport progress + verification summary.
#   0 = critical: only verification PROBLEMS + errors — the default, so
#                 a normal Ortho4XP run's output window stays quiet
#                 except when an airport patch has issues.
# CHATTER VOLUME ONLY.  It used to also gate the ``<patch>.axes.json``
# grade-law sidecar (user 2026-07-02, to keep production patch dirs
# clean); that gate is GONE (2026-08-05) — a debug-verbosity flag must
# never decide whether measurement is possible, and at the default it
# made every standalone census silently context-free.  The sidecar is
# written on every emit.  Env override O4_LOG_VERBOSITY for dev builds.
# (``import os as _os`` only enters scope further down this file.)
import os as _os_early  # noqa: E402
try:
    LOG_VERBOSITY = int(_os_early.environ.get("O4_LOG_VERBOSITY", "0"))
except ValueError:
    LOG_VERBOSITY = 0


# ── Aerodrome longitudinal grade standards (single source of truth) ──
# Every grade / vertical-curve rule VALUE lives here so the whole tuning
# surface is auditable in one place; other modules import these rather
# than redefining literals.  See docs/STANDARDS.md for the citations.
# Values are rise/run (decimal: 0.015 = 1.5%).
#
# These stay separate named constants even where the value currently
# coincides (taxiway, apron and runway are all 1.5% today) because they
# trace to different standards and may diverge — e.g. EASA could tighten
# the runway cap without touching taxiways.
TAXI_MAX_GRADE = 0.015          # FAA AC 150/5300-13 taxiway-family
# ICAO Annex 14 Vol I §3.9.8 makes the taxiway longitudinal-grade cap
# SIZE-DEPENDENT: code letters C–F (wide, ≥15 m) cap at 1.5 %, but code
# letters A/B (narrow, <15 m) may grade up to 3 %.  Stock auto_patch held
# every taxiway to 1.5 %, over-flattening small taxiways and spending grade
# budget (corridor flex / apron ramps) to keep them gentler than the spec
# requires.  See ``taxi_grade_cap_for_letter`` + the ``TAXI_GRADE_BY_WIDTH``
# gate below.
TAXI_MAX_GRADE_NARROW = 0.030   # ICAO Annex 14 code A/B taxiway-family
# TRANSVERSE (cross) grade cap — the cT in the anisotropic within-shape allowance
# cL·Δs∥ + cT·Δs⊥ (see ``taxi_transverse_cap_for_letter`` +
# docs/anisotropic_edge_handling_plan.md).  ICAO Annex 14 Vol I §3.9.11 caps the
# taxiway TRANSVERSE slope at 2 % for code A/B and 1.5 % for C–F — so for C–F it
# coincides with the longitudinal cap (isotropic) and only A/B is genuinely
# anisotropic (cT 2 % < cL 3 %).
TAXI_MAX_TRANSVERSE_NARROW = 0.020   # ICAO Annex 14 §3.9.11 code A/B transverse

# Transverse LAW cap for service roads (AASHTO normal crown high end,
# 2 %; up to 2.5 % only in intense-rainfall areas).  Used as the cT in
# the anisotropic allowance so a service road's cross-section cannot
# legally tilt at its 5 % LONGITUDINAL cap (25 cm across a 5 m road —
# the user-visible ridge/valley budget this replaces).
SERVICE_ROAD_MAX_TRANSVERSE = 0.020
ROAD_TRANSVERSE_AXIS_MIN_DEG = 45.0
#: ONE KILL SWITCH for the whole 25g reading (census AND solve — they are
#: one law and land together).  OFF restores the pre-ruling frame exactly:
#: every road pair prices at its longitudinal cap and the
#: ``road_cross_section`` family censuses zero.
ROAD_CROSS_SECTION_LAW = (
    _os_early.environ.get("O4_ROAD_CROSS_SECTION_LAW", "1") == "1")
# Aprons + building pads grade at 1% (user 2026-06-18: "both builds and aprons
# should be 1%") — flat is preferred 99% of the time, the cap is the fallback.
# JUNCTIONS stay at the TAXI rate (1.5%): they are part of the moving network
# where 1.5% taxiways flow through, not parking surface (decoupled below).
APRON_MAX_GRADE = 0.01          # apron + building pad, all directions
# CAP BY EDGE PORTION (owner RULINGS 2026-09-04t-2, refining 2026-07-06): a
# junction / road sharing a LONG EDGE with an apron takes the apron cap on
# the portion ALONG the apron only; a MOUTH (a corridor joining or leaving
# the apron across its own width) keeps its own cap.  "Long" = the
# contiguous shared run's length is at least this many face WIDTHS (the
# short side of the face's minimum rotated rectangle): a square-on mouth
# shares ~1.0 width, a 45-degree skewed one ~1.4, a face running along an
# apron a multiple.  The v2 law table carries the same value
# (auto_patch_v2/law/emit.toml within_shape.apron_edge_portion_min_width_ratio;
# tests/test_harness.py holds them equal).  Read by the ORACLE
# (tools/check_grade.py) — the v1 solver still binds the whole body.
APRON_EDGE_PORTION_MIN_WIDTH_RATIO = 1.5
# The building-frontage rule (user 2026-07-02/03, buildings-heaviest):
# ANY within-shape pair touching a building pad is capped here no matter
# which face role hosts it (grade_law.classify_pair binds it last).
BUILDING_FRONTAGE_MAX_GRADE = APRON_MAX_GRADE
# APRON↔TAXI GRADE BLEND (user 2026-06-25) — defined below, where ``import os as
# _os`` is in scope: APRON_TAXI_BLEND / APRON_TAXI_TRANSITION_M.
# (2026-06-13) APRON BACK-EDGE RAMPS — docs/apron_back_edge_ramps.md.  The
# back strip of an apron (building frontage + gaps BETWEEN buildings, farthest
# from taxi routes) may grade up to this steeper cap so building pads can stay
# flat on sloping terrain: the apron TWISTS — tight 1% taxi-facing front, a
# steeper back that tracks each pad's flat level, ramps between buildings.  4%
# matches groundside / tunnel ramps (drivable, not smooth-for-taxiing).  Only
# back EDGES (both endpoints in the back band) carry it; front-to-back chords
# keep APRON_MAX_GRADE so the transition stays gradual.
APRON_BACK_EDGE_GRADE = 0.040
# Terminal pads.  0.0 = perfectly FLAT (the default — a terminal building sits on
# one floor altitude); the solver derives its flatness from this cap (cap 0 → the
# flat / rigid-pad code path).  Raise it (e.g. to APRON_MAX_GRADE) to let terminals
# GRADE like aprons — they then follow terrain within the cap through the same
# visibility-graph path as every other surface, no special case.
# Terminal pads are rigid FLAT by default in the SOLVER (a building sits on one
# floor); this value is the MAXIMUM grade a terminal MAY take when it cannot stay
# flat — a pad squeezed between a low and a high runway must SLOPE to stay in grade
# to both (user 2026-06-09: flatness yields to grade).  It is also the cap the
# grade VALIDATOR (tools/check_grade.py, via ROLE_GRADE_LIMITS) holds terminals to,
# so the test always checks whatever the config says for each role.
TERMINAL_MAX_GRADE = APRON_MAX_GRADE
# Taxiway vertical-curve rate (rise/run change per metre) — the taxi
# sibling of RUNWAY_MAX_GRADE_CHANGE_PER_M (driver.py re-exports it as
# MAX_TAXIWAY_GRADE_CHANGE_PER_M).  1/3000 ⇒ a full 1 % grade change
# needs ≥ 30 m of run (FAA AC 150/5300-13 taxiway vertical-curve
# guidance).  ENFORCED as the spine-profile FAIRING law (user
# 2026-07-04, task 3): the spine solve bounds every grade CHANGE along
# a route chain by it (``_fair_spine_chains``), and
# ``tools/check_grade.py`` validates the same rate on the emitted
# profile — the grade law alone lets the solve track DEM noise in
# legal ±cap wiggles (the residual-waviness class).
# NOT TUNABLE, and never from the environment (docs/RULINGS.md
# 2026-08-05, build-complete-then-debug: "NO GATES.  Every believed-in
# law becomes standing law; O4_ law gates and their env overrides are
# DELETED as their territory is touched").  This is a LAW value — the
# run required per unit grade change — so it is a plain constant here
# and nowhere else; ``O4_TAXIWAY_CURVE_RUN_M`` is GONE.  3000 m of run
# per unit grade change = 30 m per 1 %, the FAA AC 150/5300-13 §4.14.1
# taxiway vertical-curve rate cited above.
TAXIWAY_CURVE_RUN_M = 3000.0
TAXIWAY_MAX_GRADE_CHANGE_PER_M = 1.0 / TAXIWAY_CURVE_RUN_M
# GROUND-VEHICLE SERVICE ROAD longitudinal grade — OWNER CONSTANT, approved
# 2026-08-03 (docs/RULINGS.md "Owner constants: lot 5%, service road 8%";
# docs/STANDARDS.md row "Ground-vehicle service road").  History: 4 % →
# 5 % (user 2026-07-04, design judgement) → 0.080 on the cited standard.
# VDOT Road Design Manual Appendix A1, "Geometric Design Standards for
# SERVICE ROADS (GS-9)", table "Relationship of maximum grades to design
# speed": LEVEL terrain 8 % at 10-20 mph and 7 % at 30-40 mph (rolling
# 9-12 %, mountainous 12-18 %).  An airport service road is the level-
# terrain, low-design-speed case, so 8 % is its standard maximum.  No
# aviation authority regulates it (FAA/ICAO/EASA/ACRP verified silent).
# COUPLING (flagged for the owner, docs/RULINGS.md): ``service_junction``
# rides this SAME constant — ``ROLE_GRADE_LIMITS`` below maps both
# ``service_road`` and ``service_junction`` to it, and so do
# ``grade_graph._body_cap``/``_cap_label`` and the check_grade twin.
# Raising it to 8 % therefore raises service JUNCTIONS to 8 % as well; if
# junctions are to be split from the road body that is a second owner
# ruling and a second constant, not an implementer's call.
SERVICE_ROAD_MAX_GRADE = 0.100   # 0.080 -> 0.100 (owner RULINGS 2026-10-07b (2): roads and ramps up to 10 %)
# Ground-vehicle ``service_road`` rect geometry (session 47).
SERVICE_ROAD_WIDTH_M = 6.0          # corridor width for a service-road rect
RUNWAY_MAX_GRADE = 0.015        # FAA AC 150/5300-13B runway longitudinal (ARC C-E)
RUNWAY_END_GRADE = 0.008        # EASA CS-ADR-DSN / ICAO Annex 14, first/last quarter (code 3/4)
TUNNEL_RAMP_MAX_GRADE = 0.100   # 0.080 -> 0.100 (owner RULINGS 2026-10-07b (2): roads and ramps up to 10 %); RULINGS 2026-09-12m (owner): a tunnel ramp takes the ROAD cap (= SERVICE_ROAD_MAX_GRADE, VDOT GS-9); was 0.040 (user 2026-05-08).  This constant is what the CENSUS prices tunnel_ramp at (ROLE_GRADE_LIMITS -> tools/check_grade.py) and the v2 law tables twin it (tests/auto_patch_v2/test_law_tables.py: rulesets tunnel_ramp.longitudinal / structures tunnel.ramp_max_grade) — ONE cap for verify and census
# THE STRUCTURE RAMP LAW (owner RULINGS 2026-09-08m (a) / 08u (2)): a v2
# structure's own access ramp — a basement door's ramp, a kerb-wall
# corridor's climb — is a private vehicle ramp, not a portal taxi ramp
# (4 %) and not a service road (8 %): it may steepen to 10 % where its
# climb stops at airside pavement.  V1 EMITS NO SUCH SHAPE; the constant
# exists as the LAW NAME the v2 emitter's oracle alias prices those faces
# under (``o4_grade_law='structure_ramp'``, precedence.toml
# ``oracle_law``), so the census judges them at the cap v2 bound them at
# instead of at ``service_road``'s 8 % (measured: 181 lawful OTHH
# wall-corridor rows at 8.2 %).  THE NUMBER LIVES ONCE MORE, in
# ``auto_patch_v2/law/structures.toml [tunnel] ramp_max_grade`` (the road
# ramp law; an object-framed ramp's OWN grade is uncapped since owner
# RULINGS 2026-10-07e and rides ``o4_grade_law_cap_lifted``), and v2's
# law twin asserts the two agree.
STRUCTURE_RAMP_MAX_GRADE = 0.100
# GROUNDSIDE (curbside / parking lot) ramp grade — OWNER CONSTANT, approved
# 2026-08-03 on the primary-source research (docs/RULINGS.md "Owner
# constants: lot 5%, service road 8%"; docs/STANDARDS.md row "Groundside
# pavement").  The old 0.040 was UNCITED (inherited from the tunnel-ramp
# constant, user 2026-05-22).  0.050 is the walking-surface ceiling every
# landside authority converges on:
#   * ADA 2010 Standards §403.3 — running slope of a walking surface shall
#     not be steeper than 1:20 (= 5.0 %);
#   * Iowa SUDAS Design Manual ch. 8 §8B-1 (Parking Lots, Layout and
#     Design) — "Slopes greater than 5% are discouraged";
#   * City of Santa Barbara Parking Design Standards §D.5 — "The slopes of
#     all parking areas shall not exceed 5%, excluding ramps".
# No aviation authority regulates a landside lot grade (FAA AC 150/5300-13B,
# ICAO Annex 14 / Doc 9157, EASA CS-ADR-DSN and ACRP 25 verified SILENT), so
# the value is region-invariant — there is no FAA/ICAO split to apply.
GROUNDSIDE_MAX_GRADE = 0.050
# ── THE CAP GROUNDSIDE **PAVEMENT** GRADES AT (owner 2026-08-12) ─────
# "groundside_pavement's cap moves from GROUNDSIDE_MAX_GRADE 5 % to THE
# ROAD LIMIT (config's ROAD/SERVICE_ROAD cap — one constant, no second
# number)."  A lot carries the same vehicles a service road does, so it
# takes the same number.
#
# THIS IS AN ALIAS, NOT A VALUE: it is ``SERVICE_ROAD_MAX_GRADE``
# itself (asserted by identity in ``tests/test_owner_constants_round``),
# so re-ruling the road limit re-rules the lot with it and no copy can
# drift.  It exists so that every SAME-LAW site — the role table, the
# lot emitter's seat and ring limiter, the post-solve chord (Lipschitz)
# limiter, the lateral strictest-cap min — says WHICH law it obeys
# instead of spelling "the service-road standard" over a car park.
#
# ``GROUNDSIDE_MAX_GRADE`` above keeps its OTHER consumers: they are
# different laws that happened to share the value (the fan-ramp zone
# ``FAN_RAMP_CAP``, the groundside band's off-route pricing, the
# object-pad pull rate, the below-grade transition law).
GROUNDSIDE_PAVEMENT_MAX_GRADE = SERVICE_ROAD_MAX_GRADE
# ── THE FAN-RAMP LAW's cap and law name (owner RULINGS 21f0980) ──────
# "between frontages at the back edge, the fan-ramp zone carries up to
# 5 % continuous grade fanning between building seat levels".  The VALUE
# is the groundside class's, named once here so the solver
# (``grade_graph._body_cap_unbounded``) and the validator
# (``tools/check_grade``) cannot each carry their own copy — the same
# single-source rule every other grade constant in this file follows.
#
# ``FAN_RAMP_LAW`` is the ``o4_grade_law`` way-tag VALUE that carries the
# declaration across the emit boundary, exactly as ``'apron'`` carries
# ``adopts_apron_grade``.  ONE FUNCTION resolves it on both sides
# (:func:`fan_ramp_law_cap`) so a tag rename cannot desync the readers.
FAN_RAMP_CAP = GROUNDSIDE_MAX_GRADE
FAN_RAMP_LAW = "fan_ramp"


def fan_ramp_law_cap(law_value):
    """THE fan-ramp resolver — ``FAN_RAMP_CAP`` for the declared law
    value, ``None`` for anything else.

    Both readers call THIS: the solver through
    ``grade_graph.GradeShape.fan_ramp_zone`` (set from
    ``BuiltShape.fan_ramp_zone`` on the layout side and from this tag on
    the OSM side), the census through ``check_grade._role_grade_limit``.
    A patch predating the law carries no tag, reads ``None``, and is
    judged exactly as before.
    """
    return FAN_RAMP_CAP if law_value == FAN_RAMP_LAW else None


# FAA vertical-curve rule L = K × |Δg|.  K = 305 m for ARC C/D (lighter
# A/B ≈ 76 m, heavy E ≈ 610 m).  ``RUNWAY_MAX_GRADE_CHANGE_PER_M`` is the
# segment-smoother's equivalent: a 1% grade change needs ~305 m of curve,
# i.e. ~1/30000 grade change per metre of pavement.
RUNWAY_VERTICAL_CURVE_K_M = 305.0
RUNWAY_MAX_GRADE_CHANGE_PER_M = 1.0 / 30000.0
# (The 2026-06-06 "0 = flat" band ``RUNWAY_DEM_FOLLOW_BAND_M`` was the
# gate-off arm of the DEM-follow seeding below; it was deleted with the
# gate.  History it must not lose: the ORIGINAL 5.0 m band was UNBOUNDED
# and let mid-runway free-float 4.5 m into a valley at CYXY 14R/32L,
# pulling stub A to 7.4 %.  The band below is bounded by the FAA
# vertical-curve term instead, and ``faa_joint_solve`` still enforces
# every grade/curvature cap regardless.)

# Within-shape grade-audit geometry — the SINGLE SOURCE OF TRUTH shared by the
# runtime audit (``elevation._report_within_shape_violations``, the WARN shown
# in the Ortho4XP window) and the validator (``tools/check_grade.py``, what the
# test suite asserts), so the two never diverge:
#   * A within-shape grade constraint exists between two MUTUALLY-VISIBLE
#     vertices — a pair whose straight chord stays inside the polygon (grown by
#     ``GRADE_VISIBILITY_BUFFER_M``).  Visibility is the gate: a chord that
#     cuts across a non-convex notch is a phantom path and excluded.
#   * Under ``ROUTE_FIELD_MODEL`` (below) visibility chords are additionally a
#     LOCAL law only: pairs longer than ``ROUTE_FIELD_LOCAL_WINDOW_M`` are not
#     graded against each other (ring-adjacent pairs — the physical edge —
#     always are); the LONG-RANGE law is the route-band check instead.
#   * ``ELEV_ROUNDING_NOISE_M`` absorbs the EMIT rounding (2-decimal since
#     the V15 quantization fix: +/-0.005 per endpoint) plus the final GS
#     convergence tolerance.  The old 0.15 was sized for 1-decimal emit and
#     on short pairs it dwarfed the cap itself (a 5 m edge could legally
#     step 0.15 m + cap ~ 4.5 % -- user-visible steep edges at 0 reported
#     violations, 2026-07-03).
GRADE_VISIBILITY_BUFFER_M = 1.0
ELEV_ROUNDING_NOISE_M = 0.03
# Coarse-emit sibling of ``ELEV_ROUNDING_NOISE_M`` for SLOPED-QUAD shapes
# (2026-07-17).  A tilted 4-corner way is emitted as ``altitude_high`` /
# ``altitude_low`` quantized to 0.1 m (``bridges.py`` ``_emit_tunnel_portals``
# grade_safety_margin) — 10x coarser than the 0.01-m per-node ``alt_abs`` grid.
# A within-shape pair spanning the high and low corners of such a quad (or a
# per-node shape welded to one) therefore carries up to a full 0.1-m emit step
# on top of the solved field, which the 0.03-m per-node envelope cannot absorb:
# short tunnel_ramp / bridge-portal pairs solved to their 3.5-4 % plan grade
# then read a few hundredths over cap purely from the coarse round (SPJC
# tunnel_ramp #499-502: 4.1-4.2 % vs the 4 % cap).  The SAME 0.1-m envelope is
# reused for JUNCTION-family ring edges (``check_grade._pair_quant_noise_m``):
# junction rings are rebuilt by the conformance / planarization / weld pass
# (T-vertex + unshared-corner inserts, epsilon-wedge welds), which displaces a
# short ring edge by up to a decimetre — the same magnitude — so a short
# junction edge reads over its 1.5 % cap from weld displacement, not a real
# grade defect (SPLP junction #68: 6 cm over 0.85 m).  Sized like the
# runway-end-skirt reader's 0.1-m sloped-quad tolerance
# (``_check_runway_end_skirt_edges``), NOT a per-airport fudge.
SLOPED_QUAD_ROUNDING_NOISE_M = 0.1
# ── Emit-quantization grade margin — RETIRED 2026-08-05 ──────────────────
# ``EMIT_QUANTIZATION_MARGIN_M`` (and its ``O4_QUANT_MARGIN`` env read) are
# DELETED.  The problem was real: ``to_osm`` emits elevations rounded to
# 0.01 m, so a pair solved exactly AT its budget can read over the law in the
# emitted patch.  The FIX was wrong: shrinking every SWEEP budget by one grid
# step is correct PER PAIR but compounds PER PATH — an N-hop route lost
# ``N × margin`` of envelope no law ever took (HEAZ, measured: a 69-hop
# witness route stole 0.63 m and the projection burned 3983 sweeps chasing
# the deficit; the stall adjudication read "593 of 2032 INFEASIBLE" against a
# system whose raw envelope is 0/2032).
# STANDING LAW (docs/RULINGS.md 2026-08-05, build-complete-then-debug): the
# sweeps enforce the RAW law budgets, and the 0.01 m guarantee lives at EMIT
# in :mod:`auto_patch.emit_snap` — a per-pair, law-aware grid snap bounded by
# ONE grid step per node BY CONSTRUCTION, so it cannot compound along a path.

# Per-role within-shape grade limits (rise / run).  The validator in
# tools/check_grade.py uses this table to decide whether a vertex pair on
# a polygon's ring is in violation.  ``None`` means "skip the within-shape
# grade check for this role" — used for shapes that intentionally trace
# terrain (boundary outline, groundside curbside) or that are vertical
# structures (retaining walls).  Values reference the named caps above so
# there is a single source.
ROLE_GRADE_LIMITS = {
    # Taxiway-like surfaces — 1.5% along centerline (axis), tested
    # here as 1.5% between any pair of ring vertices since the
    # ring follows the axis closely.
    "runway":             RUNWAY_MAX_GRADE,
    "primary_parallel":   TAXI_MAX_GRADE,
    "secondary_parallel": TAXI_MAX_GRADE,
    "stub":               TAXI_MAX_GRADE,
    "cross_connector":    TAXI_MAX_GRADE,
    # Apron — 1% all directions (user 2026-06-18).  Junction stays at the
    # TAXI rate (1.5%): it is the moving network where taxiways flow through,
    # not parking surface.
    "apron":              APRON_MAX_GRADE,
    "junction":           TAXI_MAX_GRADE,
    # Building pads (terminals / hangars / towers): drives the
    # flat-vs-graded code path — see TERMINAL_MAX_GRADE.  The role was
    # renamed from "terminal" (user 2026-06-12); the legacy key stays
    # as a read alias so check_grade still validates pre-rename
    # patches on disk.
    "building":           TERMINAL_MAX_GRADE,
    "terminal":           TERMINAL_MAX_GRADE,  # legacy alias (read-only)
    # Tunnel ramps descend from pavement elevation to the tunnel
    # floor; 4% is the navigable taxi grade for ramped portals
    # (per user 2026-05-08).
    "tunnel_ramp":        TUNNEL_RAMP_MAX_GRADE,
    # THE STRUCTURE RAMP (owner 2026-09-08m (a) / 08u (2)): the oracle's
    # law name for a v2 structure's own access ramp (a door ramp, a
    # kerb-wall corridor's climb), 10 %.  No v1 shape carries the role —
    # it is reached only through a v2 patch's ``o4_grade_law`` tag.
    "structure_ramp":     STRUCTURE_RAMP_MAX_GRADE,
    # Ground-vehicle service roads (apt.dat 1206) grade along their
    # axis like a taxiway but at 8% — VDOT GS-9 level terrain (owner
    # 2026-08-03; see SERVICE_ROAD_MAX_GRADE above).
    "service_road":       SERVICE_ROAD_MAX_GRADE,
    # Service-road network junctions (bends / intersections) — graded
    # all-direction at the SAME car-logic cap as the rects.  This
    # coupling is deliberate and flagged for the owner: splitting the
    # junction rate from the road-body rate needs its own ruling and its
    # own constant.
    "service_junction":   SERVICE_ROAD_MAX_GRADE,
    # ── Skip-list (no grade enforcement) ─────────────────────────
    # Airport boundary is a footprint outline that traces real
    # terrain at 5 m vertex spacing.  No taxiable surface, no
    # grade rule applies.
    "boundary":           None,
    # Retaining walls are vertical 4-vertex polygons with 2 corners
    # at apt elev and 2 at tunnel-floor elev; the wall is vertical
    # by design.  Grade between the high and low corners is the
    # full step over a sub-metre run.
    "retaining_wall":     None,
    # Groundside pavement (cars / buildings, curbside / drop-off /
    # parking) follows the DEM but is graded like a ramp so steep
    # terrain is smoothed to a navigable surface rather than tracing raw
    # terrain.  ITS CAP IS THE ROAD LIMIT (owner 2026-08-12, RULINGS
    # "GROUNDSIDE PAVEMENT GRADES AT THE ROAD LIMIT"): it carries the
    # same vehicles the service road does, so it takes the same number —
    # THE SAME CONSTANT, never a second one (the owner cited "~7 %"; the
    # ruling's substance is the road limit itself, and inventing a 7 %
    # of our own is precisely the second number the ruling forbids).
    # Was GROUNDSIDE_MAX_GRADE (5 %, the ADA §403.3 / SUDAS §8B-1 /
    # Santa Barbara §D.5 walking-surface ceiling, owner 2026-08-03);
    # that constant keeps its other consumers — the fan-ramp law and
    # the groundside band's off-route pricing are different laws that
    # happen to have shared the value.  Specimen: KCLT's hillside lots
    # (ways -11715 / -11729), 5-7 % of real terrain, flat only while
    # apron law was flattening a car park.
    "groundside_pavement": GROUNDSIDE_PAVEMENT_MAX_GRADE,
    # Wingtip / RESA clearance cuts trace the cut terrain surface
    # (per-vertex node_altitudes computed directly against the DEM
    # and a ramped ceiling); like the boundary they carry no
    # within-shape grade rule.
    "taxiway_clearance":  None,
    "runway_clearance":   None,
    # Adjacent-ground graded strips trace the corridor bound (per-vertex
    # node_altitudes against the DEM + the lawful floor/ceiling); like the
    # clearance cuts they carry no within-shape PAVEMENT grade rule — the
    # adjacent-ground validator (slice 4) checks them against the corridor.
    "graded_strip":       None,
    # OLS cuts trace the obstacle-limitation ceiling (transitional /
    # approach first section) the same way — a lawful bound, not
    # pavement; ``verification.check_ols_surfaces`` is their reader.
    "ols_cut":            None,
    # Object-derived bridge terrain (feature B, user ruling R12): the
    # trench is the flat under-deck corridor floor, the causeway the flat
    # abutment approach plate — both born at layout time with per-vertex
    # node_altitudes at the grade-law value and FLAT by law (no
    # within-shape grade rule; the lockstep bridge validators check them
    # against the law functions instead).
    "bridge_trench":      None,
    "bridge_causeway":    None,
    # Terrain-side BUILDING PADS (per-cluster-object-seating-spec section
    # 5.4, gate DSF_OBJECT_OBJECT_PADS): off-pavement terrain raised or
    # lowered to meet a seated building's base, welded to pavement and
    # blended to DEM.  Like the clearance / band / OLS features it is a
    # POST-SOLVE emission whose values are pure law
    # (``grade_law.object_pad_*``), not a taxiable pavement surface, so it
    # carries no within-shape pavement grade rule — its own lockstep
    # reader is ``verification.check_object_pads``.  A pad's outer face is
    # a BENCH by design (up to DSF_OBJECT_PAD_MAX_RELIEF_M over the
    # DSF_OBJECT_FOOT_PAD_MARGIN_M blend ring); capping it here would mint
    # a violation against every lawful bench.
    "object_pad":         None,
}

# NEAR-MISS BUILDING-FRONTAGE recognition radius (m).  A soft-pavement
# (apron / junction / service_junction) ring EDGE that passes within this of a
# building pad, with BOTH endpoints canonically unshared with the pad, faces
# that pad across an unpaved SLIVER: the frontage law binds across the gap
# (``|z(endpoint) − z(pad node)| ≤ APRON_MAX_GRADE·d``, ``d`` the endpoint's
# distance to the pad polygon) even though no vertex is shared.
#
# MOVED HERE from ``elevation_per_surface/route_profile/anchors.py`` (cycle-5
# instrument-fix item 6, taking up that constant's own standing TODO: "rule-
# value constants belong in config.py … migrate it to config.py in a
# follow-up").  It had to move because the law now has TWO readers — the
# solve's law edges and the census's ``frontage_near_miss`` family — and a
# rule value read from a solver-internal module is a second copy waiting to
# happen (grade-law completeness: emitter and validator lockstep, never two
# copies).  Value unchanged.
#
# It is greater than observed DSF-vs-apt.dat source offsets (~0.68 m measured
# at SPJC) and well below any real landscaped setback.  It is a VALUE-side
# recognition radius only: it moves no geometry and MINTS NO IDENTITY — the
# canonical interning radius stays ``SHARED_VERTEX_TOL_M`` and is never
# widened.
BUILDING_FRONTAGE_NEAR_MISS_M = 1.0
#: The soft-pavement roles the near-miss frontage law recognizes (the same set
#: ``build_building_seats``' frontage recognition keys on).  One tuple, read by
#: the solve's edge builder and the census twin alike.
#:
#: R7b (owner ruling 2026-08-15, the sink ruling): ``service_junction`` LEFT
#: this set — "a road NEVER welds to a building (a building pad datum is
#: legitimate for its own footprint and must not propagate into the road
#: network)".  The near-miss law is a WELD across a sliver, so a road on this
#: list is a road welded to a building at one remove; it was the second of the
#: three pad→road channels the CYXY lot-377 sink ran through (the first is the
#: authority-order weld in ``groundside.law_anchor_values``, the third the
#: frontage recognition in ``build_building_seats``).  AIRSIDE frontage —
#: ``apron`` and ``junction`` — is untouched: the apron↔building frontage weld
#: is its own standing owner ruling (2026-08-08).
NEAR_MISS_FRONTAGE_SOFT_ROLES = ("apron", "junction")


def near_miss_frontage_budget(distance_m: float) -> float:
    """THE near-miss frontage budget: how far the soft-pavement endpoint's
    value may sit from its pad node's, across a sliver ``distance_m`` wide.

    The building↔apron law across the gap, at the apron cap.  ONE authority:
    ``route_profile.anchors.near_miss_building_frontage_edges`` prices its law
    edges with it and ``tools/check_grade._check_frontage_near_miss`` judges
    the emitted patch with it."""
    return APRON_MAX_GRADE * float(distance_m)

# (session 61) Open residue holes with the in-pavement VISIBILITY-GRAPH router
# (pavement/hole_router.py) instead of the full-span centroid guillotine in
# `_decompose_polygon_with_holes`: routed two-bridge SPLIT cuts that bend
# around rects corner-to-corner, never plant a mid-edge node, and never shear a
# far corner.  Default OFF while A/B-validating on HECA; flip via env
# ``O4_HOLE_ROUTER=1`` for a single build.
import os as _os  # noqa: E402

# BUILD PROGRESS banners (user 2026-06-27).  ``progress.BuildProgress``
# prints a step-counted line to the Ortho4XP window at the start of each
# pavement-builder component so a watching user sees which step is
# running and how many remain.  Output-only — the emitted patch is
# byte-identical regardless.  O4_BUILD_PROGRESS=0 silences the banners.
BUILD_PROGRESS = _os.environ.get("O4_BUILD_PROGRESS", "1") == "1"

# Runtime within-shape grade WARN audit (``elevation._report_within_shape_violations``).
# It recomputes the full unified grade graph + reach bands on EVERY build just to
# print WARN chatter that nothing acts on (~12% of a HECA build).  The real grade
# gate is the CI test (``test_pavement_grade`` runs ``check_grade`` on the emitted
# patch).  Default OFF; set O4_REPORT_GRADE_AUDIT=1 to restore the build-time WARN
# lines for debugging.  Output-only — the emitted patch is identical regardless.
REPORT_GRADE_AUDIT = _os.environ.get("O4_REPORT_GRADE_AUDIT", "0") == "1"

# Parallel per-airport builds within a tile (driver.generate_auto_patches).
# Each airport's build is independent (its own OSM patch), so a ProcessPool over
# them cuts a many-airport tile from the SUM of build times toward ~the MAX.
# The tile DEM + already-extracted tile-level OSM data are shared to workers;
# each worker does its own cheap (~1s) per-airport OSM / apt.dat / DSF loads.
# Default ON (2026-06-30) for real-tile testing; the mechanism is validated
# BYTE-IDENTICAL to serial. Set O4_PARALLEL_AIRPORTS=0 to force the serial path
# (e.g. for debugging, or on a RAM-constrained machine — see the worker cap).
PARALLEL_AIRPORTS = _os.environ.get("O4_PARALLEL_AIRPORTS", "1") == "1"


def parallel_airports_worker_count(n_tasks: int) -> int:
    """Worker count for the per-airport build pool: ``min(tasks, all cores)``.

    The builds are independent and CPU-bound (the elevation solve), and the main
    process just waits on the pool, so use ALL logical cores by default — the
    real limiter is usually the airport count (few per tile).  Memory-constrained
    machines can cap it with ``O4_PARALLEL_AIRPORTS_N`` (each worker holds the
    tile DEM + its OSM + build peak, so a many-airport dense tile can be RAM-heavy)."""
    import os as _o
    env = _os.environ.get("O4_PARALLEL_AIRPORTS_N")
    if env and env.isdigit() and int(env) > 0:
        cap = int(env)
    else:
        cap = _o.cpu_count() or 1
    return max(1, min(n_tasks, cap))


# ROAD↔APRON EDGE CONFORMANCE (owner RULINGS 2026-08-25b; spec
# ``docs/specs/road-band-seal-scope-spec.md`` §2).  "A ROAD SHARING AN EDGE
# WITH AN APRON CONFORMS TO THE STRICTEST GRADE — IT BECOMES PART OF THE
# APRON."  The lateral-contiguity law is the enforcement point and its walk
# is a PERPENDICULAR probe that, by construction, cannot see a road dying
# INTO an apron; ``lateral_contiguity.edge_shared_roles`` asks for the
# contact directly (canonical vertex identity, never proximity) and folds
# the apron into the ring's cross-section class set, so the ring takes the
# apron cap and the EXISTING clause-(4)/(5) machinery decides — exactly as
# it does for lateral contact — whether it absorbs or carries the cap.
# Measured escape population (HECA, patch body 27292e8e62ed): 272 road
# rings edge-share with airside, 135 with an apron; 162 of the 469 shared
# edges are PERPENDICULAR to the road axis (the end connection an earlier
# closure deliberately excluded), 197 parallel but under the free-road
# width test's 25 m "the pavement IS the road" rule.
# ``O4_ROAD_APRON_EDGE_CONFORM=0`` restores the pre-ruling law exactly.
ROAD_APRON_EDGE_CONFORMANCE = (
    _os.environ.get("O4_ROAD_APRON_EDGE_CONFORM", "1") == "1")
# Joint-to-spine clearance (spec §2, PINNED by lead review).  The
# corridor cover is buffered by the corridor half-width PLUS this
# clearance before the joint is cut out of it, so no joint vertex can
# sit inside a taxi corridor or on its edge.  PROVISIONAL 2.0 m.
APRON_TERRACE_JOINT_CLEARANCE_M = 2.0
# Corridor half-width used for the cover when no per-route width is
# known (OSM centerlines carry no apt.dat size class).  Code-C taxiway
# half width; the cover is a NO-CROSS set, so erring wide is the
# conservative direction (fewer joints, never a joint on a route).
APRON_TERRACE_CORRIDOR_HALF_WIDTH_M = 11.5
# Points each feature contributes toward each class, BEFORE the
# per-airport source-reliability scaling (spec §6).  Feature values are
# fractions in [0,1]; negative points are allowed.  Override individual
# rows with O4_PAVEMENT_SCORE_WEIGHTS='{"feature": {"CLASS": pts}}'.
PAVEMENT_SCORE_WEIGHTS: dict = {
    "name_apron":          {"APRON": 3.0},
    "name_taxi":           {"TAXI": 3.0},
    "name_service":        {"SERVICE": 3.0},
    "osm_apron":           {"APRON": 2.5},
    "osm_stand":           {"APRON": 2.0},
    "osm_taxi":            {"TAXI": 2.5},
    # MAPPED-TAXIWAY DOMINANCE (owner HECA burial report 2026-07-29):
    # the OSM aeroway layer maps this shape as taxiway MORE than as
    # apron/stand and nothing names it an apron.  Binary; carries the
    # taxiway mapping past the apron geometry priors (wide_blob +
    # enclosed_by_airside + apron_edge_bound = up to 4.5 APRON), which
    # at dense airports fire on every between-terminal shape and were
    # flipping mapped-taxiway junction fabric to APRON's 1 % all-pair
    # cap — the HECA south-terminal burial chain.
    "osm_taxi_major":      {"TAXI": 2.5},
    "spine_cover":         {"TAXI": 2.0},
    "spine_thread":        {"TAXI": 2.5},
    "truck_cover":         {"SERVICE": 1.5},
    "truck_thread":        {"SERVICE": 2.5},
    # Truck territory ON a road-width corridor is road identity (CYXY
    # #45/#46: service roads beside taxiways sit inside the spine halo;
    # spine_cover is suppressed by truck_cover on corridors and this
    # votes SERVICE in its place).
    "truck_corridor":      {"SERVICE": 2.0},
    "road_cover":          {"SERVICE": 0.5, "GROUNDSIDE": 2.0},
    "road_thread":         {"SERVICE": 2.0},
    # Owner ruling 2026-07-28: narrow (vehicle-only) + road-covered is a
    # SERVICE road even when too short to thread — the HECA 296-fragment
    # shadow bucket.  Outvotes road_cover's GROUNDSIDE 2.0 on narrow
    # shapes (2.5 + 0.5 vs 2.0), leaves wide lots alone.
    "road_narrow":         {"SERVICE": 2.5},
    "parking_cover":       {"GROUNDSIDE": 2.5},
    # Global-airports cross-reference (owner 2026-07-27): the default
    # apt.dat's naming/network, discounted by measured alignment — half
    # the primary name weights because it describes ANOTHER author's
    # layout of the same airport.
    "alt_name_apron":      {"APRON": 1.5},
    "alt_name_taxi":       {"TAXI": 1.5},
    "alt_name_service":    {"SERVICE": 1.5},
    "alt_taxi_cover":      {"TAXI": 1.0},
    "narrow_only":         {"APRON": -2.0, "TAXI": -1.0,
                            "SERVICE": 1.5, "GROUNDSIDE": 1.0},
    "wide_blob":           {"APRON": 1.5},
    "runway_connected":    {"APRON": 1.0, "TAXI": 1.0},
    "runway_disconnected": {"GROUNDSIDE": 2.0},
    "enclosed_by_airside": {"APRON": 1.0},
    "open_perimeter":      {"GROUNDSIDE": 0.5},
    "third_party_source":  {"GROUNDSIDE": 0.5},
    # Owner ruling 2026-07-28: airside never exists outside the OSM
    # aerodrome boundary.  Also a hard gate (G-BOUNDARY) past
    # PAVEMENT_SCORE_BOUNDARY_OUT_FRAC; the weight makes the fraction
    # itself evidence so a gated shape always carries a positive
    # GROUNDSIDE score.
    "outside_boundary":    {"GROUNDSIDE": 2.0},
    # BUILDING-FRONTAGE ruling (owner 2026-07-28, CYXY building4: "the
    # pavement around building4 should all be apron"): a narrow strip
    # fully flanked by other built shapes with NO road/truck evidence
    # is stand/frontage pavement that grades with its surroundings —
    # the vehicle-only narrow penalty does not apply (zeroed when this
    # fires) and the strip leans APRON.
    "pavement_frontage":   {"APRON": 1.5},
    # Set by the enclave re-verdict (G-ENCLAVE): pavement topologically
    # locked inside airside defaults toward the apron law — it grades
    # with what surrounds it.
    "airside_enclave":     {"APRON": 1.5},
    # STANDING FREE-ROAD LAW (owner, canonical text in
    # groundside.free_road_subsegments; scorer restatement 2026-07-28:
    # "any portion of a defined service road running along the edge
    # of, or through an apron, becomes apron").  Fraction of the
    # shape's boundary shared with apron pavement; also gates SERVICE
    # off road corridors past PAVEMENT_SCORE_APRON_EDGE_FRAC.
    "apron_edge_bound":    {"APRON": 2.0},
    # Owner ruling 2026-07-28 (SPJC #182): "apron should always abut
    # the airside side of buildings" — a shape sharing a building edge
    # while aircraft-side votes and gates APRON.
    "building_abut":       {"APRON": 1.5},
    # LATERAL-CONTIGUITY ruling 2026-08-02, classification corollary:
    # road-width pavement sharing a SUBSTANTIAL edge with the
    # service-road network is a service road, never a landside lot.
    # 2.0 is calibrated against the GROUNDSIDE case it must answer: a
    # runway-disconnected road-covered corridor scores GROUNDSIDE 4.0
    # (``road_cover`` 2.0 + ``runway_disconnected`` 2.0) — the two
    # reasons the HECA 41-shape class was demoted — while SERVICE holds
    # ``road_cover`` 0.5 + ``road_narrow`` 2.5.  The feature is only
    # ever non-zero under ``SCORER_SERVICE_ADJ``.
    "service_adj":         {"SERVICE": 2.0},
    "unpaved_cover":       {},          # logged only; tune from shadows
}
_ps_weights_env = _os.environ.get("O4_PAVEMENT_SCORE_WEIGHTS")
if _ps_weights_env:
    import json as _json
    try:
        PAVEMENT_SCORE_WEIGHTS.update(_json.loads(_ps_weights_env))
    except (ValueError, TypeError):
        pass

# APRON↔TAXI GRADE BLEND (user 2026-06-25).  A taxi route runs THROUGH aprons, so
# the apron cannot be a flat 1 % everywhere: as it approaches a taxi centerline it
# must blend toward that route's (steeper) per-letter cap to make the transition.
# The blend is ANISOTROPIC — only the ALONG-route component of an apron edge earns
# the looser cap (the apron still grades 1 % PERPENDICULAR, from its edges to the
# spine); it decays to APRON_MAX_GRADE past APRON_TAXI_TRANSITION_M from the
# route.  Lives in the shared grade_graph so the solver grades to it AND the
# validator accepts it (one graph).  O4_APRON_TAXI_BLEND=0 reverts to flat 1 %.
APRON_TAXI_BLEND = _os.environ.get("O4_APRON_TAXI_BLEND", "1") == "1"
# 40 m (user 2026-06-30): a route CENTERLINE is offset from the apron edge by the
# taxiway half-width plus the wide-junction pavement it runs through, so a taxi
# route arcing past an apron corner sits ~36 m from the apron edge even though the
# pavement is adjacent — the apron edge must still reach it to decompose against
# the arc (and blend to its cap) rather than fall back to the flat apron 1 %.
APRON_TAXI_TRANSITION_M = float(_os.environ.get("O4_APRON_TAXI_TRANSITION_M", "40"))

# ANISOTROPIC WITHIN-SHAPE EDGES (docs/anisotropic_edge_handling_plan.md).  When
# ON, a spine / junction-body / apron-blend pair's grade budget is the anisotropic
# cL·Δs∥ + cT·Δs⊥ decomposed against the pair's whole chained ROUTE (Δs∥ = spine
# arc) instead of the isotropic cap·(chord).  This credits a climbing CURVE its
# full arc length so it stops being false-flagged at junctions.  DEFAULT-ON (user
# 2026-06-30): net fewer within-shape violations + fewer >8% cliffs on every
# fixture (CYXY 319→268, SPJC 502→418, SPLP 146→133, HECA 8031→7483 body viols;
# cliffs 28→24/20→18/8→8/229→215) and 0 fundamental in the feasibility audit; a
# few residual solver-miss cliffs remain (NOT infeasibilities) — tracked as
# solver-quality follow-ups.  O4_ANISO_EDGES=0 reverts to the isotropic cap·dist
# law, byte-identical to the pre-feature build.
ANISO_EDGES = _os.environ.get("O4_ANISO_EDGES", "1") == "1"


# JUNCTION MESH CONSTRAINTS (user 2026-06-30).  A JUNCTION is taxi-centerline
# fill: aircraft travel ALONG the spine through it, so the only grade paths that
# physically exist are the spine (longitudinal) and the triangle-mesh EDGES X-Plane
# facets (the local surface, incl. cross-slope).  A body CHORD between two
# non-adjacent junction vertices is not a path anything traverses, and mesh-edge
# compliance already implies straight-chord compliance — so the ~O(n²) chord
# constraints are phantom: they over-report (they were the bulk of the within-shape
# count and ballooned when a rect became junction fill) AND over-constrain the solve.
# When ON, junction / service_junction shapes emit only spine + mesh-edge (+ ring-
# adjacent) constraints; the chords are dropped.  APRONS are UNCHANGED — their
# visibility-geodesic graph (stand/building → spine) is a deliberate user-ruled
# flatness model that catches AGGREGATE slope a short mesh edge misses (a steadily-
# sloping apron: each 12 m edge < 1 % but the 100 m direct chord > 1 %).  The
# solver + validator + grade test read this together (LOCKSTEP).  DEFAULT-ON
# (user 2026-06-30, for the HECA smooth-climbing-turn visual test): re-baselined
# HECA within 6950→4351 (junction −64%), CYXY 233→89 (junction −80%), aprons
# unchanged, solve −37%/−25%; every remaining violation is real (mesh miss / apron
# geodesic / runway-join).  O4_JUNCTION_MESH_CONSTRAINTS=0 reverts byte-identically.
JUNCTION_MESH_CONSTRAINTS = (
    _os.environ.get("O4_JUNCTION_MESH_CONSTRAINTS", "1") == "1")


# ── RUNWAY CUT-BACK VERTICES = DEM (owner ruling 2026-07-25) ─────────────
#   "every node along the tile seam cutback MUST be exactly at DEM ...
#    definitely including the runway."
#
# The last exemption falls.  ``RUNWAY_SEAM_DEM_PIN`` (above) routed a cut
# runway piece's vertices through the REDISTRIBUTED FAA PROFILE instead of
# the DEM, because on 2026-07-03 the raw per-vertex pin was measured to
# carve a 4.2 m V-notch into SPLP's RW02/20: the seam crosses at 18 deg, the
# cut-back edge's two band-edge corners span 141 m of station, and their DEM
# values (55.5 / 59.7 m — read as a ravine wall) implied 2.98 %, twice the
# 1.5 % cap.
#
# THAT MEASUREMENT NO LONGER REPRODUCES.  Re-measured 2026-07-25 at the same
# four cut-back corners, station separation 140.86 m (matching the original
# report's "141 m", so the geometry is the same): worst corner span 2.03 m =
# 1.44 %, INSIDE the cap — and the pre-2026-07-25 nearest-neighbour sampler
# reads the same 1.44 %.  The ravine wall was never in the terrain; it was an
# artifact of the DEM STATE of that day (pre-densification working grid,
# pre-honest-resolution smoothing radius, pre-bilinear inset bake).  With the
# working grid harmonized across the seam and the query reading the surface
# the mesher renders (``O4_DEM_QUERY_BAKED``), both tiles read the identical
# value at every cut-back corner, so the pin is now cross-tile exact.
#
# With the gate ON a cut runway piece takes ``_terrain_pin_slice_nodes`` —
# the same per-vertex DEM pin every other role already takes — and the
# solver stops exempting runway-owned seam buckets from the DEM re-sample.
# ``_pin_runway_piece_to_profile`` remains as the gated fallback and is
# still used whenever the DEM pin cannot value a vertex.
# ``O4_RUNWAY_SEAM_VERTEX_DEM_PIN=0`` restores the profile-authority path
# byte-identically.
#
# ★ DEFAULT **ON** since 2026-07-25 (owner ruling above, blocker cleared).
# The RUNWAY half verified at the flip: SPLP RW02/20's cut-back edge on
# -13/-078 reads 55.80 / 55.29 / 55.03 / 54.78 / 54.27 m — a smooth 1.53 m
# ramp over the edge (~1.09 % of station, inside the 1.5 % cap), no V-notch,
# and cross-tile exact.
#
# HISTORY (kept: it names the defect this pin exposed).  The first flip
# attempt was reverted because the ADJACENT-GROUND bands flanking the runway
# emitted 4.4 m spikes ~270 m NORTH of the seam crossing (SPLP -13/-078:
# band vertices at 55.10 / 54.60 m between neighbours at 59.0 m), failing
# ``tests/test_tile_cut_parity.py::
# test_cross_tile_cut_edge_elevations_consistent`` at 4.55 m.  ROOT CAUSE
# (found 2026-07-25, NOT in this pin): the band's zone nodes are encoded to
# their frozen-nearest host pavement ring vertex, and
# ``adjacent_ground``'s seam-prolongation host repair re-homed a station on
# a PROLONGED frontage onto the cut-back CORNER — hundreds of metres away in
# station — so the corner's altitude anchored the whole prolonged band.  The
# profile path merely MASKED it (the corner's profile altitude sat near the
# band's own level); the wrong source was there either way, and with the pin
# OFF the same fix moves 21 SPLP band vertices by up to 2.20 m.  Fixed by
# ``config.ADJACENT_GROUND_PROLONG_HOST_REF`` (value sourcing only); parity
# with this pin ON is now worst 2.15 m of the 2.5 m tolerance.
RUNWAY_SEAM_VERTEX_DEM_PIN = _os.environ.get(
    "O4_RUNWAY_SEAM_VERTEX_DEM_PIN", "1") == "1"

# Convex hull is the shipped footprint ring (user 2026-07-08, ruling R3:
# measure the pad interaction before paying for fidelity).  The union of
# the projected solid triangles is faithful for L-shaped terminals but
# needs a simplify tolerance and a hole policy.  OFF restores the hull.
DSF_OBJECT_FOOTPRINT_UNION = (
    _os.environ.get("O4_DSF_OBJECT_FOOTPRINT_UNION", "0") == "1")


# HULL-FILL FLOOR on the hull-path footprint (owner defect 2026-07-27,
# HECA building188): a convex hull over a handful of SPARSE bases — an
# apron floodlight mast (2.6 × 2.6 m), a few jersey barriers and one
# stray below-grade co-baked fragment that opened the 1.5 m base band —
# minted a phantom 4,638 m² "building" pad punched into a graded apron
# (1.9 m pad↔apron step; no OSM building exists there).  A real
# building's triangulated floor/wall bases fill their own hull (ratio
# ≥ 1 is common); scattered street furniture fills ~0.02.  Below this
# floor the structure gets NO pad — same law family as
# ``DSF_OBJECT_CONNECTOR_MAX_FILL``, applied to the FINAL hull.  0
# disables.  The triangle-union path (``DSF_OBJECT_FOOTPRINT_UNION``)
# is fill-true by construction and skips the gate.
DSF_OBJECT_MIN_FOOTPRINT_FILL = float(
    _os.environ.get("O4_DSF_OBJECT_MIN_FOOTPRINT_FILL", "0.1"))

# TALL-BASE FILL FLOOR, the fill gate's sibling (same HECA defect,
# second composition): a SOLID 0.3 m sidewalk/ground plate welded to a
# 28 m floodlight mast defeats both the height gate (the mast supplies
# 37 m of vertical extent) and the base-fill gate (the plate supplies
# dense base triangles) — yet it is still street furniture on a slab,
# not a building.  The discriminator: a building's TALL member covers
# its own footprint; the weld's tall member (the mast) covers 0.15 % of
# the hull and its covering member (the plate) is 0.3 m tall.  Tall-base
# fill = Σ base-triangle area of resources whose own vertical extent ≥
# ``DSF_OBJECT_MIN_BUILDING_HEIGHT_M`` ÷ hull area; a real terminal
# reads ~1.0, the plate+mast weld ~0.002.  Kept LOW so multi-object
# compositions (a tall core with short annexes welded in) pass.  0
# disables.
# FLOOR CALIBRATION (measured HECA 2026-07-27): the plate+mast weld
# class and sparse street furniture measure < 0.002 (670 of 813 skip
# events; phantom building124 at ~0.0015); THIN-WALL terminal shells —
# material-split wall objects whose 1.5 m footing band projects as thin
# strips — measure ~0.002-0.01 and are REAL buildings that need their
# pads.  The floor sits between the two populations; raising it toward
# 0.05 culled ~140 thin-wall shells (buildings 498 -> 90) and must not
# happen silently.
DSF_OBJECT_MIN_TALL_BASE_FILL = float(
    _os.environ.get("O4_DSF_OBJECT_MIN_TALL_BASE_FILL", "0.002"))
# What counts as a TALL member for the tall-base fill above.  Its own
# constant on purpose: A11's ``DSF_OBJECT_MIN_BUILDING_HEIGHT_M`` is a
# separately owned gate (tests and users legitimately zero it), and the
# tall-base discriminator must not silently degrade to "everything is
# tall" when they do.
DSF_OBJECT_TALL_MEMBER_MIN_EXTENT_M = float(
    _os.environ.get("O4_DSF_OBJECT_TALL_MEMBER_MIN_EXTENT_M", "2.5"))

# ── BUILDING EVIDENCE (R18-2, owner ruling 2026-08-11b) ─────────────
# A DSF-object footprint ring may seed a building pad ONLY with BUILDING
# EVIDENCE — never on solid reach alone.  Two evidence sources, OR-ed:
#
#   (a) an intersecting OSM building / terminal / hangar footprint
#       (the pipeline half — ``_collect_dsf_object_building_footprints``
#       is the only place an OSM polygon exists);
#   (b) a VERTICAL-STRUCTURE test on the object's own solid geometry
#       (the reader half — ``object_footprints.structure_ring``), plus
#       the name-vouching the hull-fill floor already extends.
#
# The defect it closes (HECA Tai Models, measured 2026-08-11): four flat
# pads 11-18 m BELOW their own ground (building172 −10171, 14,672 m² at
# 86.71 m over 104.7 m DEM; 176 −10174; 177 −10175; 186 −10184) whose
# footprints are pack OBJECT rings — apron slabs, jersey barriers, fuel
# trucks and buses — with ZERO OSM buildings under them.  Nothing in the
# admission chain asked whether a BUILDING was there: 25 m solid reach
# admitted them, the 2 m gap bridge and 110 m outline fill in
# ``terminals.py`` fused them, and ``PAD_HOST_PAVEMENT_LEVEL``
# (untouched — correct for real pads) dropped them to the host apron
# median.
DSF_OBJECT_BUILDING_EVIDENCE = (
    _os.environ.get("O4_DSF_OBJECT_BUILDING_EVIDENCE", "1") == "1")

# ── SCOPED NAME-VOUCHING FOR THE TWO HULL FLOORS (r18b, PARKED OFF) ──
# The floors in ``object_footprints.structure_ring`` yield to a resource
# that NAMES itself a building.  Two predicates exist for that:
#
#   OFF (default, shipped): the WIDE path-anywhere match — "hangar" /
#       "term_building" / "/terminal" anywhere in the resource path.
#       HECA's Tai Models pack files its whole airport (apron slabs,
#       jersey barriers, jet-blast fences) under ``Airport/Hangar_Tower/``
#       and ``Airport/Hangar/``, so 667 of its 817 rings vouch on a
#       DIRECTORY name and BOTH floors are disabled across the pack —
#       the deeper cause of the phantom pads (building176's seed ring
#       measures hull fill 0.00036 against the 0.1 floor and is kept).
#   ON: ``object_footprints.evidence_name_vouches`` — basename, or a
#       stock-library virtual path (``lib/airport/…/hangars/…``, the CYXY
#       2026-07-28 case).  ONE predicate with the R18-2 evidence gate.
#
# WHY IT IS PARKED OFF (r18b STOP, 2026-08-12).  ON is measured CORRECT
# on population (HECA 817 → 210 rings, 215 → 73 building pads) and makes
# the HECA build REFUSE ``assert_no_final_band_inversion``: 680 of 4,792
# band-covered nodes, worst pair 05C/23C 110.6100 (law 110.6131) against
# 05L/23R 61.2800 (law 60.9778) — a 49.6353 m law-line spread over a
# 47.5591 m route budget, 2.0762 m short.  A default-ON change may not
# refuse a battery airport (``lateral_spine_nodes.py:150-154``), and the
# remedy the r18b spec named (runway_redistribute's relax-don't-drop) is
# measured INERT for it: every refused flex bin reports "relax allowed
# 0.000 m", 05C/23C's flex is fully converged (drained 126.41 m,
# residual 0.00 m) and 40 flex rounds instead of 12 leave its binding
# anchor at 110.6100 unchanged while the inversion grows (680 → 752
# nodes, worst 1.7709 → 2.0009 m).  So the substitution parks here with
# its STOP report instead of landing default-ON.
DSF_OBJECT_NAME_VOUCH_SCOPED = (
    _os.environ.get("O4_DSF_OBJECT_NAME_VOUCH_SCOPED", "0") == "1")

# What makes a member resource BUILDING-TALL for the vertical test: its
# OWN above-grade vertical extent (the A11 clamp applied per member — a
# 3.9 m drainage pit and a 3.9 m wall are not the same evidence).
#
# 6.0 m IS MEASURED, not chosen (HECA Tai Models, 2026-08-11,
# tools/object_pad_evidence_report.py over the pack's 817 emitted rings
# / 10,746 structures).  The per-member above-grade extents separate
# into a ground-furniture class and a building class with a real gap:
#
#   3.00 m  the barrier / strip class (metal_strip_2.obj and siblings,
#           an exact manufactured height repeated across the field)
#   4.53 m  tallest slab/vehicle-class member measured
#   5.87 m  jet_Blash_02.obj x60 — the JET BLAST DEFLECTORS, the tallest
#           non-building structure on the field
#   ────────────────── the gap ──────────────────
#   6.09 m  Private_hall/palm.obj, 6.10 m interior_glass.obj — building
#           interior members
#   7-113 m every real terminal shell
#
# The four phantom pads' rings top out at 2.85-5.36 m; every real
# terminal shell reaches 6.1 m or more.  Raise it and single-storey
# buildings start falling through to the OSM half; lower it and the
# jet-blast fences vouch themselves.  0 disables the height test.
DSF_OBJECT_EVIDENCE_MIN_HEIGHT_M = float(
    _os.environ.get("O4_DSF_OBJECT_EVIDENCE_MIN_HEIGHT_M", "6.0"))

# How much of the structure's own footprint hull those building-tall
# members must cover.  ARMED AT 0 (= no coverage floor) BY MEASUREMENT,
# and the measurement is the point: a material-split pack authors one
# terminal as a stack of per-material thin wall/strip objects, so its
# TALL members cover 0.000-0.02 of the fused hull — the SAME range as
# the phantom slab class (HECA 2026-08-11: a 22,743 m² ring with a
# 14.98 m member measures 0.0020, a 31,184 m² ring with a 10.81 m
# member 0.0004, while the phantom 61,481 m² ring measures 0.0000).
# Any floor that catches the phantoms deletes the real terminals; the
# HEIGHT does the separation alone.  The coverage-shaped defence is
# already carried, upstream and as a refusal, by
# ``DSF_OBJECT_MIN_TALL_BASE_FILL`` (the plate+mast weld class — 188
# HECA structures refused there before this gate is reached).
# A pack that needs the floor arms it here; it stays a floor on the
# EVIDENCE, never a refusal — a structure below it falls through to
# evidence source (a) and needs an OSM building under it.
DSF_OBJECT_EVIDENCE_MIN_COVERAGE = float(
    _os.environ.get("O4_DSF_OBJECT_EVIDENCE_MIN_COVERAGE", "0.0"))

# (20260708) DSF OBJECT RE-ANCHOR (user 2026-07-08, rulings R1 + R2):
# post-mesh, rewrite the ``y`` column of each structure's vertices by
# ``ground_under(structure) - ground_under(anchor of its own object)`` so
# every structure sits on its own terrain (the offset is per
# (structure, object) pair — spec section 2.4).  Writes IN PLACE into the
# scenery pack, keeping ``<name>.anchor_bak`` originals; geometry is
# always re-read from the backup, so the operation is byte-idempotent and
# cannot stack.  Re-runs after every mesh build (the offsets encode one
# specific built mesh).  Corrected packs MUST NOT be redistributed.
# DEFAULT ON after the three-pack verification (2026-07-08);
# O4_DSF_OBJECT_REANCHOR=0 leaves every pack byte-identical.
DSF_OBJECT_REANCHOR = _os.environ.get("O4_DSF_OBJECT_REANCHOR", "1") == "1"

# Phase 2 worklist pack scan (driver): a scenery pack qualifies for an
# airport when its tile DSF places at least one ``.obj`` OBJECT within
# the airport's CIFP-threshold bounding box expanded by this margin.
# Object discovery is independent of the apt.dat geometry contest (field
# case LSGL 2026-07-23: the custom pack lost the apt.dat contest to
# Global Airports and its objects were never re-seated).  Thresholds
# bound only the runway ends, so the margin must reach the terminal /
# apron clusters where custom objects actually stand; a too-large value
# merely queues a neighbouring airport's pack, which costs one redundant
# (tile-wide-deduped, pack-wide anyway) rebake pass, never correctness.
DSF_OBJECT_WORKLIST_BBOX_MARGIN_M = float(
    _os.environ.get("O4_DSF_OBJECT_WORKLIST_BBOX_MARGIN_M", "3000"))

# Objects containing ``ANIM_begin``: a per-structure offset applied
# inside an animation block can break its rotation pivot.  ON (default,
# owner 2026-07-24) gives each animation block the single offset of the
# structure containing its geometry; a block whose vertices span
# structures with differing offsets still refuses the object (I-11).
# OFF refuses (and reports) every object containing ``ANIM_begin``.
DSF_OBJECT_ALLOW_ANIM = (
    _os.environ.get("O4_DSF_OBJECT_ALLOW_ANIM", "1") == "1")

# Detector floor.  A compact, correctly anchored object has a solid reach
# of a few metres; 57 of KCLT's 334 definitions exceed 25 m.
DSF_OBJECT_MIN_REACH_M = float(
    _os.environ.get("O4_DSF_OBJECT_MIN_REACH_M", "25"))

# Contact tolerance for the structure partition AND the pooling margin
# (amendment A10): two parts whose surfaces come within this distance are
# one structure.  This is a modelling tolerance — "how large a gap did
# the modeller leave between a wall and its roof" — not a
# building-separation heuristic.  Workstream W2's audit showed the count
# IS epsilon-sensitive under the narrow phase (KCLT: 0.02 m -> 890
# structures, 0.25 m -> 220, 1.0 m -> 175); 0.25 m is the knee of that
# curve, with zero hard tears throughout.
DSF_OBJECT_CONTACT_EPSILON_M = float(
    _os.environ.get("O4_DSF_OBJECT_CONTACT_EPSILON_M", "0.25"))

# (amendment A11, from the HECA Tai Models pack) A building has walls; a
# ground plate, sign or decal does not.  A structure whose vertical
# extent is below this contributes NO Phase-1 building pad (Phase 2
# still y-bakes it — a mis-elevated ground plate is exactly a float/sink
# artifact).  HECA's ``heca_ground_polygon.obj`` spans 2.1 km and must
# never become a 2 km flat pad.  0 disables the filter.
DSF_OBJECT_MIN_BUILDING_HEIGHT_M = float(
    _os.environ.get("O4_DSF_OBJECT_MIN_BUILDING_HEIGHT_M", "2.5"))

# Vertices within this height of a structure's own base form its
# footprint; above it, roof overhang would inflate the pad.
DSF_OBJECT_FOOTPRINT_HEIGHT_M = float(
    _os.environ.get("O4_DSF_OBJECT_FOOTPRINT_HEIGHT_M", "1.5"))

# A structure whose lowest vertex sits above this rests on something
# else — rooftop clutter, a canopy, a jetbridge.  It contributes no
# footprint; if the contact graph left it unattached, it inherits the
# offset of the ground-touching structure supporting it.
DSF_OBJECT_ELEVATED_BASE_M = float(
    _os.environ.get("O4_DSF_OBJECT_ELEVATED_BASE_M", "0.5"))

# Skip-and-report a footprint larger than this rather than laying a flat
# pad across half an airfield.  KCLT's terminal complex is 112,230 square
# metres — spec section 2.3.  0 disables the cap.
#
# BACKSTOP DEFAULT 100,000 m² (defect 2026-07-17, UK payware co-baked
# airports): the connector pre-filter and the structure span gate stop
# fences/roads/slabs from chaining real buildings into one field-spanning
# mega-pad, but this area cap is the final net that keeps any residual
# giant hull out of the building pool (its hull would otherwise CANNIBALISE
# the real building pads it overlaps — EGGW dropped from 39 real DSF
# buildings to 10 as two mega-hulls swallowed them).  100,000 keeps EGGW's
# legitimate largest concourse (measured well under this — see the defect
# probe) with generous margin while dropping the airport-sized hulls.
DSF_OBJECT_MAX_FOOTPRINT_AREA_M2 = float(
    _os.environ.get("O4_DSF_OBJECT_MAX_FOOTPRINT_AREA_M2", "100000"))

# ── CONNECTOR pre-filter (defect 2026-07-17, UK payware co-baked airports) ──
# A scenery pack that bakes a whole airport as many ``.obj`` files sharing
# one anchor includes CONNECTOR meshes — perimeter fences, road/rail
# networks, whole-complex ground slabs — whose base geometry touches
# (within DSF_OBJECT_CONTACT_EPSILON_M) every real building.  Left in the
# pool they chain all the buildings into one connected structure whose
# convex hull fills the field, burying the real buildings and the
# below-grade tunnels (EGGW building1 = 2,814,841 m²; EGLL T5 = 537,939 m²;
# EGLL's Airport/Tunnel/8.obj + 8a.obj were pooled into the T2_3 pad).
# A resource is a CONNECTOR — excluded from building pooling/partitioning
# BEFORE weld/contact so it cannot chain components — only when BOTH its
# footprint span (max bbox side of its solid geometry) exceeds
# DSF_OBJECT_CONNECTOR_SPAN_M AND its hull-fill ratio (horizontal
# solid-triangle area ÷ convex-hull area) is below DSF_OBJECT_CONNECTOR_MAX_FILL.
# A large but FILLED footprint (a real mega-terminal) fails the fill test
# and is kept.  See ``object_anchor.is_connector_resource``.  The 300 m
# span floor sits far above any single building or the ~50 m KBNA gantry
# (the multi-foot re-anchor's motivating structure), which must never be
# caught.  Lower the span at your own risk — nothing below ~150 m without
# an owner ruling.
#
# DEFAULT OFF (defect 2026-07-17, verification finding — owner ruling
# pending): a PER-OBJECT span+fill test cannot separate a true bridging
# connector from a co-baked building part.  UK payware packs (EGGW/EGLL)
# bake the whole airport as many texture-page ``.obj`` files that each
# span the field with near-zero horizontal fill (walls are vertical, so
# their footprint projection is ~0), so the pre-filter excludes the real
# building geometry: EGGW dropped from 39 → 6 DSF buildings, EGLL 216 →
# 128, both with the pre-filter on.  The STRUCTURE span gate
# (DSF_OBJECT_MAX_STRUCTURE_SPAN_M) is the sound per-STRUCTURE equivalent
# — it drops the field-spanning CHAINED structure regardless of which
# object bridged it, leaving the real buildings (separate components)
# intact — and with the area backstop it meets the whole acceptance on
# its own.  Set O4_DSF_OBJECT_CONNECTOR_PREFILTER=1 to evaluate the
# per-object pre-filter.
DSF_OBJECT_CONNECTOR_PREFILTER = (
    _os.environ.get("O4_DSF_OBJECT_CONNECTOR_PREFILTER", "0") == "1")
DSF_OBJECT_CONNECTOR_SPAN_M = float(
    _os.environ.get("O4_DSF_OBJECT_CONNECTOR_SPAN_M", "300"))
DSF_OBJECT_CONNECTOR_MAX_FILL = float(
    _os.environ.get("O4_DSF_OBJECT_CONNECTOR_MAX_FILL", "0.20"))

# ── Structure span gate (same defect) ──  A partitioned structure whose
# footprint-ring span (max bbox side) exceeds this is not a building-pad
# seed — skipped-and-reported through the same path as the area cap.  0
# disables it (the ``MAX_``-cap convention shared with the area backstop).
#
# DEFAULT OFF (0) (defect 2026-07-17, verification finding — owner ruling
# pending): at 500 m this gate ALSO removes a real terminal whose convex
# hull is inflated past the threshold — SPJC's ``terminal.obj`` +
# ``terminal_banner.obj`` span 560 m (the banner sign sits far from the
# terminal), so a 500 m gate dropped the terminal pad and opened 15 grade
# steps at SPJC (a clean airport otherwise).  The AREA BACKSTOP alone
# removes every airport-sized mega hull (all ≫ 100,000 m²: EGGW 2.0 M /
# 1.5 M, EGLL 537 k / 368 k / 355 k, HECA 1.9 M, SPJC LIMANUEVA 371 k) and
# keeps every real terminal, so it meets the whole acceptance on its own
# and leaves SPJC's grades at zero.  The span gate only helps against a
# residual SUB-backstop long/thin field-spanner (HECA has a 45,803 m² /
# 601 m one) — but it cannot tell that from a real 560 m terminal by span
# alone.  Set O4_DSF_OBJECT_MAX_STRUCTURE_SPAN_M=500 (or higher, to clear
# real terminals) to evaluate it.
DSF_OBJECT_MAX_STRUCTURE_SPAN_M = float(
    _os.environ.get("O4_DSF_OBJECT_MAX_STRUCTURE_SPAN_M", "0"))

# The cut tolerance T (spec section 3.3).  A ground-to-ground contact
# edge is CUT when the two ends' seat targets — ``ground_under(part) −
# base_y(part)``, the y = 0 elevation that lands each end exactly on the
# mesh — differ by more than this.  Measured on HECA structure 0's 1,634
# ground-to-ground contacts: |Δseat| p50 0.006 / p90 0.258 / p99 1.60 /
# max 4.13 m.  T = 0.05 cuts 38 % of edges (shredding the structure);
# T = 0.5 cuts 3.6 % — exactly the genuine relief transitions, well
# above the modelling-noise shoulder and well below the zone steps.  It
# is also one stair riser plus margin, the scale a seam at a facade base
# reads as deliberate.  0 disables clustering (same as the gate off).
# Guard (spec section 3.3): T must exceed the contact epsilon — a
# tolerance below the modelling gap it partitions across would be
# self-inconsistent.
DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M = float(
    _os.environ.get("O4_DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M", "0.5"))
assert (
    DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M == 0.0
    or DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M > DSF_OBJECT_CONTACT_EPSILON_M
), (
    "DSF_OBJECT_CLUSTER_SEAT_TOLERANCE_M must exceed "
    "DSF_OBJECT_CONTACT_EPSILON_M (spec section 3.3 guard)"
)

# DEFECT A, MEASURED AND NOT LANDED (2026-07-26).  The limit above is a
# max-min statistic that pre-empts the amendment-A3 arithmetic: a
# structure whose A19 median seat would be a large A3 improvement is
# refused unheard (HECA structure 0: authored ground-part residuals
# median 3.089 m against 0.450 m at the median seat, over 1,821 parts).
# A "robust seat gate" — put every over-span structure to the A3 test
# and bake it when the median seat strictly improves the MEAN residual —
# was implemented and dry-run, and it FAILED its EGGW stop condition:
# all three UK2000 over-span components bake under it, including the
# 662,669 m2 / 9.39 m-span mega component the owner verified in-sim must
# skip, which the mean test accepts on a 0.025 m margin (2.0167 ->
# 1.9919 m) while its residual MEDIAN gets worse (1.854 -> 2.017 m) and
# its worst part goes 5.33 -> 5.78 m.  Any future version of this fix
# needs a test the EGGW components fail — a median/quantile criterion,
# a worst-part cap, or per-cluster seating
# (docs/specs/per-cluster-object-seating-spec.md) — not the A3 mean.

# SPINE-FIRST service-road grading (USER RULING 2026-07-07, part 30m): the
# truck-route SPINE is graded at the road cap with DEM-follow as a SOFT seed
# sampled at spine stations; the EDGES follow the spine (cross-section
# derived, SERVICE_ROAD_MAX_TRANSVERSE cap), ends welded at mouths as before.
# Three coordinated touch points read this gate: (1) ``service_road`` joins
# ``grade_graph.SOFT_VISIBILITY_ROLES`` so the road gets within-shape LAW
# edges on both readers (solver graph + validator — previously ZERO edges:
# not soft, not a junction_rules sloping rect); (2) service centerlines
# insert lateral cross-section vertices on road/service-junction rings
# (``lateral_spine_nodes.insert_service_lateral_nodes``) so the law binds at
# station spacing, not just at ring corners 70-100 m apart; (3) the
# DEM-follow seed (``route_profile/anchors.apply_service_road_dem_follow``)
# is computed per spine STATION and shared by the whole cross-section
# instead of per-vertex (per-vertex let a road's two long edges bind to
# different anchor regimes — the CYXY 2.49 m cross-road tear at
# 60.7092306,-135.0738928).  Seeds are SOFT: the law edges are the
# authority and the solve remains the sole writer.  ``O4_SVC_SPINE_FIRST=0``
# restores the previous behaviour byte-identically.
SVC_SPINE_FIRST = _os.environ.get("O4_SVC_SPINE_FIRST", "1") == "1"
# (s80) ROAD-FRONTAGE GRADE LAW — a within-shape pair (apron/junction)
# whose BOTH endpoints sit within this of a service-road polygon is
# governed by the ROAD's 5 % law, not the shape's 1.5 %: the carve
# welds its corners into the host ring, so the strip alongside the
# road is physically part of the road's descent (CYXY road #30: the
# apron-ring frontage edge read the road's 2.5 % drop as a 3.13 %
# apron violation while every surface obeyed its own law; the squeeze
# is hard-anchored — runway contact 12 m below — so no legal apron
# value exists).  Mirrors the per-axis junction model: the road law
# rides ALONG the carve; pairs reaching away from it stay strict.
# VALIDATOR-ONLY (tools/check_grade._check_within_shape): the solver
# keeps fighting at the strict cap (status quo) — relaxing its edge
# caps too let road-welded rims sag with the road and broke 1.5 %
# pairs against strict nodes just OUTSIDE the zone (HECA apron #258
# grew a 3 m pit, pairs 5-8 %; measured s80) — the in-zone/out-zone
# transition needs a taper before the solver may use this law.
ROAD_FRONTAGE_TOL_M = 3.0


# Gap-fill + drainage spine: the authoritative gate + constants live in
# the "GAP-FILL + DRAINAGE SPINE" block further down (search
# GAP_FILL_SPINE_ENABLED).  A duplicate definition block that lived here
# (with a stale GAP_FILL_MAX_WIDTH_M = 160.0 the later block overrode at
# 175.0) was removed 2026-07-11 — one definition only.

# Object-derived BRIDGE terrain feature (feature B of
# docs/object_terrain_features_spec.md).  DEFAULT ON (owner confirmation
# 2026-07-23; the historic DEFAULT-OFF-until-W-V-audits note below is
# retained for provenance).  With the gate OFF no classifier runs and
# every legacy bridge/underpass path is byte-identical to the
# pre-feature build.
#   Historic gating note: the classifier assembler, the
#   classifier-driven replacement of the ``_scenery_has_bridge_objects``
#   name-grep, and the object-sourced depressed-road corridor stayed
#   dormant until the three-pack audits (KBNA / EDDF / KMCO, workstream
#   W-V) were green (project lockstep discipline, spec section 4).
# KNOWN ISSUE 2026-07-23: with either object-terrain gate on, the
# ruling-R4 exclusion set over-consumes (265/266 LSGG structures) and
# starves the Phase 2 y-bake — tracked for a classifier-breadth fix;
# the gate default is NOT the bug.
OBJECT_BRIDGE_TERRAIN = (
    _os.environ.get("O4_OBJECT_BRIDGE_TERRAIN", "1") == "1")


# ── A DECAL IS NOT A SOLID (spec docs/specs/
# tunnel-trench-law-and-basin-floor-spec.md §2) ─────────────────────
#
# §2.1 — MINIMUM SOLID PART THICKNESS (m).  A pooled part contributes to
# the facility's FLOOR WITNESS (``_StructureFrame.solid_floor_witness_y_m``,
# the "deepest solid" the basin floor law keys on) only if it has vertical
# extent of its own: a part whose authored bbox height (max_y − min_y) is
# below this is a GROUND DECAL, not a structure floor, and is excluded
# from the witness minimum.  It stays in the pool for every other purpose
# (ground contact, triangle passes, footprints) — the exclusion is the
# floor witness only.
#
# MEASURED: LEMD's two ``AESlite-LEMD-VOR-15-T4S-*.obj`` VOR ground
# decals are 4-vertex FLAT quads (bbox height 0.0) authored at
# y = −48.244 with OBJECT_AGL −1.756, i.e. −50.0 effective.  Pooled with
# the real airport objects by the 2.0 m chain join, they set the whole
# facility's floor witness and dug LEMD's basin to 545.52 m — 51.5 m
# below its own rim, against a body depth of 7.02 m.  0.3 m is an order
# of magnitude below any modelled shell wall and an order of magnitude
# above a flat quad's exact 0.0.
MIN_SOLID_PART_THICKNESS_M = 0.3

# BASIN POOL SCOPING (2026-08-25, LEMD pooling docket).  DEFAULT ON.
#
# The SAME "a decal is not a solid" notion as §2.1 above, applied one
# step earlier: a part with no vertical extent cannot SEED an open-pit
# component either, so it contributes neither footprint nor chain
# propagation to a basin.  §2.1 made the pool's FLOOR immune to its
# worst member and §2.3 deliberately left pooling itself for a later
# docket — this is that docket.
#
# MEASURED (LEMD, ``_open_pit_components``): the five
# ``AESlite-LEMD-VOR-*.obj`` decals are each a SINGLE 4-vertex quad
# 1.4–1.6 km on a side (1.98–2.62 million m²) authored at exactly
# y = −50.0 (bbox height 0.000).  They qualify as pit seeds under
# PIT_SEED_MIN_DEPTH_M/PIT_SEED_MAX_ABOVE_GRADE_Y_M, and because a seed
# contributes its FULL footprint the emitted basin became 2,078,883 m²
# spanning 1.4 km — with the real member, the 11,705 m²
# ``LEMD_OBJ-Ground-FSX-LEMD36.obj`` tower cutout, and a second
# 0-thickness quad 300 m away that could only have joined through them.
# Excluding the decals from SEEDING confines the basin to 12,251 m² at
# 40.4910641,−3.5700533 … 40.4922537,−3.5681585 — inside the owner's
# JOSM bbox for the real sunken tower cutout — at an UNCHANGED floor.
#
# SCOPE IS THE SEED SET, NOT THE FRAME (measured, do not widen): thin
# parts stay in the structure frame, because
# ``_agl_tunnel_seed_resources`` judges its above-grade cap on the WHOLE
# structure (owner ruling 2026-07-31) — dropping them from the frame
# re-seeded OTHH ``Bridge_04`` as a tunnel, the exact defect that ruling
# closed.  Nor does this touch ``_below_grade_drivable_components``.
#
# With O4_BASIN_POOL_SCOPING=0 the seed set is the pre-fix one and the
# emitted patch is byte-identical.
BASIN_POOL_SCOPING = (
    _os.environ.get("O4_BASIN_POOL_SCOPING", "1") == "1")

# BASIN REGION FOOTPRINT (2026-08-26, LEMD T4S basin rulings; spec
# ``docs/specs/basin-region-footprint-spec.md`` §2.1/§2.2/§2.4).
# DEFAULT ON.
#
# THE CUT SHAPE IS DERIVED FROM THE OBJECTS THEMSELVES, REGION-LEVEL
# (owner 2026-08-26).  The pool/structure partition is the wrong unit
# for a basin FOOTPRINT: LEMD's T4S family is 358 objects on ONE
# placement anchor, the mega-pool classifies FLAT_CONFIRMED, and only
# the single fully-buried ``LEMD_OBJ-Ground-FSX-LEMD36.obj`` escapes as
# BOWL_UNDER_DECK — so the basin record's footprint was that one member
# (12,434 m², 44.9 % of the pack's own authored 27,612 m² pit ring) and
# the below-grade walls of LEMD37/85/03 (−7.09/−7.03/−6.75) and
# Terminal4sBlue-LEMD35 (−5.86) were invisible inside the mega-structure.
#
# With this ON, ``object_terrain_features.below_grade_regions`` derives
# the below-grade REGIONS from the placement population directly (every
# solid triangle CLIPPED to its portion below −TRENCH_SPINE_MIN_DEPTH_M,
# decal components excluded by MIN_SOLID_PART_THICKNESS_M, closed at
# AT_GRADE_FOOTPRINT_CLOSE_M, regions under
# TRENCH_SPINE_MIN_FOOTPRINT_AREA_M2 dropped) and
# ``object_terrain_assembly.basin_trench_structures`` widens each basin
# record's footprint to (region ∪ its own footprint).  MEASURED: the
# recipe reproduces the authored T4S ring at 92.7–93.0 % IoU across
# thresholds 1.5–3.0 m (insensitive), 27.6–28.2k m².
#
# MEMBERSHIP IS NOT WIDENED (scope, do not extend): ``object_resources``,
# ``cuts_pavement``, the anchor and the depth bound are untouched — they
# drive the R4 exclusions and the rim-flush seating grouping, and a
# region matching NO record is reported, never founded as a new basin.
#
# With O4_BASIN_REGION_FOOTPRINT=0 no region is derived, no record is
# widened and the emitted patch is byte-identical (same pattern as
# BASIN_POOL_SCOPING above).
BASIN_REGION_FOOTPRINT = (
    _os.environ.get("O4_BASIN_REGION_FOOTPRINT", "1") == "1")

# BASIN REGION RAMP REACH (2026-08-28 owner sim read of 1.0.264; spec
# ``docs/specs/lemd-basin-trench-ramp-extension-spec.md``).
#
# **DEFAULT OFF — BUILT, MEASURED, AND HELD ON AN OWNER RULING.**  The
# mechanism below does exactly what it says to the REGION (LEMD's ring
# 27,857 -> 29,636 m2, both owner points inside it), and the built arm
# then shows that the region is NOT the whole lever and that widening it
# moves everything the spec said must not move.  MEASURED, LEMD arm
# `reachon` against the aed29ba4 control, both through
# tools/harness/build_airport.py (2026-08-28):
#
#   * THE ACCEPTANCE IS NOT MET.  osm_site --at the owner's poke-through
#     reads object_basin_trench 1.21 m away on the control and 5.14 m
#     away on the arm — FARTHER, not 0.00 m; the ramp-top point improves
#     11.61 m -> 2.51 m but is still outside.  The emitted floor pan is
#     not the region: it is DIFFERENCED against every earlier-born shape,
#     and in the widened corner the apron (way -10228) and the building8
#     pad eat it.  Region widening alone cannot deliver the owner's ask.
#   * THE FLOOR MOVED: 587.75 -> 588.69 m (+0.94).
#   * THE RIM MOVED: 600.51 -> 600.47 m.
#   * building8's pad STOPPED BEING FLAT: 600.51 everywhere -> [597.67,
#     600.47] (the §1.1 whole-pad seat's coverage test flips when the
#     facility footprint grows past BASIN_PAD_COVERAGE_MIN).
#   * The census total improves (2,529 -> 2,515 law-true) but the
#     population is worse where it counts: within_shape 35 -> 53 (all
#     +18 airside) and three NEW terrace_joint_route rows at worst
#     11.777 m.
#
# ...and, separately, it moves the committed GROUP SEAT.  Offline against
# the built +40-004 mesh, instrument controlled against the committed
# value:
#
#     admitted ring  27,857 m2 -> R_mesh 596.680 m   (committed: 596.682)
#     completed ring 29,636 m2 -> R_mesh 597.492 m   (+0.81 m)
#
# and R_mesh is CONTINUOUSLY sensitive to the ring, not just to this
# change: growing the ADMITTED ring by a plain 0.5 m buffer already moves
# it to 597.001, and by 2.0 m to 597.623.  ``post_mesh.
# _basin_facility_rim_sample_ring`` re-derives its sample stations from
# the ring's own perimeter, so ANY change to the body re-places all ~70
# stations and re-medians terrain that spans 589-600 m here.  The trench
# footprint and the seat datum are ONE BODY by construction (spec
# basin-region-footprint §2.2 "they cannot disagree because there is only
# one body"), so cutting the ramp and holding G at 596.682 cannot both be
# had under the current law: decoupling them would point R_mesh's band
# at terrain INSIDE our own extended plates, which is exactly what that
# band is defined not to sample.  The floor and rim move for the same
# reason — R_est is read off the same ring.
#
# SO THE FINDING IS NOT "this needs tuning", it is that the OWNER'S ASK
# NEEDS A DIFFERENT LEVER: the emitted floor pan's own DIFFERENCING (and
# the pad seat's coverage test) is what leaves the ramp uncovered, and
# the facility ring is welded to the floor value, the rim value and the
# seat datum.  That is an owner/design ruling, not an implementer's call,
# so the machinery lands with its twins and the gate OFF.  Turn it on
# with O4_BASIN_REGION_RAMP_REACH=1 to reproduce the arm.
#
# CONTROLS, both built ON and OFF through the harness and BYTE-IDENTICAL
# either way: HECA (body_sha 0a2740ab1e88) — it derives NO below-grade
# region at all, so the pass cannot reach it; SPJC (body_sha
# 255261460924) — it HAS a region and the pass runs on it, and the ring
# still grows by under 0.5 m2, which is the stronger of the two reads.
# OTHH's two regions grow 6,203 -> 6,222 and 4,332 -> 4,339 m2 (offline);
# OTHH was not built this round.
#
# THE DEFECT.  "The rim of the pit and elevation are all perfect now,
# just the terrain is poking through the ramp at 40.4923132,-3.5697896"
# (owner, LEMD T4S).  ``object_terrain_features.below_grade_regions``
# derives a region from every solid triangle CLIPPED to its portion
# below −TRENCH_SPINE_MIN_DEPTH_M — a DEPTH ADMISSION ("is this a
# trench?"), and a perfectly good one.  But a pit's own entrance RAMP
# crosses that plane on its way up, so the derived ring stops half way
# up the ramp and the mesh stands at grade over the rest of it.  The
# authored ramp then has terrain THROUGH it, which is exactly what the
# owner sees.  MEASURED at LEMD (2026-08-28): the owner's poke-through
# point lies 0.60 m outside the derived ring and the ramp's own top
# 11.00 m outside it.
#
# THE LAW.  Admission is unchanged; what this adds is COMPLETION.  A
# region that has already been admitted as a basin is grown to the
# CONNECTED part of its OWN CONTRIBUTORS' shell that has not yet
# reached grade — each contributing resource's solid clipped below
# ``object_terrain_features.REGION_RAMP_REACH_PLANE_Y_M`` (the top of
# the ground-contact band, the exact mirror of the openness reading,
# which clips ABOVE the same plane), closed at
# AT_GRADE_FOOTPRINT_CLOSE_M, and only the component that touches the
# admitted ring.  So the pit is followed up its own ramp to the point
# where the pack's own geometry has met grade, and no further.
#
# DELIBERATE LIMITS, all of them scope: the pass runs AFTER admission
# and AFTER the openness reading, so DEPTH, OPENNESS, ``object_resources``
# and ``contributor_area_m2_by_resource`` are every one of them measured
# on the ADMITTED ring and are bit-for-bit what they were — founding
# admits exactly the same regions it did before.  Only a region's
# ``polygon`` grows, only along its own contributors, and only where
# their shell is CONNECTED to it: a resource that contributes nothing to
# an admitted region contributes nothing here, which is also the perf
# guard (LEMD pays 7 resources, not 203).  Two completions that would
# OVERLAP are both refused, loudly, rather than cutting one pit twice.
#
# MEASURED at LEMD (2026-08-28): ring 27,857 → 29,646 m² (+6.4 %), the
# owner's poke-through point 5.67 m INSIDE and the ramp top 2.04 m
# inside.  The reading is insensitive to the plane over +0.25…+1.0 m
# (29,636 → 29,646 m², both points inside throughout), which is what
# makes the ground-contact band the right constant to REUSE rather than
# a new knob — the same argument TRENCH_SPINE_MIN_DEPTH_M carries.
#
# With O4_BASIN_REGION_RAMP_REACH=0 (the DEFAULT) no region is completed
# and the emitted patch is byte-identical to the founding round.
BASIN_REGION_RAMP_REACH = (
    _os.environ.get("O4_BASIN_REGION_RAMP_REACH", "0") == "1")

# BASIN RAMP-REACH FLOOR PLATE (spec
# ``docs/specs/lemd-basin-trench-ramp-extension-spec.md`` Amendment 1
# §2, Fable 2026-08-28).  The RULED lever — BUILT, MEASURED, and HELD
# DEFAULT OFF on the finding below (it reaches the ramp and collides
# with the building8 pad doing it).
#
# THE DEFECT is the owner's: "the terrain is poking through the ramp at
# 40.4923132,-3.5697896 — extend the trench/pit bottom under the ramp to
# about 40.4924064,-3.569366."  The pit's ring stops half way up its own
# entrance ramp because the ring is derived at a DEPTH ADMISSION plane
# (−TRENCH_SPINE_MIN_DEPTH_M), which a ramp crosses on its way up.
#
# WHY NOT WIDEN THE RING: measured, and that measurement is why this gate
# exists rather than BASIN_REGION_RAMP_REACH (which is retired-kept-gated
# above).  The ring is the facility's ONE measurement body — floor value,
# rim value, building-pad coverage and R_mesh's group-seat band are all
# read off it — so widening it moved floor 587.75→588.69, rim
# 600.51→600.47, un-flattened the building8 pad and drifted G
# 596.682→597.492, and the widened pan was differenced away anyway.
#
# THE LAW.  The ramp is carried BESIDE the ring as a CORRIDOR
# (``object_terrain_features.regions_with_ramp_reach_corridor``:
# completed ring − admitted ring) and consumed only at EMIT
# (``object_terrain_assembly.build_tunnel_layout_shapes``), where it
# joins the facility's own FLOOR PAN — same role, same ref, same floor
# elevation, one contiguous plate — and the ``object_basin_rim`` band
# STANDS DOWN inside it (differenced there, untouched everywhere else),
# because a wall across the corridor mouth is the thing that would keep
# the pit from reaching its own ramp.  The corridor is clipped by the
# SAME law the floor pan is (``_TUNNEL_FLOOR_OWNED_CLEARANCE_M`` from
# every earlier-born shape that is not a yielded pad), which is what
# keeps it off the apron.
#
# NOTHING ELSE MOVES, by construction: every law input — R_est, the floor
# and rim values, the pad coverage test, the R_mesh sample ring — is read
# from ``body_parts``, and the corridor is not in them.
#
# MEASURED, LEMD arm ``plate3`` against the aed29ba4 control, both
# through tools/harness/build_airport.py (2026-08-28) — the ruled design
# DOES reach the owner's ramp, and it collides with the pad on the way:
#
#   * THE PAN NOW COVERS BOTH OWNER COORDINATES.  Read through the
#     harness library's own parser (``check_grade._parse_osm``, point in
#     polygon — note ``osm_site --at`` reports the distance to a way's
#     nearest NODE, so it never reads 0.00 m inside a large ring): pan
#     27,449 -> 28,295 m2, and 40.4923132,-3.5697896 / 40.4924064,
#     -3.569366 go from 1.20 m and 11.60 m OUTSIDE to INSIDE, in no
#     interior ring.  Floor value 587.75 m unchanged.
#   * BUT THE PAD OWNS THAT GROUND.  ``BASIN_PAD_FLOOR_SEAT`` yields
#     building8's flattening authority "to OUTSIDE the facility" — and
#     the ramp IS outside the facility, while being 3.9-9.9 m INSIDE the
#     pad's own ring.  So the pan and the pad end up sharing a boundary
#     with 587.75 m on one side and 600.49 m on the other:
#       census 2,529 -> 2,751 law-true, within_shape 35 -> 231 (+196,
#       212 of them AIRSIDE) at worst 12.74 m, airside_no_step worst
#       3.80 -> 13.42 m, apron_lattice_membrane worst 5.13 -> 12.53 m;
#       building8 stops being flat (600.51 -> [587.75, 600.49]) and the
#       rim reads 600.49 instead of 600.51.
#
# So BOTH levers tried against this defect fail the same way and for the
# same reason: the owner's ramp lies INSIDE the building8 pad and
# OUTSIDE the basin facility.  Widen the facility to reach it and the
# facility's own measurement body moves (the block above); lay a plate
# beside the facility to reach it and the pad's authority is what the
# plate collides with.  THE LEVER THIS DEFECT NEEDS IS THE PAD'S
# AUTHORITY BOUNDARY (the BASIN_PAD_* laws), not the trench footprint —
# that is an owner/design ruling, so the machinery lands with its twins
# and the gate OFF.  Turn it on with O4_BASIN_RAMP_REACH_PLATE=1 to
# reproduce the arm.
#
# CONTROLS, built both ways on this tree and BYTE-IDENTICAL either way:
# HECA (body_sha 0a2740ab1e88) and SPJC (255261460924) — SPJC HAS a
# below-grade region and the pass runs on it, which is the stronger read.
# And the shipped DEFAULT is byte-identical at LEMD itself: the
# both-gates-off arm on this tree reads body_sha 0e181d870481 / 2,558
# shapes, the aed29ba4 control exactly, cache version 26 and all.
#
# With O4_BASIN_RAMP_REACH_PLATE=0 (the DEFAULT) no corridor is derived
# and no plate is joined; the emitted patch is byte-identical to the
# founding round.
BASIN_RAMP_REACH_PLATE = (
    _os.environ.get("O4_BASIN_RAMP_REACH_PLATE", "0") == "1")

# ── THE PAD-AUTHORITY CARVE (spec
# ``docs/specs/lemd-pad-authority-carve-spec.md``, OWNER-SANCTIONED
# 2026-08-28 item 2: "How can we identify the ramp coming down into the
# big pit and ensure we cut away enough so the terrain is not extending
# above the object").  DEFAULT ON.
#
# THE DEFECT the two trench-side levers could not reach.  The pit's
# entrance ramp lies OUTSIDE the basin facility and INSIDE
# ``building8``'s pad ring (owner probe points 9.87 m / 3.88 m,
# containment-measured), and ``BASIN_PAD_FLOOR_SEAT`` yields the pad's
# flattening authority only INSIDE the facility.  So the ground under
# the authored ramp is held at the pad's flat 600.51 m and the terrain
# stands above the object.  Widening the facility moves the facility's
# own measurement body (``BASIN_REGION_RAMP_REACH``, retired above);
# laying a plate beside the facility collides with the pad
# (``BASIN_RAMP_REACH_PLATE``, retired above, census +196 airside
# ``within_shape`` rows at worst 12.74 m).
#
# THE LAW, three clauses, all of them SCOPE:
#
#  1. THE CORRIDOR IS THE OBJECT'S OWN GEOMETRY — the authored ramp deck
#     between grade and the basin floor, derived by the SHARED ramp-reach
#     derivation (``object_terrain_features._region_ramp_reach_rings`` +
#     ``_ramp_lobes_of``).  Never hand coordinates, never the DEM.  This
#     gate CARRIES the corridor exactly as ``BASIN_RAMP_REACH_PLATE``
#     does — one derivation, two dispositions, never a second spelling.
#  2. THE CARVE ONLY REACHES WHERE THE CARVED AUTHORITY REACHES.  The
#     corridor is clipped to the facility plus the pads whose flattening
#     authority actually yielded to this facility (the Amendment-3
#     authority-yield population).  Ground the carve does not own is
#     ground somebody else still owns, and the plate stops there.
#  3. INSIDE THE CORRIDOR ONLY THE CARVED PADS YIELD.  The pan's own
#     yield set also carries the §B pavement population and the retired
#     whole-pad seat's; those yields were ruled INSIDE THE FACILITY and
#     the corridor is outside it.  Using them there is what let the
#     retired plate arm run into the apron.  So the corridor plate is
#     differenced against every earlier-born shape except the carved
#     pads — which is what keeps it off the apron while the pad, whose
#     authority the owner carved, is born through.
#
# ...and the pad edge along the corridor is DECLARED (spec §2): the
# plate↔pad step publishes a ``terrace_joints`` row of kind
# ``BASIN_CARVE_WALL_JOINT_KIND``, the same declared-step register the
# pan↔rim wall uses.  A declared wall, never a bare cliff, and never a
# smoothing ramp.
#
# WHAT DOES NOT MOVE, by construction (spec §3): the admitted ring, the
# floor value, the rim value, R_est, the pad-coverage test and the
# post-mesh R_mesh sample band are all read from ``body_parts``, and the
# corridor is not in them.
#
# MEASURED, LEMD, single tree, all arms through
# tools/harness/build_airport.py (2026-08-28) — the carve DELIVERS the
# owner's ask and, unlike the retired plate arm, costs nothing:
#
#   * THE CORRIDOR IS THE OBJECT'S.  798 m² in ONE part beside the
#     27,855 m² body (12 batter/sliver pieces dropped by
#     ``_ramp_lobes_of``); the admitted ring is UNTOUCHED.  Clipped to
#     the carved authority: 798 -> 798 m² (the whole corridor lies
#     inside ``building8``, which IS Amendment 2's finding), and the
#     plate 798 -> 790 m² after clearance from every earlier-born shape
#     that did NOT yield here.
#   * THE OWNER'S TWO PROBES ARE INSIDE THE EMITTED FLOOR, by
#     CONTAINMENT (``tools/osm_site.py --contains``; ``--at`` reports
#     nearest-NODE distance and never reads 0.00 m inside a big ring):
#     40.4923132,-3.5697896 and 40.4924064,-3.569366 both INSIDE
#     ``object_basin_trench`` way -11774, in no interior ring.  Control:
#     neither is (1.20 m / 11.60 m outside the pan).
#   * THE DECK LINE IS COVERED END TO END: 20 of 20 stations at 2 m
#     along the owner's own segment are inside the floor plate
#     (control: 1 of 20, and that one is the RIM band).
#   * NOTHING ELSE MOVED.  Floor 587.75 m, rim 600.51 m outside the
#     corridor (14 band parts, all re-seated to 600.51 adopting
#     ``building8``), and ``building8`` STAYS FLAT at 600.51 — which is
#     precisely what the retired plate arm broke ([587.75, 600.49]).
#   * CENSUS IMPROVES: 2,529 -> 2,527 law-true (within_shape 35 -> 35,
#     apron_lattice_membrane 120 -> 117, airside_no_step 1,427 ->
#     1,429, transverse 759 -> 758; worst row 5.13 m, the control's
#     own).  The retired plate arm's artifact classes are ABSENT: its
#     +196 ``within_shape`` (212 airside) at worst 12.74 m and its
#     12.53/13.42 m boundary rows do not appear.
#   * CONTROLS, built BOTH WAYS on this tree and BYTE-IDENTICAL either
#     way: SPJC (body_sha 255261460924 — it HAS a below-grade region and
#     the pass runs on it, the stronger read) and OTHH (ddb81052c695,
#     eight facilities).  And the shipped default is byte-identical at
#     LEMD itself: the gate-off arm reads 0e181d870481 / 2,558 shapes,
#     the founding control exactly.
#
# THE G INSTRUMENT, and the one thing this round does NOT settle (§4).
# Driven against the built 2026-08-27 ``Data+40-004.mesh``, the
# instrument is CONTROLLED: unscoped it reads 596.682 m over 70
# stations, the committed value to 0.000 m.  §4's ruled exclusion drops
# the 8 stations that fall on the carve corridor and reads 596.000 m
# (the dropped 8 read 596.26-599.33, six of them above the median, on a
# 589.4-600.5 distribution).  So on ONE surface the scoped and unscoped
# instruments differ by 0.682 m, and the spec's own Acceptance line
# ("G re-read per §4 reproduces the committed value") and §4's exclusion
# cannot both hold.  NOTHING IS RE-BASELINED HERE: the committed
# 596.682 stands, no rebake ran this round (an airport patch build never
# reaches ``post_mesh``), and the scoping is implemented exactly as
# ruled and reported for the owner/design ruling — see
# ``docs/DEFERRED_VERIFICATION.md`` 2026-08-28c.
#
# With O4_BASIN_PAD_AUTHORITY_CARVE=0 no corridor is carried, no
# authority is carved and no joint is declared; the emitted patch is
# byte-identical to the founding round.
BASIN_PAD_AUTHORITY_CARVE = (
    _os.environ.get("O4_BASIN_PAD_AUTHORITY_CARVE", "1") == "1")


def basin_ramp_corridor_carried() -> bool:
    """Is the ramp-reach CORRIDOR derived and carried at all?

    THE ONE READER of "does this build have a ramp corridor", so the two
    consumers can never disagree about whether one exists: the retired
    plate arm (:data:`BASIN_RAMP_REACH_PLATE`, the corridor WITHOUT the
    carve — kept reproducible) and the owner-sanctioned carve
    (:data:`BASIN_PAD_AUTHORITY_CARVE`, the corridor WITH it).  Read at
    call time, never frozen into a derived constant: a test that
    monkeypatches either gate must be seen by every consumer.
    """
    return bool(BASIN_RAMP_REACH_PLATE or BASIN_PAD_AUTHORITY_CARVE)


# §2.2 — THE BASIN FLOOR DISAGREEMENT GATE (m).  Two independent
# instruments describe one facility's bottom: ``solid_minimum_y_m`` (the
# deepest solid vertex the frame saw) and ``body_depth_m`` (the median of
# the deck-face population).  Where they disagree by more than this, the
# witness is NOT believed: the floor derives from ``body_depth_m`` and the
# discarded witness is reported LOUDLY with its resource name and authored
# y.  Never a silent 43 m disagreement printed on one log line.
#
# CALIBRATION (measured 2026-08-25): every OTHH basin agrees within
# 0.4 m (Drainage_06 −4.201 vs −3.859 = 0.342 m is the worst; EGLL-class
# shell walls reach ~2 m below their deck, which is the case this
# threshold must NOT catch).  LEMD's pooled decal disagrees by 42.98 m.
BASIN_FLOOR_DISAGREEMENT_M = 2.0

# ── DECLARED TERRAIN PLATES (spec §1.2) ─────────────────────────────
#
# Roles emitted as FLAT-BY-LAW TERRAIN, not as pavement: the basin/tunnel
# trench floor and rim plates, whose elevations are set by the trench law
# from the facility's own declared floor and rim.  A declared plate
# carries NO within-shape taxiway cap — pricing a by-law flat terrain
# plate at 1.5 % is judging it under a law it was never built to.
#
# DELIBERATELY NOT a ``ROLE_GRADE_LIMITS[role] = None`` entry: that
# spelling makes ``check_grade._role_grade_limit`` return None, which
# takes the role off the CROSS-SHAPE STEP checks as well — and those are
# exactly the checks that must keep seeing a trench, so a trench born
# 51 m too deep still reports (the LEMD class).  The step law prices a
# trench contact against the facility's OWN DECLARED floor→rim drop
# instead (``check_grade._basin_declared_drop``).
DECLARED_TERRAIN_PLATE_ROLES = frozenset({"tunnel_trench"})

# The tolerance (m) the census joins a step row to its basin facility
# with: the row's LOWER elevation against the facility's DECLARED
# ``floor_m``.  A DECLARED-VALUE identity join, never a proximity join —
# the floor plate is emitted AT the declared floor, so the number itself
# is the identity.  0.15 m is the emit-rounding step at a shared node
# (1-decimal altitudes), the same figure ``check_grade``'s shared-node
# tolerance uses.  MEASURED (2026-08-25): OTHH's eight facilities declare
# floors −10.737 / −10.680 / −1.739 / −1.354 and every emitted floor
# plate reads back within 0.005 m of one of them.
BASIN_DECLARED_FLOOR_MATCH_TOL_M = 0.15


# Validator acceptance bound (m) for the DECK_CARRIED corridor: the
# floor-to-girder-underside clearance must reach at least this.  4.2 m is
# the measured in-the-wild value at the KBNA taxiway-L calibration site
# (deck 167.0, girder line +4.2 over the 161.0 corridor floor — amendment
# A10): the check constant, not the floor driver.
BRIDGE_ROAD_CLEARANCE_MINIMUM_M = 4.2


# Safety cap (m) on how far a clearance band reaches outward from the
# pavement edge, bounding earthwork.  Must be >= the largest band we
# actually want: a code-4 runway-end RESA is 240 m, so the runway cap
# sits above that; taxiway wingtip bands are <= ~43 m.
CLEARANCE_MAX_REACH_M = {
    "taxiway": 100.0,
    "runway":  300.0,
    # Service (ground-vehicle) roads have no wingtip envelope, so the
    # band IS the reach: a fixed roadside clearance corridor beyond the
    # road edge (AASHTO clear-zone-informed design value) inside which
    # terrain rising above the road edge + threshold is cut down to the
    # edge level (flat shadow, cut-only — the part-30 ring-edge sweep).
    "service": 15.0,
}

# Vertex spacing (m) along a surface edge when sampling/building the
# clearance band.  Matches ``ELEVATION_GRID_STEP_M`` (5 m) so the cut
# resolves the same terrain detail the elevation solver does.
CLEARANCE_STATION_STEP_M = 5.0

# RESA / runway-end graded distance (m) beyond the runway end, by
# ICAO Annex 14 code number (derived from runway length).  ICAO RESA
# min is 90 m (240 m recommended for code 3/4); these defaults fold
# the strip-end portion in and stay conservative-but-tunable.
RUNWAY_END_CLEARANCE_LENGTH_BY_CODE = {1: 60.0, 2: 90.0, 3: 150.0, 4: 240.0}


# Transverse slope (rise/run) of the LATERAL clearance strip alongside
# a runway/taxiway.  These strips are FLAT shadows of the surface they
# protect: at each station the strip sits at the local pavement-edge
# altitude (so it follows the surface's longitudinal profile) and
# extends out level — an extension of the pavement, not a ramp.  Terrain
# is cut down to this surface level ONLY where the DEM rises above it
# within the protected (code-letter wingtip) width; everything at or
# below the surface is left untouched (cut-only).  This is intentionally
# 0: a non-zero lateral slope grades the band down to a SUB-surface ramp,
# which carves canyons wherever the pavement sits below its surroundings
# (cut into a hillside / solver-sunk).  RESA end-caps still ramp — see
# RUNWAY_END_RESA_MAX_SLOPE.
CLEARANCE_LATERAL_MAX_SLOPE = 0.0

# Lateral graded-strip half-width (m) from the runway centerline, by
# ICAO code number (Annex 14 graded portion of the runway strip).
RUNWAY_STRIP_HALF_WIDTH_BY_CODE = {1: 30.0, 2: 40.0, 3: 75.0, 4: 75.0}

# Maximum aircraft wingspan (m) per ICAO code letter (Annex 14).  The
# taxiway clearance band is based on the WINGTIP REACH — half the
# wingspan from the centerline plus a small margin — i.e. how far a
# wingtip overhangs, which is the terrain a wingtip could actually
# strike.  (The Table-3-1 "centre-line → object" distances — A 16.25 …
# F 57.5 — are far larger; they protect against objects/buildings and
# include lateral-deviation allowances, which over-grade terrain.)
WINGSPAN_BY_CODE_LETTER = {
    "A": 15.0, "B": 24.0, "C": 36.0, "D": 52.0, "E": 65.0, "F": 80.0,
}


# Maximum aircraft TAIL HEIGHT (m) per ADG / ICAO code letter.  FAA AC
# 150/5300-13B Table 1-1 keys the Airplane Design Group by tail height
# AND wingspan (ADG I ≤20 ft, II <30, III <45, IV <60, V <66, VI <80 ft);
# the ICAO code letters map A↔I, B↔II, C↔III, D↔IV, E↔V, F↔VI, so the
# table is keyed by LETTER here to match ``WINGSPAN_BY_CODE_LETTER``
# above.  20 ft = 6.1, 30 = 9.1, 45 = 13.7, 60 = 18.3, 66 = 20.1,
# 80 = 24.4 m.  Used by the END-AROUND TAXIWAY ceiling below: it is the
# TAIL, not the wingtip, that penetrates a departure surface.
TAIL_HEIGHT_BY_CODE_LETTER = {
    "A": 6.1, "B": 9.1, "C": 13.7, "D": 18.3, "E": 20.1, "F": 24.4,
}


# ── END-AROUND TAXIWAY (EAT) departure/approach surface ceiling ───────
# Owner ruling 2026-07-27.  An end-around taxiway loops BEYOND a runway
# end and crosses the extended centreline, so an aircraft on it stands
# directly under the departure (take-off climb) surface.  The surface
# must clear the aircraft's TAIL, which forces the EAT PAVEMENT below
# the runway-end elevation — KATL taxiway Victor runs ~30 ft (≈9 m)
# below its runway end for exactly this reason.
#
# This is the first grade law that binds TAXI PAVEMENT to a runway-end
# surface: ``ols.py`` is a terrain-CUT law and pavement is explicitly
# exempt from it (``solver_primitives._build_resa_cut_constraints``'s
# identity-collision rule), so before this nothing tied taxi pavement
# beyond a runway end to any surface at all.
#
# Gate OFF ⇒ no per-end store, no pins, no verification reader —
# byte-identical to the pre-feature build.
#
# DEFAULT ON — ANCHOR-RECT REVISION (owner rulings 2026-07-27,
# docs/specs/eat-anchor-rect-spec.md).  The FIRST implementation encoded
# the surface as one-sided pavement↔pavement interval edges
# (``_build_eat_ceiling_constraints``); their strongly NEGATIVE (≈ −10 m)
# slab weights blew up the lazy (non-negative-weight) reach-envelope
# Dijkstra in ``one_solve.feasibility_project`` — KCLT killed at 15 min
# CPU / 20.3 GB RSS in a ``heappop`` storm — so it shipped gated off.
# The ACTIVE mechanism is now a HARD ANCHOR RECT
# (``solver_primitives._build_eat_anchor_rect_pins``, applied inside
# ``_seed_elevations``): the runway-width × EAT-crossing-width rectangle
# on the extended centreline is PINNED at the regulation value
# (``end_elev + eat_pavement_ceiling(D_mid)``) unconditionally — even
# where it must fill DEM — and the solver grades the ramps to it through
# the EXISTING positive-weight anchor machinery, exactly as it grades to
# crossing runways and tile seams.  No negative edge exists anywhere, so
# the envelope blow-up class is structurally gone.  A loop too short to
# ramp lawfully surfaces in the both-hard step report and the
# ``check_eat_ceiling`` audit — never a silent grade break.
EAT_SURFACE_CEILING_ENABLED = (
    _os.environ.get("O4_EAT_SURFACE_CEILING", "1") == "1")


# FAA (North America).  AC 150/5300-13B §4.12 + FAA Order 8260.3 (TERPS)
# departure surface: 40:1 (2.5 %) rising FROM the departure end of runway
# (DER) AT the DER elevation — no setback.
EAT_FAA_DEPARTURE_SLOPE = 0.025
EAT_FAA_SETBACK_M = 0.0

# EASA (everywhere else).  CS-ADR-DSN H.435 / Table J-2 + J.480(e)
# take-off climb surface, code 3/4: 2 % from an inner edge 60 m beyond
# the runway end.
EAT_EASA_TAKEOFF_CLIMB_SLOPE = 0.02
EAT_EASA_SETBACK_M = 60.0

# SCOPING GUARD — minimum along-centreline distance beyond the runway end
# at which the ceiling binds.  Taxi pavement CLOSER than this is an
# ordinary runway-end connector (a rapid exit, a threshold link), not an
# end-around taxiway; applying the surface there is violently infeasible
# (at 60 m the FAA ceiling for a code-E tail is 60·0.025 − 20.1 = −18.6 m
# below the runway end).  A real EAT crosses the extended centreline
# hundreds of metres out — KCLT's 18C-end loop crosses at 439–482 m.
EAT_MIN_CROSSING_DIST_M = 300.0

# SCOPING GUARD — MAXIMUM along-centreline distance beyond the runway end
# at which an end-around taxiway is RECOGNISED (owner ruling 2026-08-25d,
# closing the survivor 2026-08-25c left standing).
#
# Unlike ``grade_law.eat_ceiling_clear_distance`` — which is the
# regulation's own geometry and therefore not a tunable — this IS a
# recognition constant, and the owner set its value from the measured
# feature: real end-around taxiways cross at 439-482 m (KCLT's 18C-end
# loop, the reference EAT).  LEMD's 14R corridor carries a genuine
# ROUTED WRAP at D = 1066 m — a taxi centreline crosses the extended
# centreline there, inside the 1280 m vacuous bound, and its regulation
# value cuts — so the three 25c clauses all pass it and it was the one
# rect that survived.  The owner rules LEMD HAS NO EATs: a wrap a
# kilometre out is the airport's own taxi network crossing a projected
# line, not a loop built to take aircraft around a runway end.
#
# The two far bounds compose as a MINIMUM (the stricter governs): the
# vacuous bound can still bite first where a low tail or a steep surface
# clears inside 600 m (FAA code A: 0 + 6.1/0.025 = 244 m).
EAT_MAX_CROSSING_DIST_M = 600.0


# ANCHOR-RECT segmentation (m): governed pavement vertices are clustered
# into connected CROSSING SEGMENTS (one per end-around taxiway) by their
# along-centreline distance; a gap larger than this splits two segments.
# Must exceed the 60 m emit-decimation chord cap (consecutive ring
# vertices of ONE crossing can be up to a chord apart in ``s``) while
# staying well under the separation of two genuinely distinct crossings
# (a second EAT sits at least a runway-strip width further out).  Each
# segment is pinned FLAT at its own mid-distance regulation value; where
# two ends' corridors overlap one segment, the LOWER value wins.
EAT_RECT_SEGMENT_GAP_M = 75.0

# FALSE-EAT SCOPING GUARDS (measured 2026-07-27, first default-ON run —
# ⚠ scoping refinements pending owner ratification; the value law and
# the rect mechanism are the owner's rulings verbatim, these two guards
# only decide WHICH pavement counts as an end-around taxiway):
#
# 1. Minimum runway CODE NUMBER whose ends can own an EAT.  End-around
#    taxiways exist at transport-category runways (FAA AC 150/5300-13B
#    builds them for air-carrier hubs; every real example — KATL, KCLT,
#    KDFW — is a code 3-4 runway).  CYXY's 700 m code-1 crosswind strip
#    02/20 aims its extension across the GA apron 300-630 m out; without
#    this guard those 23 apron/junction vertices were PINNED ~5 m into
#    the ground as a phantom EAT.
EAT_MIN_RUNWAY_CODE_NUMBER = 3
#
# 2. Maximum ALONG-centreline extent (m) of one crossing segment.  A
#    real EAT CROSSES the corridor transversely — the owner's ruling
#    itself: "the rect is short along the direction of EAT travel"
#    (KCLT's crossing spans 43 m of ``s``; an oblique crossing plus its
#    junction fan stays well inside 150 m).  Pavement that RUNS ALONG
#    the extended centreline (CYXY: a 327 m apron smear) is another
#    facility under the surface, not an end-around taxiway — refused
#    whole, counted, and reported; never pinned.
EAT_RECT_MAX_ALONG_M = 150.0

# ICAO prefixes that select the FAA ruleset (North America).  "K" = the
# contiguous USA, "C" = Canada, "P" = Alaska / Hawaii / US Pacific,
# "M" = Mexico + Central America.  Everything else takes EASA.  The
# owner ruling is "FAA for North America, EASA everywhere else"; keying
# on the ICAO location-indicator first letter is the cheapest faithful
# expression of that split and needs no external region database.
EAT_FAA_ICAO_PREFIXES = frozenset({"K", "C", "P", "M"})


def eat_surface_slope_and_setback(icao) -> tuple:
    """``(slope, setback_m)`` of the departure / take-off-climb surface
    that governs an end-around taxiway at airport ``icao``.

    FAA (AC 150/5300-13B §4.12, FAA Order 8260.3 TERPS) in North America
    — 40:1 from the DER with no setback; EASA (CS-ADR-DSN H.435 /
    Table J-2, J.480(e)) everywhere else — 2 % from a 60 m inner edge.
    Region is decided from the ICAO location indicator's first letter
    (see ``EAT_FAA_ICAO_PREFIXES``); an empty/unknown ICAO falls to EASA,
    which is the STRICTER (lower) ceiling at every distance beyond
    ~240 m, so missing data never buys a permissive surface.
    """
    letter = (str(icao or "").strip().upper() or " ")[0]
    if letter in EAT_FAA_ICAO_PREFIXES:
        return (EAT_FAA_DEPARTURE_SLOPE, EAT_FAA_SETBACK_M)
    return (EAT_EASA_TAKEOFF_CLIMB_SLOPE, EAT_EASA_SETBACK_M)


# THE RUNWAY CODE LETTER and NUMBER classifiers are ONE, in the v2 law
# (``auto_patch_v2.law.reference_code``, regulation-conformance spec §3.1 /
# §3.2): the census reads the build's stamp from the sidecar.


# ── Adjacent-ground grade law — lateral corridor off a pavement edge ──
# (Fable design 2026-07-08, docs/adjacent_ground_grade_law_plan.md; the
# LATERAL generalization of the runway-END skirt law.)  Ground next to a
# paved surface is governed as a two-zone-plus-ungraded CORRIDOR off the
# pavement EDGE: a signed-height [floor, ceiling] envelope relative to
# the edge elevation, as a function of lateral distance d.  These are
# the RULE VALUES; the zone MATH — accumulated so the corridor bounds
# are CONTINUOUS functions of d — lives in
# ``grade_law.adjacent_ground_envelope``.  Runway ENDS are NOT here: the
# longitudinal runway-end skirt law (``grade_law.runway_end_skirt_*``)
# owns them.
#
# NOAH RULED 2026-07-08 (ruling 1, ENFORCE FULLY): the envelope is a
# corridor WITH DIRECTION — each graded zone is a mandatory-DOWN band
# [min_slope, max_slope] exactly as the FAA writes it, so a FLAT surround
# beside pavement is regraded to at least the minimum fall (a code-4
# runway's graded band falls ≥1.1 m over its 75 m half-width).  Where FAA
# mandates DOWN and ICAO merely permits UP, FAA wins (maximal conformance,
# one blended global ruleset).

# ZONE 1 — drainage lip, shared by the runway & taxiway strips.  The
# first 3 m (FAA 10 ft) must fall AWAY from the edge at 3–5 % so water
# sheds off the pavement: FAA AC 150/5300-13B Fig 3-33 Detail A (3–5 %
# negative for the first 10 ft); FAA TSA §4.14.2 (5 %±0.5 %); ICAO
# Annex 14 Vol I §3.4.15 (strip transverse negative ≤5 %); the strip
# abuts flush (§3.4.10).  A flat lip (0 %) is UNLAWFUL here (mandatory
# down) — this is what makes the envelope a corridor, not a bare cap.
ADJACENT_GROUND_LIP_WIDTH_M = 3.0
ADJACENT_GROUND_LIP_MIN_DOWN_SLOPE = 0.03
ADJACENT_GROUND_LIP_MAX_DOWN_SLOPE = 0.05

# ZONE 2 — RUNWAY graded strip.  Transverse fall bounded 1.5 % (FAA
# MINIMUM — ICAO has none) … 3 % (AAC C–E) / 5 % (AAC A/B): FAA AC
# 150/5300-13B Table 3-6 S-3 (RSA side slope 1.5–5 % A/B, 1.5–3 % C–E);
# cross-checked against ICAO Annex 14 §3.4.15 (transverse ≤2.5 % code
# 3/4, ≤3 % code 1/2).  Keyed by ICAO code NUMBER (ruling 2 — the repo's
# runway keying; numbers agree with AAC): code 3/4 ≈ AAC C–E (3 % cap),
# code 1/2 ≈ AAC A/B (5 % cap).  The graded WIDTH reuses
# RUNWAY_STRIP_HALF_WIDTH_BY_CODE (do NOT duplicate) as the from-edge
# band bound (a slight over-reach vs the strict from-centerline strip,
# per the plan's "≤75 m at code 3/4").
RUNWAY_STRIP_BAND_MIN_DOWN_SLOPE = 0.015
RUNWAY_STRIP_BAND_MAX_DOWN_SLOPE_BY_CODE = {1: 0.05, 2: 0.05, 3: 0.03, 4: 0.03}

# ZONE 2 — TAXIWAY graded strip.  Transverse DOWN ≤5 %, UP ≤2.5 % (C–F)
# / 3 % (A/B): ICAO Annex 14 §3.11.5 / EASA CS-ADR-DSN.D.280; FAA TSA
# grades 1.5–5 % (AC 150/5300-13B §4.5.3, §4.14.2).  Enforced as a
# mandatory-DOWN band 1.5 % … 5 % (ruling 1).  The graded WIDTH is the
# OMGWS-derived graded half-width of the taxiway strip, keyed by ICAO
# code LETTER (ICAO Annex 14 §3.11.4 / EASA CS-ADR-DSN.D.325(b), current
# editions): OMGWS <4.5 / 4.5–6 / 6–9 m → 10.25 / 11 / 12.5 m (letters
# A/B/C), letters D/E/F → 18.5 / 19 / 22 m (ruling 2), measured from the
# CENTRELINE.  The census no longer reads it: the zone's reach under each
# authority (the ICAO table, or the FAA TSA = half the ADG wingspan, AC
# §4.5.3) is v2's ``law.tables.zone_edge_offset_m`` (RULINGS 2026-10-15l
# (1), audit row 3; ``grade_law.taxiway_strip_edge_offset_m``).
TAXIWAY_STRIP_BAND_MIN_DOWN_SLOPE = 0.015
TAXIWAY_STRIP_BAND_MAX_DOWN_SLOPE = 0.05
TAXIWAY_STRIP_GRADED_HALF_WIDTH_BY_LETTER = {
    "A": 10.25, "B": 11.0, "C": 12.5, "D": 18.5, "E": 19.0, "F": 22.0,
}


def taxiway_strip_graded_half_width_for_letter(letter) -> float:
    """OMGWS-derived graded half-width (m) of the taxiway strip for ICAO
    code ``letter`` — the zone-2 outer bound of the adjacent-ground
    corridor (``TAXIWAY_STRIP_GRADED_HALF_WIDTH_BY_LETTER``).  An
    unknown / None letter (unclassified OSM taxiway) falls back to the
    widest NARROW-band value (code C, 12.5 m) — never a wide-body D–F
    width for a taxiway we could not size."""
    return TAXIWAY_STRIP_GRADED_HALF_WIDTH_BY_LETTER.get(
        str(letter).upper() if letter else "", 12.5)


# ZONE 3 — ungraded portion (beyond the graded band, still inside the
# reach).  NO downward mandate: a cliff beyond the graded portion is
# LAWFUL (the boundary-bridge killer — the DEM wins below).  Only RISING
# ground is capped, at ≤5 % upward toward the pavement: ICAO Annex 14
# §3.4.16 (runway strip) / §3.11.6 (taxiway strip).  The outward reach
# bound reuses CLEARANCE_MAX_REACH_M (runway 300 m / taxiway 100 m);
# beyond it the ground is ungoverned here (the OLS transitional surface
# takes over — docs/grade_law_gap_audit.md GAP 1).
ADJACENT_GROUND_UNGRADED_STRIP_MAX_UP_SLOPE = 0.05

# First-section slopes.  NOTE (primary re-verification 2026-07-24): NPA
# code 3/4 is 2 %, the SAME as precision 3/4 — 3.33 % is NPA code 1/2.
# docs/grade_law_gap_audit.md carried the compressed/incorrect form
# until this arc corrected it.
OLS_APPROACH_FIRST_SECTION_SLOPE = {
    "visual":        {1: 0.05, 2: 0.04, 3: 0.0333, 4: 0.025},
    "non_precision": {1: 0.0333, 2: 0.0333, 3: 0.02, 4: 0.02},
    "precision":     {1: 0.025, 2: 0.025, 3: 0.02, 4: 0.02},
}


# ── GAP PAVEMENT CONFORMANCE MARGIN (owner ruling 2026-08-15 evening,
# RULINGS "GAP INTERIOR RINGS NEVER CLIFF AGAINST PAVEMENT"; Fable spec
# F3 docs/specs/gap-conformance-spec.md) ──────────────────────────────
# THE band width of the gap-surface conformance shelf.  Within this of
# an ENCLOSING graded pavement edge a gap surface vertex takes that
# edge's SOLVED elevation (never terrain, never a stamped basin value),
# and the gap INTERIOR — the region that may descend to terrain — is
# the pocket ERODED by this margin.  It is a GEOMETRIC width, not an
# aerodrome-standards number: no FAA/EASA/ICAO table sets it, so it
# carries no STANDARDS.md row.  10 m is the owner's measured CYXY
# geometry — it erodes the 8-15 m sliver at 60.709358,-135.0734701
# away entirely (a lobe narrower than 2x the margin is pure
# conformance band) while keeping the ~87 m neck the owner's preferred
# ring cuts across.
GAP_PAVEMENT_CONFORM_MARGIN_M = 10.0


DRAINAGE_SPINE_MIN_FALL_M = float(
    _os.environ.get("O4_DRAINAGE_SPINE_MIN_FALL_M", "0.30"))


# RIM-POCKET ABSORPTION GATE — RETIRED (owner ruling 2026-08-13, RULINGS
# "OTHH -639 ADJUDICATED"; S3 dossier §6, lane S4).  `O4_RIM_PRESOLVE_ABSORB`
# used to withhold rim-pocket spine vertices from the one solve.  It was
# measured INERT IN PRODUCTION: `gap_fill._rim_pocket_polys` returns []
# when GAP_FILL_RIM_POCKETS_ENABLED is false — which it was at the time
# of the retirement (the 2026-08-12b park; the gate has shipped ON since
# the 2026-08-14 flip above) — so `rim_ids` was empty and the branch
# never ran; the 29→9 OTHH airside claim behind it was never shipped.
# The retirement does NOT rest on that inertness: under staging a
# construct's admission rides on its STAGE TAG, and rim-pocket spines are
# unconditionally STAGE B.  It is also the wrong SHAPE of
# boundary: a per-construct opt-out of one groundside family from the one
# solve is exactly the ad-hoc form the staged partition
# (`solve_stage.py`) replaces.  Under staging, a construct's admission is
# decided by its STAGE TAG, not by a flag.

# APRON edges.  NO code mandates grading beyond an apron edge (positive
# research finding): the only governed band is the FAA-RECOMMENDED
# shoulder — 10 ft (3 m) at 1–3 % down, then 3–5 % beyond (FAA AC
# 150/5300-13B §5.9.2, a RECOMMENDATION, not a requirement; ICAO §3.13 /
# EASA E.360 bound only apron-SURFACE slopes + rising stand-clearance
# obstacles).  Beyond the shoulder the corridor takes zone-3 semantics
# (rising ground ≤5 %, floor free); the tighter stand-clearance / wingtip
# ceiling is applied separately where stricter.
APRON_SHOULDER_WIDTH_M = 3.0
APRON_SHOULDER_MIN_DOWN_SLOPE = 0.01
APRON_SHOULDER_MAX_DOWN_SLOPE = 0.03
# ── RUNWAY-STRIP LAW: PRECEDENCE + ABEAM LONGITUDINAL ─────────────────
# (standards-gap review 2026-08-02 items G-1 general and G-2; spec
# docs/specs/rsa-law-round-spec.md.  ONE gate for both halves — they are
# one law family: the strip's OWN law, on both axes.)
#
# §1 PRECEDENCE (the general form of the wall ruling above).  The runway
# STRIP FOOTPRINT — the same geometry the wall law already owns,
# ``grade_law.runway_strip_wall_keepout_rings`` — is SUPREME: inside it no
# other role's corridor/envelope law may govern ground.  The wall ruling
# was the special case ("no retaining wall face here"); the general law is
# that the STRIP CORRIDOR governs any station in the footprint regardless
# of which shape's frontage the march started from.  The class it kills is
# an APRON corridor whose (much shallower, 3 m-shoulder) envelope reached
# into the strip and stood a 9.7 m wall inside it.  Emitter half: the
# adjacent-ground march DEFERS — a non-runway family's station inside the
# footprint is dropped exactly as the crossing / collared-pocket zones are
# dropped, and the runway family's own march governs that ground.
# Validator half: ``check_grade`` judges ground inside the footprint by the
# STRIP law (zones / transverse / longitudinal), never by the local role's.
#
# §2 ABEAM LONGITUDINAL (the MISSING family).  Between the runway ends the
# strip's ground has a LONGITUDINAL standard of its own, which this repo
# never read or bound:
#   * ICAO Annex 14 Vol I §3.4.13 — "A longitudinal slope along that
#     portion of a strip to be graded should not exceed: 1.5 per cent
#     where the code number is 4; 1.75 per cent where the code number is
#     3; and 2 per cent where the code number is 1 or 2."  (the by-code
#     table below, and the LIVE value: the ICAO shape is by-code.)
#   * FAA AC 150/5300-13B §3.16.5 Standards item 1 — "Longitudinal
#     grades, longitudinal grade changes, vertical curves, and distance
#     between changes in grades for that part of the RSA between the
#     runway ends are the same as the comparable standards for the runway
#     and stopway" — i.e. the runway's own longitudinal cap,
#     ``RUNWAY_MAX_GRADE``, code-invariant.  NAMED here so the phase-B
#     ruleset split (docs/RULINGS.md "Region-specific rulesets") has the
#     FAA constant to key without re-deriving it.
#   * ICAO Annex 14 §3.4.14 — slope CHANGES on the graded strip "should be
#     as gradual as practicable and abrupt changes or sudden reversals of
#     slopes avoided".  Recorded; the rate-of-change half is not bound
#     this round (it needs the vertical-curve machinery the runway
#     profile already owns, and it is a separate gap entry).
RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_BY_CODE = {
    1: 0.020, 2: 0.020, 3: 0.0175, 4: 0.015}
RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_FAA = RUNWAY_MAX_GRADE
# STANDING LAW as of the build-complete-then-debug ruling (docs/RULINGS.md
# 2026-08-05: "NO GATES.  Every believed-in law becomes standing law; O4_
# law gates and their env overrides are DELETED as their territory is
# touched").  ``O4_STRIP_PRECEDENCE`` is GONE — the strip footprint is
# supreme and the abeam-longitudinal law binds, always.  The name is kept
# as a True constant so the march / validator call sites read one text;
# their now-dead gate-off branches are dead code for their owning lane to
# remove.
STRIP_PRECEDENCE_ENABLED = True


# THE APPROACH CLASS of a runway end is the v2 witness (``auto_patch_v2.
# airport.approach``, owner RULINGS 2026-10-15m (2) / 15n), published per end
# in the sidecar ``runway_axes``; the v1 markings-and-lights ladder that
# stood here is deleted with its only reader (``grade_law.raoa_applies``).


# ── Size-dependent taxiway grade cap (ICAO Annex 14) ──────────────────
# Narrow taxiways (code letters A/B, pavement width < 15 m) may grade up
# to TAXI_MAX_GRADE_NARROW (3 %); wider taxiways (C–F) stay at the 1.5 %
# TAXI_MAX_GRADE.  Gate default ON in dev (user 2026-06-20: small taxiways
# at CYXY were being held flat when the spec lets them be steeper).  Gate
# OFF restores the uniform 1.5 % taxiway cap — byte-identical to the
# pre-feature build (the cap collapses to TAXI_MAX_GRADE for every letter
# and the emitter skips the code_letter tag).
TAXI_GRADE_BY_WIDTH = _os.environ.get("O4_TAXI_GRADE_BY_WIDTH", "1") == "1"
# ICAO code letters that earn the steeper narrow-taxiway grade cap.
NARROW_TAXI_CODE_LETTERS = frozenset({"A", "B"})


# Shape roles the size-dependent cap applies to: the taxiway-family rects.
# Junctions, aprons and runways are intentionally excluded — a junction is
# the moving network the taxiways flow THROUGH (kept at the tighter rate),
# not a sized taxiway in the longitudinal-grade sense.
TAXI_GRADE_WIDTH_ROLES = frozenset({
    "primary_parallel", "secondary_parallel", "stub", "cross_connector",
})


# DETACHED building pads: ``DETACHED_PAD_DEM_PIN`` / the
# ``O4_DETACHED_PAD_DEM_PIN`` gate are DELETED (item 3(b), 2026-08-05).
# A pad touching no qualifying airside pavement used to be HARD-PINNED
# flat at its footprint DEM median for the whole solve — DEM as a
# constraint, which RULINGS "DEM's role, and the constant-DEM invariant"
# forbids.  The plateau defect that pin masked is fixed at source (the
# airside reach band is withheld from a pad the airside law does not
# serve) and the pad now seats on its SOLVED groundside datum:
# ``route_profile.anchors.seat_detached_pads_by_law``.
# THE single building↔spine REACH corridor (user 2026-06-29): the max apron span
# over which a building reaches a taxi spine, gated by a VISIBLE on-pavement chord
# (no grass / one continuous apron) — the visibility gate, not the distance, is
# the real limit, but this caps it.  ONE value referenced by EVERY reach site so
# they cannot drift: the large-building frontage qualifier (``_frontage_band``),
# the small-pad route-band exemption (``grade_graph_validate``), and the
# building→spine lift (``_spine_floor_per_node``).  Exposed as the canonical reach
# rule via ``grade_law.BUILDING_REACH_CORRIDOR_M``.  200 m is the established
# default.  ⚠ OPEN (2026-06-29): a building beyond this across one continuous apron
# (CYXY building22, 208 m from ~U12) is not lifted to — making it a true spine
# anchor needs the REGION it serves lifted consistently (see the handover), not a
# point anchor or a wider corridor.
BUILDING_REACH_CORRIDOR_M = 200.0


def taxi_grade_cap_for_letter(letter, *, enabled: bool = None,
                              ruleset=None) -> float:
    """Max longitudinal grade (rise/run) for a taxiway of ICAO code
    ``letter``.  Code A/B (narrow, <15 m) → ``TAXI_MAX_GRADE_NARROW``
    (3 %, ICAO Annex 14 §3.9.8); code C-F (and any unknown/None letter) →
    ``TAXI_MAX_GRADE`` (1.5 %).  When the ``TAXI_GRADE_BY_WIDTH`` gate is
    off, always returns ``TAXI_MAX_GRADE`` so the build is byte-identical
    to the uniform-cap baseline.  Pass ``enabled`` to override the gate
    (used by the validator to honour the same flag the build ran under).

    ``ruleset`` (phase B, §4 row 13) keys the value to the airport's own
    authority.  The A/B relaxation is ICAO's: FAA AC 150/5300-13B
    §4.14.1.1.1 gives 1.5 % for EVERY taxiway (its ≤30,000 lb 2 %
    relaxation is not taken — the builder does not know a taxiway's
    fleet), so an FAA-ruleset narrow taxiway TIGHTENS 3.0 % → 1.5 %.
    ``None`` keeps the legacy blended reading."""
    on = TAXI_GRADE_BY_WIDTH if enabled is None else enabled
    if ruleset is not None:
        cap = ruleset_taxi_max_grade(letter if on else None, ruleset)
        return TAXI_MAX_GRADE if cap is None else float(cap)
    if on and letter and str(letter).upper() in NARROW_TAXI_CODE_LETTERS:
        return TAXI_MAX_GRADE_NARROW
    return TAXI_MAX_GRADE


def taxi_transverse_cap_for_letter(letter, *, enabled: bool = None,
                                   ruleset=None) -> float:
    """Max TRANSVERSE (cross) grade for a taxiway of ICAO code ``letter`` — the
    ``cT`` in the anisotropic within-shape allowance ``cL·Δs∥ + cT·Δs⊥``.

    Code A/B (narrow) → ``TAXI_MAX_TRANSVERSE_NARROW`` (2 %, ICAO Annex 14
    §3.9.11); code C–F (and any unknown/None letter) → the LONGITUDINAL cap
    (:func:`taxi_grade_cap_for_letter`, 1.5 %), i.e. ISOTROPIC there.  Honours the
    same ``TAXI_GRADE_BY_WIDTH`` gate as the longitudinal cap, so when
    width-grading is off ``cT`` collapses to ``cL`` for EVERY letter and the
    allowance is the legacy isotropic ``cap·dist``.  ``enabled`` overrides the gate
    (the validator passes the flag the build ran under, for lockstep)."""
    on = TAXI_GRADE_BY_WIDTH if enabled is None else enabled
    if ruleset is not None:
        cap = ruleset_taxi_transverse_max(letter if on else None, ruleset)
        return (taxi_grade_cap_for_letter(letter, enabled=enabled,
                                          ruleset=ruleset)
                if cap is None else float(cap))
    if on and letter and str(letter).upper() in NARROW_TAXI_CODE_LETTERS:
        return TAXI_MAX_TRANSVERSE_NARROW
    return taxi_grade_cap_for_letter(letter, enabled=enabled)


def transverse_cap_for_longitudinal_cap(cap_l: float) -> float:
    """THE transverse cap ``cT`` of a corridor whose LONGITUDINAL cap is
    ``cap_l`` — one law source, three readers.

    The transverse cap is a pure function of the same role/letter the
    longitudinal cap came from (:func:`taxi_transverse_cap_for_letter` /
    ``SERVICE_ROAD_MAX_TRANSVERSE``): code A/B 3 %∥ → 2 %⊥, service road
    5 %∥ → 2 %⊥ (owner constant 2026-08-03), everything else ISOTROPIC
    (C–F 1.5 %, apron 1 %, every blended gradient).  Stated as a function
    OF THE CAP rather than of the letter because the two readers that
    need it downstream only ever hold the cap: the emitted sidecar
    carries a per-SEGMENT longitudinal cap (no letter), and the solver's
    within-shape ``Allowance`` carries ``cL``.

    Three readers, and every one of them delegates here rather than
    re-typing the three branches:
      * ``grade_graph._bake_edge``   — the solver's anisotropic budget;
      * ``lateral_spine_nodes``      — the emitter's cross-section pair
        budget (the pair it plants IS the pair the census prices, so it
        must be planted against the same cap);
      * ``tools/check_grade._transverse_cap_for_seg_cap`` — the
        TRANSVERSE validator.
    Two copies of a cap rule drifting is the census-wrapper defect class;
    the twin is ``tests/test_lateral_cross_section.py``."""
    if abs(float(cap_l) - TAXI_MAX_GRADE_NARROW) < 1e-9:
        return TAXI_MAX_TRANSVERSE_NARROW
    if abs(float(cap_l) - SERVICE_ROAD_MAX_GRADE) < 1e-9:
        return SERVICE_ROAD_MAX_TRANSVERSE
    return float(cap_l)


# ══════════════════════════════════════════════════════════════════════
# REGION RULESETS — the FAA / ICAO split, phase B
# (spec docs/specs/DRAFT-rulesets-phase-b-spec.md; owner ruling
#  docs/RULINGS.md "Region-specific rulesets", 2026-08-02: "FAA applies
#  within the USA, and ICAO everywhere else.  So we should support
#  region specific regulations and provide the code structure to allow
#  the possibility to choose and/or support multiple rulesets in the
#  future.")
# ══════════════════════════════════════════════════════════════════════
#
# THE STRUCTURE (spec §1, first-class — never `if icao.startswith("K")`
# at a law site).  ``RULESETS`` maps an open-ended ruleset KEY to a
# frozen ``Ruleset`` record holding that authority's own PRIMARY-VERIFIED
# values.  A law site never reads a bare module constant for a split
# family: it calls the family's accessor with the layout's resolved key,
# and emitter + validator call the SAME accessor (lockstep, grade-law
# completeness standard).
#
# WHY A DATACLASS AND NOT A DICT (spec §1 asks the implementer to say
# why): the field list IS the family inventory.  A new authority that
# forgets a column fails at construction, and a typo at a law site is an
# AttributeError on the first call instead of a silent ``.get()``
# default that quietly ships the wrong regulation.  ``dataclasses.
# fields`` also lets the lockstep twin enumerate every split family
# without a hand-maintained list.
#
# JURISDICTIONAL FIDELITY (owner 2026-08-02) supersedes "take the
# stricter": each ruleset carries its OWN authority's number even when
# that is the more permissive one.  Where a family exists in only one
# authority the other's field is ``None`` and the law is a no-op there
# (ICAO has no ROFA; FAA has no radio-altimeter operating area).
#
# BUILD-COMPLETE-THEN-DEBUG (docs/RULINGS.md 2026-08-05): this lands
# UNGATED.  The draft spec's ``O4_RULESET_SPLIT`` gate is NOT
# implemented — the split is standing law from the moment it lands, and
# the airports the spec predicted would move (ICAO code-4 runways under
# the 1.25 % cap) re-solve.  ``O4_RULESET`` survives ONLY as a testing
# override, because the resolver twin and the cross-authority twins need
# to force a key on a fixture airport; it is not a law gate (empty =
# resolve, which is the production path).

import dataclasses as _dc  # noqa: E402
from typing import Mapping as _Mapping, Optional as _Optional  # noqa: E402


@_dc.dataclass(frozen=True)
class CodeTable:
    """A regulatory value that an authority keys by aerodrome reference
    CODE NUMBER (ICAO's runway keying) or by code LETTER (the repo's
    proxy for FAA's AAC / ADG columns — see ``runway_code_letter`` and
    the Table 1-1 note on ``TAIL_HEIGHT_BY_CODE_LETTER``).

    Exactly one of ``by_code`` / ``by_letter`` is populated per
    authority, so the branch is on DATA PRESENCE, never on the
    authority's identity.  ``default`` is used when the caller has no
    key at all (an unclassified OSM taxiway, a runway with no length).

    A value may be ``None``: that means the authority states no number
    for that class (ICAO code 1-2 runways have no end-zone rule), and
    the law is a no-op there.
    """

    by_code: _Optional[_Mapping[int, _Optional[float]]] = None
    by_letter: _Optional[_Mapping[str, _Optional[float]]] = None
    default: _Optional[float] = None

    def value(self, code_number=None, code_letter=None):
        """The authority's value for this class, or ``None``."""
        if self.by_code is not None:
            if code_number is None:
                return self.default
            return self.by_code.get(int(code_number), self.default)
        if self.by_letter is not None:
            if not code_letter:
                return self.default
            return self.by_letter.get(str(code_letter).upper(), self.default)
        return self.default


def _letters(*, narrow: _Optional[float], wide: _Optional[float]) -> dict:
    """Code-letter table split at the ICAO A/B ("narrow", light-aircraft)
    vs C-F ("wide") boundary the FAA columns follow."""
    return {"A": narrow, "B": narrow,
            "C": wide, "D": wide, "E": wide, "F": wide}


@_dc.dataclass(frozen=True)
class Ruleset:
    """One authority's grade-law constants.  Every field carries its
    citation in the ``RULESETS`` construction below."""

    key: str
    name: str
    authority: str

    # ── §4 row 1 — runway longitudinal maximum ───────────────────────
    runway_max_grade: CodeTable = _dc.field(default_factory=CodeTable)
    # ── §4 row 2 — runway end-zone longitudinal cap ──────────────────
    runway_end_grade: CodeTable = _dc.field(default_factory=CodeTable)
    runway_end_zone_fraction: float = 0.25
    #: FAA bounds the end zone at the LESSER of the quarter and this
    #: length; ICAO states the quarter with no absolute bound.
    runway_end_zone_max_length_m: _Optional[float] = None
    #: Code numbers whose end-zone cap applies ONLY to precision
    #: approach Cat II/III runways (ICAO code 3).
    runway_end_grade_precision_only_codes: frozenset = frozenset()
    # ── §4 row 3 — runway maximum grade CHANGE ───────────────────────
    runway_max_grade_change: CodeTable = _dc.field(default_factory=CodeTable)
    # ── §4 row 4 — runway vertical curve ─────────────────────────────
    #: Metres of vertical curve per 1 % of grade change (the repo's
    #: ``RUNWAY_VERTICAL_CURVE_K_M`` unit).
    runway_vertical_curve_k_m: CodeTable = _dc.field(default_factory=CodeTable)
    #: Grade change below which no vertical curve is required
    #: (FAA §3.16.1.1 "0.40 percent", stated for AAC A/B only); a
    #: ``None`` value means the authority grants no such relief and the
    #: curve rule binds at every grade change.
    runway_vertical_curve_min_change: CodeTable = _dc.field(
        default_factory=CodeTable)
    # ── §4 row 5 — runway-strip longitudinal ─────────────────────────
    strip_max_longitudinal_slope: CodeTable = _dc.field(
        default_factory=CodeTable)
    #: §A3(b) — rate of longitudinal slope change on the graded strip,
    #: as grade change per metre.
    strip_arc_rate_per_m: _Optional[float] = None
    strip_arc_rate_provisional: bool = False
    # ── §4 row 6 — graded-strip half-width ───────────────────────────
    strip_half_width_m: CodeTable = _dc.field(default_factory=CodeTable)
    # ── §4 rows 7/8 — strip transverse zones (DEFERRED, see below) ───
    strip_lip_width_m: float = 3.0
    strip_lip_min_down_slope: float = 0.03
    strip_lip_max_down_slope: float = 0.05
    strip_band_min_down_slope: float = 0.015
    strip_band_max_down_slope: CodeTable = _dc.field(
        default_factory=CodeTable)
    # ── §4 row 9 — rising ground beyond the graded strip ─────────────
    ungraded_strip_max_up_slope: float = 0.05
    # ── §4 row 10 — RESA / end-skirt LONGITUDINAL ────────────────────
    #: Length of the FAA near zone beyond the end (``None`` = the
    #: authority states no near zone).
    end_skirt_near_zone_m: _Optional[float] = None
    end_skirt_near_max_down_grade: _Optional[float] = None
    end_skirt_max_down_grade: float = 0.05
    #: Grade change per metre along the end skirt.
    end_skirt_max_grade_change_per_m: _Optional[float] = None
    end_skirt_rate_provisional: bool = False
    # ── §4 row 11 / §A1 — RESA / end-corridor TRANSVERSE ─────────────
    #: ``(min_down, max_down)`` inside the near zone, keyed like the
    #: FAA Table 3-6 S-3 columns; ``None`` = no near-zone distinction.
    resa_transverse_near: _Optional[CodeTable] = None
    resa_transverse_near_max: _Optional[CodeTable] = None
    #: Symmetric ±cap beyond the near zone (and everywhere, for ICAO).
    resa_transverse_max: float = 0.05
    # ── §4 row 13 — taxiway longitudinal ─────────────────────────────
    taxi_max_grade: CodeTable = _dc.field(default_factory=CodeTable)
    # ── §4 row 14 — taxiway transverse ───────────────────────────────
    taxi_transverse_max: CodeTable = _dc.field(default_factory=CodeTable)
    #: RECORDED, NOT BOUND (owner question 5) — the crown minimum.
    taxi_transverse_min: _Optional[float] = None
    runway_transverse_min: _Optional[float] = None
    runway_transverse_max: CodeTable = _dc.field(default_factory=CodeTable)
    # ── §4 row 15/16 — stand + apron ─────────────────────────────────
    stand_max_grade: float = 0.01
    apron_min_drainage_grade: _Optional[float] = None
    apron_max_grade_change: _Optional[float] = None
    # ── §4 row 17 — taxiway strip ────────────────────────────────────
    taxiway_strip_band_min_down_slope: float = 0.015
    taxiway_strip_band_max_down_slope: float = 0.05
    # ── §4 row 18 / §B1 — shoulders ──────────────────────────────────
    #: ``(min, max)`` transverse for a PAVED runway/taxiway shoulder.
    shoulder_transverse_min: _Optional[float] = None
    shoulder_transverse_max: _Optional[float] = None
    #: Mandated paved→unpaved edge drop-off (m) and its tolerance;
    #: ``None`` where the authority mandates flush instead.
    shoulder_edge_dropoff_m: _Optional[float] = None
    shoulder_edge_dropoff_tol_m: _Optional[float] = None
    # ── §4 row 19 / §A4 — radio altimeter operating area ─────────────
    raoa_length_m: _Optional[float] = None
    raoa_half_width_m: _Optional[float] = None
    raoa_max_grade_change_per_m: _Optional[float] = None
    # ── §A2 — ROFA back slope (FAA only) ─────────────────────────────
    #: ADG → run:rise ratio (8 means 8:1, i.e. a 12.5 % maximum rise).
    rofa_back_slope_ratio_by_adg: _Optional[_Mapping[str, float]] = None
    #: ADG → the run (m) over which the back slope is measured.
    rofa_back_slope_run_m_by_adg: _Optional[_Mapping[str, float]] = None
    #: ADG → ROFA half-width (m) from the runway centreline.
    rofa_half_width_m_by_adg: _Optional[_Mapping[str, float]] = None

    # ══════════════════════════════════════════════════════════════════
    # THE FABRIC-MODEL REG SET (W1, 2026-08-08).  Source of values:
    # ``docs/specs/fabric-model-reg-set.md``, every row PV-2026-08-08.
    # Owner law: RULINGS 2026-08-08 "Reg-set rulings" (1-4), "105 m
    # precision strip DROPPED" (which REVERSES the same-day adoption —
    # SPECIFICATION VALUES ONLY), "THE FABRIC MODEL".
    # Spec: ``docs/specs/fabric-phase-b-spec.md`` W1.
    #
    # EVERY field below carries a ``RegEntry`` in ``REG_SET_ENTRIES``
    # (value · citation · authority class · PV date), and a twin asserts
    # that it does — a constant with no provenance record fails the
    # suite rather than shipping as folklore.
    #
    # W1 IS CONSTANTS ONLY.  Where the authority-true value differs from
    # what an emitter reads TODAY the live blended field is left exactly
    # as it was and the authority's own number lands beside it under a
    # distinct name; ``RULESET_W2_FLIPS`` records which flag flipped
    # each consumer, and a twin pins the two halves so neither can
    # drift silently.
    # ══════════════════════════════════════════════════════════════════

    # ── F-1 (R3) — ICAO graded strip is keyed by (code, instrument) ───
    #: Annex 14 §3.4.8 / CS ADR-DSN.B.175(a) — the INSTRUMENT-runway
    #: graded half-width.  ``strip_half_width_m`` above is the
    #: NON-instrument table (§3.4.9), which is what the emitter reads
    #: today; the two differ only at code 1 (40 m vs 30 m).  ``None``
    #: where the authority does not split on instrument status (the FAA
    #: keys AAC × ADG × visibility instead).
    strip_half_width_m_instrument: _Optional[CodeTable] = None

    # ── Q5 — the 105 m precision-approach strip: NOT ENCODED ──────────
    # RULINGS 2026-08-08 "105 m precision strip DROPPED (owner;
    # supersedes the same-day adoption)".  Owner, on learning the 105 m
    # has no FAA anchor: "If there's no FAA citation for the 105 m
    # precision strip, we can drop it as well."  The guidance adoption
    # is REVERSED on both rulesets — SPECIFICATION VALUES ONLY, and the
    # Annex 14 §3.4.8 Note stays recorded in
    # docs/specs/fabric-model-reg-set.md §2.1 as UNADOPTED guidance.
    # Consistent with rulings 1 and 4 of the same day: shape nothing the
    # specification does not mandate.  Deliberately NO field here — a
    # None field would still be a place for the value to creep back.

    # ── Reg-set ruling 1 — the graded-strip mandatory DOWN ────────────
    #: Whether THIS authority mandates a downward fall across the graded
    #: strip.  FAA: yes, Table 3-6 S-3's 1.5 % floor (a Standard).
    #: ICAO: NO — §3.4.15 / B.185(a) state a ceiling and the 3 m lip
    #: only.  Ruling 1 DROPS the blended fall on the ICAO ruleset,
    #: flagged PROVISIONAL (revisit at the owner's sim look).
    strip_band_mandatory_down: bool = True
    #: The authority's OWN zone-2 minimum fall (``None`` = none stated).
    #: NOT the same field as ``strip_band_min_down_slope``, which is the
    #: LIVE BLEND the emitter still reads — see the W2 flip list.
    strip_band_min_down_slope_authority: _Optional[float] = None
    #: True where dropping/keeping the fall is the owner's PROVISIONAL
    #: call rather than the authority's own text.
    strip_band_drop_provisional: bool = False

    # ── F-10 — the TWO lip families ───────────────────────────────────
    # ``strip_lip_*`` above is the RUNWAY-edge lip (Annex 14 §3.4.15
    # final clause; AC Fig. 3-33 Detail A note 2 — 3 m at 3-5 %).  The
    # taxiway/taxilane/apron edge is a DIFFERENT band and the repo
    # collapsed the two; these fields carry the second family.
    #: FAA ¶4.14.2 Standards item 4: "5 ±0.5 percent … for a minimum
    #: distance of 10 feet (3 m)" ⇒ 4.5-5.5 % over 3 m at ANY
    #: paved→unpaved edge (taxiway, taxilane, apron).  ICAO: ``None`` —
    #: §3.11.5 / D.330(b) state flush + caps and NO lip (absence
    #: verified by full read), so the ICAO taxiway lip is unsourced.
    taxiway_lip_width_m: _Optional[float] = None
    taxiway_lip_min_down_slope: _Optional[float] = None
    taxiway_lip_max_down_slope: _Optional[float] = None
    #: ¶4.14.2 item 5 states the TSA band "except as noted in
    #: subparagraph 4 above" — the lip is CARVED OUT of the strip band,
    #: a near-zone/far-zone pair exactly like the RSA's, never an
    #: alternative to it.
    taxiway_lip_carved_out_of_band: bool = False

    # ── R24 — TOFA back slope (FAA only, new this round) ──────────────
    #: AC ¶4.14.2 Standards item 6b + Figure 4-29: a taxiway/taxilane
    #: object free area back slope, where one is necessary, is ≤4:1
    #: (run:rise ⇒ a 25 % maximum rise).  A CEILING (cut), never a
    #: mandate to shape — same discipline as R10/R22.  ``None`` under
    #: ICAO, which has no object-free-area family (its analogue is
    #: §3.11.6, already ``ungraded_strip_max_up_slope``).
    #: The TOFA's own transverse (side) gradient is QUALITATIVE in the
    #: AC — ¶4.14.2 item 6a asks only for "positive drainage away from
    #: the TSA", no number, unlike the runway ROFA's S-4.  That absence
    #: is recorded in ``REG_SET_ENTRIES`` rather than as a field: the
    #: registry carries BOUNDS, and a named side-slope field here would
    #: read as one (the S-4 exemption twin polices exactly that).
    tofa_back_slope_ratio: _Optional[float] = None

    # ── R20 / reg-set ruling 2 — the taxiway cross-fall MINIMUM ───────
    #: True where ``taxi_transverse_min`` is a repo HOUSE CONSTANT
    #: rather than that authority's own number.  ICAO states NO taxiway
    #: minimum anywhere (§3.9.11 / D.280(b) are ceiling-only); ruling 2
    #: adopts the FAA 1.0 % as a named PROVISIONAL house constant
    #: satisfying "sufficient to prevent the accumulation of water",
    #: with the ICAO text quoted at the construction site.
    taxi_transverse_min_provisional: bool = False
    #: The AC states the 1.0-1.5 % cross-fall under *Standards*
    #: (¶4.14.2 item 1a) but the CENTRE CROWN only under *Recommended
    #: Practices* (item 2, "the ideal configuration").  So the MINIMUM
    #: is primary-sourced and bindable; the crown FORM is not.  W2 binds
    #: the minimum and must not infer the crown from it.
    taxi_crown_form_binding: bool = False

    # ── F-11 / §4.4 — taxiway shoulders ───────────────────────────────
    #: AC Table 4-2 (¶4.13.1 item 1): shoulder width per side keyed by
    #: TAXIWAY DESIGN GROUP, not ADG — the repo carried it as ADG.
    taxiway_shoulder_width_m_by_tdg: _Optional[_Mapping[str, float]] = None
    #: Table 4-2 fn 3: 40 ft (12.2 m) where the most demanding aircraft
    #: has four engines and is TDG 6.
    taxiway_shoulder_width_m_tdg6_four_engine: _Optional[float] = None
    #: ¶4.13.1 Standards item 2 — PROVISION stays ADG-keyed: paved
    #: shoulders for ADG-IV and larger.  Width TDG, provision ADG.
    taxiway_shoulder_paved_from_adg: _Optional[str] = None
    #: ICAO §3.10.1 / CS ADR-DSN.D.305(a) give no per-side width at all,
    #: only an OVERALL taxiway-plus-shoulders width by code letter.
    taxiway_plus_shoulders_total_width_m: _Optional[
        _Mapping[str, float]] = None

    # ── R11 / F-12 — the RESA / RSA end corridor, per source ──────────
    #: Where this authority MEASURES the end corridor from.
    #: ``"strip_end"`` (ICAO §3.5.3 — the strip itself already runs
    #: beyond the runway end) or ``"runway_or_stopway_end"``
    #: (AC App. G fn 9).  Reg-set ruling 3: fix both per source.
    resa_length_datum: _Optional[str] = None
    #: ICAO §3.4.2 — how far the STRIP extends beyond the runway/stopway
    #: end, by code number.  This is the ICAO datum's offset.
    strip_beyond_end_m: _Optional[CodeTable] = None
    #: Annex 14 §3.4.2 gives 30 m at code 1 NON-instrument and 60 m at
    #: code 1 instrument; the table above is the non-instrument reading.
    strip_beyond_end_m_instrument: _Optional[CodeTable] = None
    #: ICAO §3.5.3 (**shall**) — the hard floor, measured from the datum.
    resa_length_min_m: _Optional[float] = None
    #: ICAO §3.5.4 (recommendation), NON-instrument runways; the FAA
    #: publishes no separate "recommended" length (App. G values are
    #: Standards, and the only relief is fn 10's EMAS shortening).
    resa_length_recommended_m: _Optional[CodeTable] = None
    #: §3.5.4 again, INSTRUMENT runways — 120 m at code 1/2 where the
    #: non-instrument recommendation is 30 m.
    resa_length_recommended_m_instrument: _Optional[CodeTable] = None
    #: FAA only: the per-end Appendix G length is a FUNCTION of
    #: (RDC, visibility minimum, vertical guidance, stopway), not a
    #: constant — see :func:`faa_rsa_end_length_m`.  This flag records
    #: that the function, not a flattened number, is the law here.
    resa_length_is_per_end_function: bool = False


# ── ADG ↔ ICAO code-letter proxy ──────────────────────────────────────
# FAA keys its object-free-area and design-group tables by Airplane
# Design Group (I..VI); the repo carries the ICAO code LETTER.  The
# mapping A↔I, B↔II, C↔III, D↔IV, E↔V, F↔VI is already the repo's own
# (``TAIL_HEIGHT_BY_CODE_LETTER`` Table 1-1 note); the ADG tables below
# are therefore stored RE-KEYED BY LETTER so no law site has to convert.
ADG_BY_CODE_LETTER = {
    "A": "I", "B": "II", "C": "III", "D": "IV", "E": "V", "F": "VI",
}


def _by_adg(**kw) -> dict:
    """ADG-keyed table written in letter space (A..F) so it can be read
    with the repo's own code letter — see ``ADG_BY_CODE_LETTER``."""
    return {letter: kw[ADG_BY_CODE_LETTER[letter]]
            for letter in ADG_BY_CODE_LETTER}


# ══════════════════════════════════════════════════════════════════════
# FAA APPENDIX G — THE THREE-AXIS MATRIX (reg-set F-9 / F-12, W1)
# ══════════════════════════════════════════════════════════════════════
#
# Source: docs/specs/fabric-model-reg-set.md §2.1, §3, §3.1 — read off
# AC 150/5300-13B Chg 1 (w/ errata) Appendix G Tables G-1 … G-12 and
# footnotes 9-14, PRIMARY-VERIFIED 2026-08-08.
#
# THE DEFECT THIS CLOSES (F-9): Appendix G is keyed on THREE axes —
# AAC group (A/B vs C/D/E) × ADG (I…VI) × VISIBILITY MINIMUM — and the
# repo carried a single column.  Two consequences, both primary-verified:
# A/B-III (300 ft) and A/B-IV (500 ft) were missing outright, and the
# visibility axis was absent (at minimums lower than 3/4 mile the RSA
# widens to 300 ft for A/B-I and A/B-II and 400 ft for A/B-III; C/D/E is
# flat at 500 ft across all four columns, which is why the omission has
# never shown at KCLT).  "Not a wrong number — a missing axis."
#
# UNITS: feet are the AC's own; metres are ``ft × 0.3048`` rounded to
# 0.1 m, which is exactly how the repo's carried half-widths were
# written (a twin pins each carried value against this derivation, so
# the matrix REPLACES the literals rather than duplicating them).

#: The AC's four approach-visibility columns, in table order.  The
#: builder has no per-end visibility minimum today, so every legacy
#: accessor takes ``FAA_VISIBILITY_DEFAULT`` — recorded, never silently
#: widened.
FAA_VISIBILITY_MINIMA = ("visual", "ge_1mi", "ge_3_4mi", "lt_3_4mi")
FAA_VISIBILITY_DEFAULT = "ge_3_4mi"

#: The AAC groups the Appendix G tables split on.
FAA_AAC_GROUPS = ("A/B", "C/D/E")
FAA_ADG_NUMERALS = ("I", "II", "III", "IV", "V", "VI")

_FT_M = 0.3048


def _ft_cols(visual, ge_1mi, ge_3_4mi, lt_3_4mi) -> dict:
    """One Appendix G row, written in the AC's own four columns."""
    return {"visual": visual, "ge_1mi": ge_1mi,
            "ge_3_4mi": ge_3_4mi, "lt_3_4mi": lt_3_4mi}


def _ft_flat(ft) -> dict:
    """An Appendix G row whose value does not vary with visibility."""
    return _ft_cols(ft, ft, ft, ft)


#: RDC → visibility column → RSA WIDTH in feet (App. G dim **C**).
#: G-1/G-2 A/B-I 120 ft; G-3/G-4 A/B-II 150 ft; G-5 A/B-III 300 ft;
#: G-6 A/B-IV 500 ft; G-7…G-12 C/D/E-I…VI 500 ft.  fn 13: 400 ft is
#: permissible for C/D/E-I and C/D/E-II where 500 ft "is not practical"
#: — a RELIEF, not a value, so it is recorded in ``REG_SET_ENTRIES``
#: and never taken automatically.
FAA_RSA_WIDTH_FT_BY_RDC = {
    ("A/B", "I"): _ft_cols(120, 120, 120, 300),
    ("A/B", "II"): _ft_cols(150, 150, 150, 300),
    ("A/B", "III"): _ft_cols(300, 300, 300, 400),
    ("A/B", "IV"): _ft_flat(500),
    ("C/D/E", "I"): _ft_flat(500),
    ("C/D/E", "II"): _ft_flat(500),
    ("C/D/E", "III"): _ft_flat(500),
    ("C/D/E", "IV"): _ft_flat(500),
    ("C/D/E", "V"): _ft_flat(500),
    ("C/D/E", "VI"): _ft_flat(500),
}

#: RDC → visibility column → ROFA WIDTH in feet (App. G dim **Q**).
#: 400 ft A/B-I, 500 ft A/B-II, 800 ft everywhere else, and 800 ft in
#: every table's <3/4-mile column.  The A/B-I SMALL-AIRCRAFT table
#: (G-1) is 250 ft — see ``FAA_ROFA_WIDTH_FT_SMALL_AIRCRAFT``.
FAA_ROFA_WIDTH_FT_BY_RDC = {
    ("A/B", "I"): _ft_cols(400, 400, 400, 800),
    ("A/B", "II"): _ft_cols(500, 500, 500, 800),
    ("A/B", "III"): _ft_flat(800),
    ("A/B", "IV"): _ft_flat(800),
    ("C/D/E", "I"): _ft_flat(800),
    ("C/D/E", "II"): _ft_flat(800),
    ("C/D/E", "III"): _ft_flat(800),
    ("C/D/E", "IV"): _ft_flat(800),
    ("C/D/E", "V"): _ft_flat(800),
    ("C/D/E", "VI"): _ft_flat(800),
}

#: Table G-1 (A/B-I **small aircraft** exclusively) — the one row whose
#: ROFA width differs from its non-small twin.  The reg-set table
#: records no separate RSA width for the small-aircraft tables, so none
#: is invented here (a value the verified table does not state would be
#: MINTED).
FAA_ROFA_WIDTH_FT_SMALL_AIRCRAFT = {("A/B", "I"): _ft_cols(250, 250, 250, 800)}

#: RDC → visibility column → **R**, RSA/ROFA length BEYOND the
#: departure end, in feet.  Per runway END (App. G; the ROFA's dim R is
#: identical to the RSA's in all twelve tables).
FAA_RSA_LENGTH_BEYOND_END_FT_BY_RDC = {
    ("A/B", "I", True): _ft_cols(240, 240, 240, 600),      # G-1, small
    ("A/B", "I", False): _ft_cols(240, 240, 240, 600),     # G-2
    ("A/B", "II", True): _ft_cols(300, 300, 300, 600),     # G-3, small
    ("A/B", "II", False): _ft_cols(300, 300, 300, 600),    # G-4
    ("A/B", "III", False): _ft_cols(600, 600, 600, 800),   # G-5
    ("A/B", "IV", False): _ft_flat(1000),                  # G-6
    ("C/D/E", "I", False): _ft_flat(1000),                 # G-7
    ("C/D/E", "II", False): _ft_flat(1000),                # G-8
    ("C/D/E", "III", False): _ft_flat(1000),               # G-9
    ("C/D/E", "IV", False): _ft_flat(1000),                # G-10
    ("C/D/E", "V", False): _ft_flat(1000),                 # G-11
    ("C/D/E", "VI", False): _ft_flat(1000),                # G-12
}

#: RDC → visibility column → **P**, RSA length PRIOR TO THRESHOLD, in
#: feet.  App. G **fn 11**: this value applies only where that runway
#: end has electronic or visual vertical guidance (ILS, GLS, LPV, VNAV,
#: RNP lines of minima; PAPI or VASI); with no such guidance the end
#: takes the "beyond departure end" value instead.
FAA_RSA_LENGTH_PRIOR_TO_THRESHOLD_FT_BY_RDC = {
    ("A/B", "I", True): _ft_cols(240, 240, 240, 600),
    ("A/B", "I", False): _ft_cols(240, 240, 240, 600),
    ("A/B", "II", True): _ft_cols(300, 300, 300, 600),
    ("A/B", "II", False): _ft_cols(300, 300, 300, 600),
    ("A/B", "III", False): _ft_flat(600),
    ("A/B", "IV", False): _ft_flat(600),
    ("C/D/E", "I", False): _ft_flat(600),
    ("C/D/E", "II", False): _ft_flat(600),
    ("C/D/E", "III", False): _ft_flat(600),
    ("C/D/E", "IV", False): _ft_flat(600),
    ("C/D/E", "V", False): _ft_flat(600),
    ("C/D/E", "VI", False): _ft_flat(600),
}

#: The repo's code LETTER is a SIZE proxy; this is the RDC row it reads
#: as.  A narrow runway (letter A/B) is a light-aircraft runway and
#: takes the A/B column at its own ADG; letters C-F take the C/D/E
#: column, which is identical (500 ft RSA / 800 ft ROFA) for every ADG.
#: The A/B-III and A/B-IV rows F-9 restores are NOT reachable through
#: this proxy — they need a real RDC, which is why the matrix above is
#: keyed on the RDC and the proxy is only a view of it.
FAA_RDC_BY_CODE_LETTER = {
    "A": ("A/B", "I"), "B": ("A/B", "II"),
    "C": ("C/D/E", "III"), "D": ("C/D/E", "IV"),
    "E": ("C/D/E", "V"), "F": ("C/D/E", "VI"),
}


def _faa_visibility_key(visibility_minimum=None) -> str:
    """Normalise a visibility-minimum key, defaulting to the column the
    builder takes when it has no per-end minimum."""
    key = str(visibility_minimum or FAA_VISIBILITY_DEFAULT)
    if key not in FAA_VISIBILITY_MINIMA:
        raise ValueError(
            f"unknown FAA visibility minimum {visibility_minimum!r} "
            f"(known: {list(FAA_VISIBILITY_MINIMA)})")
    return key


def _faa_rdc_key(aac_group, adg) -> tuple:
    key = (str(aac_group), str(adg).upper())
    if key not in FAA_RSA_WIDTH_FT_BY_RDC:
        raise ValueError(
            f"unknown FAA runway design code {key!r} (known: "
            f"{sorted(FAA_RSA_WIDTH_FT_BY_RDC)})")
    return key


def faa_rsa_width_ft(aac_group, adg, visibility_minimum=None) -> float:
    """App. G dim **C** — full RSA width in FEET for one RDC and one
    visibility column (F-9's three axes)."""
    return FAA_RSA_WIDTH_FT_BY_RDC[_faa_rdc_key(aac_group, adg)][
        _faa_visibility_key(visibility_minimum)]


def faa_rsa_half_width_m(aac_group, adg, visibility_minimum=None) -> float:
    """App. G dim **C**, halved and in metres — the graded-strip / RSA
    half-width from the runway centreline."""
    return round(faa_rsa_width_ft(aac_group, adg, visibility_minimum)
                 * _FT_M / 2.0, 1)


def faa_rofa_width_ft(aac_group, adg, visibility_minimum=None,
                      small_aircraft: bool = False) -> float:
    """App. G dim **Q** — full ROFA width in FEET.  ``small_aircraft``
    selects the G-1 (A/B-I, small aircraft exclusively) row."""
    key = _faa_rdc_key(aac_group, adg)
    col = _faa_visibility_key(visibility_minimum)
    if small_aircraft and key in FAA_ROFA_WIDTH_FT_SMALL_AIRCRAFT:
        return FAA_ROFA_WIDTH_FT_SMALL_AIRCRAFT[key][col]
    return FAA_ROFA_WIDTH_FT_BY_RDC[key][col]


def faa_rofa_half_width_m(aac_group, adg, visibility_minimum=None,
                          small_aircraft: bool = False) -> float:
    """App. G dim **Q**, halved and in metres."""
    return round(faa_rofa_width_ft(aac_group, adg, visibility_minimum,
                                   small_aircraft) * _FT_M / 2.0, 1)


def faa_rsa_end_length_m(aac_group, adg, *, visibility_minimum=None,
                         vertical_guidance: bool = False,
                         small_aircraft: bool = False) -> float:
    """The RSA length beyond ONE runway end, in metres — App. G dims
    **R** / **P** (reg-set §3.1, F-12).

    This is a FUNCTION, never a flattened constant: the FAA end-corridor
    length depends on (a) the runway design code, (b) that end's
    approach VISIBILITY MINIMUM and (c) whether that end has vertical
    guidance.  CIFP already gives the builder approach type per end
    (RULINGS "Instrument truth is law", 2026-08-06), so key (c) and most
    of (b) are available without new data.

    App. G **fn 11** is the dispatch: dim P ("length prior to
    threshold") applies only where that end is equipped with electronic
    or visual vertical guidance — ILS, GLS, LPV, VNAV and RNP lines of
    minima give electronic vertical guidance, a PAPI or VASI visual —
    and "if there is no such guidance for that runway, use the value for
    'length beyond departure end'".

    NOT the datum.  Where the corridor STARTS is fn 9, encoded by
    :func:`faa_rsa_end_datum_offset_m`; ``vertical_guidance`` and
    ``stopway`` are independent keys and must not be conflated.
    """
    key = (*_faa_rdc_key(aac_group, adg), bool(small_aircraft))
    table = (FAA_RSA_LENGTH_PRIOR_TO_THRESHOLD_FT_BY_RDC if vertical_guidance
             else FAA_RSA_LENGTH_BEYOND_END_FT_BY_RDC)
    if key not in table:
        key = (key[0], key[1], False)     # no separate small-aircraft row
    return round(table[key][_faa_visibility_key(visibility_minimum)]
                 * _FT_M, 1)


def faa_rsa_end_datum_offset_m(stopway_length_m=0.0) -> float:
    """App. G **fn 9**, verbatim: "The RSA length beyond the runway end
    begins at the runway end when a stopway is not present.  When a
    stopway is present, the length begins at the stopway end."

    So the corridor's datum sits ``stopway_length_m`` past the runway
    end — the FAA's per-source datum under reg-set ruling 3, against
    ICAO's strip-end datum (§3.5.3)."""
    return max(0.0, float(stopway_length_m or 0.0))


def faa_rsa_governed_length_beyond_runway_end_m(
        aac_group, adg, *, visibility_minimum=None,
        vertical_guidance: bool = False, small_aircraft: bool = False,
        stopway_length_m=0.0) -> float:
    """The whole FAA end corridor measured from the RUNWAY end: the fn-9
    datum offset plus the fn-11 per-end length.  One reader, so an
    emitter and a validator cannot disagree about where the corridor
    starts or how long it is."""
    return (faa_rsa_end_datum_offset_m(stopway_length_m)
            + faa_rsa_end_length_m(
                aac_group, adg, visibility_minimum=visibility_minimum,
                vertical_guidance=vertical_guidance,
                small_aircraft=small_aircraft))


# ── FAA taxiway shoulder widths — Table 4-2, keyed by TDG (F-11) ──────
# The AC keys taxiway SHOULDER WIDTH by TAXIWAY DESIGN GROUP; the repo
# carried it as ADG.  PROVISION stays ADG-keyed (¶4.13.1 Standards item
# 2: paved shoulders for ADG-IV and larger), so the two axes are kept
# apart here rather than blended into one table.
FAA_TAXIWAY_SHOULDER_WIDTH_FT_BY_TDG = {
    "1A": 10, "1B": 10,
    "2A": 15, "2B": 15,
    "3": 20, "4": 20,
    "5": 30, "6": 30,
}
#: Table 4-2 fn 3 — four-engine aircraft at TDG 6.
FAA_TAXIWAY_SHOULDER_WIDTH_FT_TDG6_FOUR_ENGINE = 40
FAA_TAXIWAY_SHOULDER_WIDTH_M_BY_TDG = {
    tdg: round(ft * _FT_M, 1)
    for tdg, ft in FAA_TAXIWAY_SHOULDER_WIDTH_FT_BY_TDG.items()
}
FAA_TAXIWAY_SHOULDER_WIDTH_M_TDG6_FOUR_ENGINE = round(
    FAA_TAXIWAY_SHOULDER_WIDTH_FT_TDG6_FOUR_ENGINE * _FT_M, 1)

#: ICAO §3.10.1 / CS ADR-DSN.D.305(a) — OVERALL taxiway-plus-shoulders
#: width by code letter.  ICAO states no per-side shoulder width, so the
#: two authorities are not interconvertible here either.
ICAO_TAXIWAY_PLUS_SHOULDERS_TOTAL_WIDTH_M = {
    "C": 25.0, "D": 34.0, "E": 38.0, "F": 44.0,
}


# ══════════════════════════════════════════════════════════════════════
# ICAO / EASA — Annex 14 Volume I (incl. Amdt 18) + CS-ADR-DSN Issue 7
# ══════════════════════════════════════════════════════════════════════
ICAO_RULESET = Ruleset(
    key="icao",
    name="ICAO Annex 14 Vol I / EASA CS-ADR-DSN",
    authority="ICAO",

    # §3.1.14: "1.25 per cent where the code number is 4 … 1.5 per cent
    # where the code number is 3 … 2 per cent where the code number is
    # 1 or 2".  PRIMARY-VERIFIED (annex14_bazl.txt §3.1.14).  This is
    # the largest surface change phase B lands: code-4 runways at
    # HECA / SPJC / CYXY tighten 1.5 % → 1.25 % and their profiles
    # re-solve within the runway-flex law (CIFP thresholds immovable).
    runway_max_grade=CodeTable(
        by_code={1: 0.020, 2: 0.020, 3: 0.015, 4: 0.0125},
        default=0.0125),

    # §3.1.14 same paragraph: the 0.8 % first/last-quarter limit applies
    # at code 4 unconditionally, and at code 3 ONLY "for the first and
    # last quarter of the length of a precision approach runway category
    # II or III".  Code 1-2: no end-zone rule at all (None).
    runway_end_grade=CodeTable(
        by_code={1: None, 2: None, 3: 0.008, 4: 0.008}),
    runway_end_zone_max_length_m=None,          # ICAO states no cap
    runway_end_grade_precision_only_codes=frozenset({3}),

    # §3.1.15: slope change ≤1.5 % (code 3-4) / 2 % (code 1-2).
    runway_max_grade_change=CodeTable(
        by_code={1: 0.020, 2: 0.020, 3: 0.015, 4: 0.015},
        default=0.015),

    # §3.1.16: rate of change ≤0.1 %/30 m (code 4), 0.2 %/30 m (code 3),
    # 0.4 %/30 m (code 1-2) → metres of curve per 1 % = 30/0.1 = 300,
    # 30/0.2 = 150, 30/0.4 = 75.  ICAO gives no "below X % no curve"
    # relief, so ``runway_vertical_curve_min_change`` stays None.
    runway_vertical_curve_k_m=CodeTable(
        by_code={1: 75.0, 2: 75.0, 3: 150.0, 4: 300.0}, default=300.0),
    runway_vertical_curve_min_change=CodeTable(default=None),

    # §3.4.13: strip longitudinal ≤1.5 % (code 4), 1.75 % (code 3),
    # 2 % (code 1-2).  This is the repo's live blended table.
    strip_max_longitudinal_slope=CodeTable(
        by_code=dict(RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_BY_CODE),
        default=0.015),
    # §3.4.14 is QUALITATIVE ("Slope changes … should be as gradual as
    # practicable and abrupt changes or sudden reversals of slopes
    # avoided") — no number.  DECIDE-AND-NOTE (owner question 2, spec
    # §10.2): operationalized at the FAA beyond-ends rate ±2 % per
    # 30.5 m (AC §3.16.5 item 5).  Flagged provisional so the report and
    # the twin can both see it is a repo choice, not a citation.
    strip_arc_rate_per_m=0.02 / 30.5,
    strip_arc_rate_provisional=True,

    # §3.4.8-3.4.9 frame (and the repo's live table): graded strip half-width
    # 30 / 40 / 75 / 75 m by code number.
    strip_half_width_m=CodeTable(
        by_code=dict(RUNWAY_STRIP_HALF_WIDTH_BY_CODE), default=75.0),

    # ROWS 7/8 — DEFERRED BY OWNER QUESTION (spec §5 last bullet, §10.1).
    # ICAO §3.4.15 caps the graded-strip transverse at 2.5 % (code 3-4) /
    # 3 % (code 1-2) and MANDATES nothing downward except the first 3 m
    # ("should be negative … and may be as great as 5 per cent").  The
    # owner's 2026-07-08 ruling 1 (enforce the FAA mandatory-DOWN band
    # globally) was premised on ONE blended ruleset; under jurisdictional
    # fidelity it may or may not survive.  UNTIL THE OWNER ANSWERS, BOTH
    # RULESETS KEEP THE BLENDED MANDATORY-DOWN VALUES — the deferral is
    # visible law here, not silent drift.
    strip_lip_width_m=ADJACENT_GROUND_LIP_WIDTH_M,
    strip_lip_min_down_slope=ADJACENT_GROUND_LIP_MIN_DOWN_SLOPE,
    strip_lip_max_down_slope=ADJACENT_GROUND_LIP_MAX_DOWN_SLOPE,
    strip_band_min_down_slope=RUNWAY_STRIP_BAND_MIN_DOWN_SLOPE,
    strip_band_max_down_slope=CodeTable(
        by_code=dict(RUNWAY_STRIP_BAND_MAX_DOWN_SLOPE_BY_CODE),
        default=0.03),

    # §3.4.16 / §3.11.6: beyond the graded portion, rising ground ≤5 %.
    ungraded_strip_max_up_slope=ADJACENT_GROUND_UNGRADED_STRIP_MAX_UP_SLOPE,

    # §3.5.10: RESA longitudinal "should not exceed a downward slope of
    # 5 per cent"; slope changes "as gradual as practicable" — NO near
    # zone, NO numeric rate.  The rate is the same provisional
    # operationalization as the strip arc (owner question 2).
    end_skirt_near_zone_m=None,
    end_skirt_near_max_down_grade=None,
    end_skirt_max_down_grade=0.05,
    end_skirt_max_grade_change_per_m=0.02 / 30.5,
    end_skirt_rate_provisional=True,

    # §3.5.11: RESA transverse "should not exceed an upward or downward
    # slope of 5 per cent" — one symmetric cap, no near-zone column.
    resa_transverse_near=None,
    resa_transverse_near_max=None,
    resa_transverse_max=0.05,

    # §3.9.8: taxiway longitudinal 1.5 % (C-F) / 3 % (A-B).
    taxi_max_grade=CodeTable(
        by_letter=_letters(narrow=TAXI_MAX_GRADE_NARROW,
                           wide=TAXI_MAX_GRADE),
        default=TAXI_MAX_GRADE),
    # §3.9.11: taxiway transverse 1.5 % (C-F) / 2 % (A-B).
    taxi_transverse_max=CodeTable(
        by_letter=_letters(narrow=TAXI_MAX_TRANSVERSE_NARROW,
                           wide=TAXI_MAX_GRADE),
        default=TAXI_MAX_GRADE),
    # RECORDED, NOT BOUND (owner question 5).  §3.9.11 states no taxiway
    # minimum; §3.1.19 states the RUNWAY transverse "should not exceed
    # 1.5 per cent or 2 per cent, as applicable, nor be less than 1 per
    # cent except at runway or taxiway intersections".
    # 2026-08-08 (reg-set ruling 2, W1): the taxiway field is no longer
    # None — it carries 1.0 % as a NAMED PROVISIONAL HOUSE CONSTANT.
    # The ICAO clause it stands in for is quoted at the reg-set block
    # further down, together with the provisional flag; the value stays
    # RECORDED, NOT BOUND (``CROWN_MINIMUM_BOUND_TAXIWAYS`` is False),
    # so nothing in the emitter or the census reads it yet.
    taxi_transverse_min=0.010,
    runway_transverse_min=0.010,
    runway_transverse_max=CodeTable(
        by_letter=_letters(narrow=0.020, wide=0.015), default=0.015),

    # §3.13.5: "On an aircraft stand the maximum slope should not exceed
    # 1 per cent."
    stand_max_grade=0.01,
    # §3.13.4 is QUALITATIVE ("sufficient to prevent accumulation of
    # water … kept as level as drainage requirements permit") — there is
    # NO numeric ICAO apron minimum.  A number here would be MINTED, not
    # cited, so the field stays None and the §B3 apron law is a no-op at
    # ICAO airports (jurisdictional fidelity).
    apron_min_drainage_grade=None,
    apron_max_grade_change=None,

    # §3.11.5: taxiway strip graded portion, upward transverse ≤2.5 %
    # (C-F) / 3 % (A-B), downward ≤5 %.  Live blended values (the
    # mandatory-down minimum rides owner question 1 with rows 7/8).
    taxiway_strip_band_min_down_slope=TAXIWAY_STRIP_BAND_MIN_DOWN_SLOPE,
    taxiway_strip_band_max_down_slope=TAXIWAY_STRIP_BAND_MAX_DOWN_SLOPE,

    # §3.2.3: "The surface of the shoulder that abuts the runway should
    # be flush with the surface of the runway and its transverse slope
    # should not exceed 2.5 per cent."  FLUSH ⇒ no mandated drop-off and
    # no minimum; §3.10 gives taxiway shoulders width/strength only, so
    # a taxiway shoulder rides the same flush + strip-band law.
    shoulder_transverse_min=None,
    shoulder_transverse_max=0.025,
    shoulder_edge_dropoff_m=None,
    shoulder_edge_dropoff_tol_m=None,

    # §3.8 — RADIO ALTIMETER OPERATING AREA.  §3.8.2 "at least 300 m"
    # before the threshold; §3.8.3 "60 m" each side of the extended
    # centre line (the 30 m aeronautical-study reduction is NOT taken —
    # it requires a study this builder cannot perform); §3.8.4 "The rate
    # of change between two consecutive slopes should not exceed 2 per
    # cent per 30 m".  CS ADR-DSN.B.205 corroborates verbatim.
    raoa_length_m=300.0,
    raoa_half_width_m=60.0,
    raoa_max_grade_change_per_m=0.02 / 30.0,

    # ICAO has no runway object free area; the analogous rising-ground
    # limit is §3.4.16, already ``ungraded_strip_max_up_slope`` above.
    rofa_back_slope_ratio_by_adg=None,
    rofa_back_slope_run_m_by_adg=None,
    rofa_half_width_m_by_adg=None,

    # ══════════════════════════════════════════════════════════════════
    # THE FABRIC-MODEL REG SET — ICAO side (W1, PV-2026-08-08)
    # ══════════════════════════════════════════════════════════════════

    # F-1 (R3).  ``strip_half_width_m`` above is Annex 14 §3.4.9, the
    # NON-INSTRUMENT table {1: 30, 2: 40, 3: 75, 4: 75}.  §3.4.8 / CS
    # ADR-DSN.B.175(a) give the INSTRUMENT-runway graded half-width, and
    # it is 40 m at CODE 1, not 30 m.  Encoded, not yet consumed: the
    # emitter still reads the non-instrument table (W2 flip list), and
    # the split affects code-1 instrument runways only — none in the
    # five-airport battery, so it is a correctness fix, not a mover.
    strip_half_width_m_instrument=CodeTable(
        by_code={1: 40.0, 2: 40.0, 3: 75.0, 4: 75.0}, default=75.0),

    # Q5 — the 105 m precision-approach graded half-width is NOT
    # encoded.  Annex 14 §3.4.8 Note + Attachment A §9 and EASA GM1
    # ADR-DSN.B.175(a) Fig. GM-B-4 describe 105 m tapering to 75 m over
    # the last 150 m at each end, but it is GUIDANCE, not specification,
    # and the owner's same-day adoption was REVERSED (RULINGS
    # 2026-08-08 "105 m precision strip DROPPED").  Recorded as
    # unadopted guidance in the reg-set table only.

    # Reg-set ruling 1 — the graded-strip mandatory DOWN is DROPPED on
    # the ICAO ruleset, flagged PROVISIONAL.  Annex 14 §3.4.15 and CS
    # ADR-DSN.B.185(a) state a transverse slope "adequate to prevent the
    # accumulation of water on the surface but should not exceed" 2.5 %
    # (code 3/4) / 3 % (code 1/2) — a CEILING and the 3 m negative lip,
    # and NO minimum anywhere (F-2).  The 1.5 % floor the repo carries
    # on both rulesets is FAA Table 3-6 S-3.  Owner: revisit at the sim
    # look at a strip without the band.
    strip_band_mandatory_down=False,
    strip_band_min_down_slope_authority=None,
    strip_band_drop_provisional=True,

    # F-10 / F-3 — the ICAO taxiway-strip clause (§3.11.5 / CS
    # ADR-DSN.D.330(b)) states flush at the edge, an upward cap and a
    # 5 % downward cap, and NO lip.  Absence verified by full read, so
    # the ICAO taxiway lip the repo applies today is UNSOURCED.
    taxiway_lip_width_m=None,
    taxiway_lip_min_down_slope=None,
    taxiway_lip_max_down_slope=None,
    taxiway_lip_carved_out_of_band=False,

    # R24 — no ICAO taxiway object free area.  §3.11.6 / D.330(c) cap
    # ground beyond the graded portion at 5 % up or down, which is
    # already ``ungraded_strip_max_up_slope``.
    tofa_back_slope_ratio=None,

    # R20 / reg-set ruling 2 — the taxiway cross-fall MINIMUM.  ICAO
    # states NONE.  Annex 14 8th ed. §3.9.11 (and CS ADR-DSN.D.280(b)),
    # verbatim, is the clause the house constant stands in for: the
    # transverse slope "should be sufficient to prevent the accumulation
    # of water on the surface of the taxiway but should not exceed"
    # 1.5 per cent (code letter C, D, E, F) or 2 per cent (A, B).  NO
    # MINIMUM IS STATED ANYWHERE IN THE ICAO OR EASA TEXT, and no crown
    # is mandated.  The owner took reading (b) of Q2: the FAA's 1.0 %
    # becomes a named PROVISIONAL HOUSE CONSTANT here — house, not
    # cited; a future ICAO amendment stating a real floor REPLACES it
    # rather than merely re-blessing it.  1.0 % sits inside the ICAO
    # 1.5 % ceiling with 0.5 pp of headroom.
    # (The 0.010 itself is set above, beside ``runway_transverse_min``,
    # where the recorded-not-bound family already lives — one field, one
    # assignment.)
    taxi_transverse_min_provisional=True,
    taxi_crown_form_binding=False,

    # F-11 / §4.4 — ICAO gives taxiway shoulders width, erosion
    # resistance and strength only, as an OVERALL taxiway-plus-shoulders
    # width by code letter (§3.10.1 / CS ADR-DSN.D.305(a)); there is no
    # per-side width and no slope number (§3.10.1-3.10.2 / D.305).
    taxiway_shoulder_width_m_by_tdg=None,
    taxiway_shoulder_width_m_tdg6_four_engine=None,
    taxiway_shoulder_paved_from_adg=None,
    taxiway_plus_shoulders_total_width_m=dict(
        ICAO_TAXIWAY_PLUS_SHOULDERS_TOTAL_WIDTH_M),

    # R11 / reg-set ruling 3 — the RESA datum, per source.  §3.5.3
    # (**shall**): the RESA "shall extend from the END OF THE RUNWAY
    # STRIP" at least 90 m; the strip itself already runs 60 m past the
    # runway end (§3.4.2; 30 m at code 1 non-instrument).  §3.5.4
    # (recommendation): 240 m (code 3/4), 120 m (code 1/2 instrument),
    # 30 m (code 1/2 non-instrument).  Encoded, not yet consumed —
    # ``RUNWAY_END_CLEARANCE_LENGTH_BY_CODE`` is still the live blend
    # measured from the RUNWAY end (F-4, W2 flip list).
    resa_length_datum="strip_end",
    strip_beyond_end_m=CodeTable(
        by_code={1: 30.0, 2: 60.0, 3: 60.0, 4: 60.0}, default=60.0),
    strip_beyond_end_m_instrument=CodeTable(
        by_code={1: 60.0, 2: 60.0, 3: 60.0, 4: 60.0}, default=60.0),
    resa_length_min_m=90.0,
    resa_length_recommended_m=CodeTable(
        by_code={1: 30.0, 2: 30.0, 3: 240.0, 4: 240.0}, default=240.0),
    resa_length_recommended_m_instrument=CodeTable(
        by_code={1: 120.0, 2: 120.0, 3: 240.0, 4: 240.0}, default=240.0),
    resa_length_is_per_end_function=False,
)


# ══════════════════════════════════════════════════════════════════════
# FAA — AC 150/5300-13B chg 1
# ══════════════════════════════════════════════════════════════════════
#
# APPENDIX G WIDTHS (primary-verified, tables G-1 … G-12).  The AC keys
# its runway design standards by RUNWAY DESIGN CODE = AAC letter +
# ADG numeral; the repo carries only a SIZE proxy (``runway_code_letter``
# from declared runway width).  The faithful mapping, and the one used
# here: a narrow runway (code letter A/B, i.e. ADG I/II) is a
# light-aircraft runway and takes the A/B-I / A/B-II column; letters C-F
# take the C/D/E column, which is 500 ft RSA / 800 ft ROFA for EVERY ADG
# from I to VI (tables G-7 … G-12 are identical in these two columns).
# Visibility-minimum sub-columns: the ≥3/4-mile column is taken (the
# builder has no per-end visibility minimum); the <3/4-mile column is
# wider at A/B-I…III and is NOT taken — recorded, not silently applied.
#
#   G-1/G-2  A/B-I    RSA width 120 ft (36.6 m)  ROFA width 400 ft
#   G-3/G-4  A/B-II   RSA width 150 ft (45.7 m)  ROFA width 500 ft
#   G-5      A/B-III  RSA width 300 ft (91.4 m)  ROFA width 800 ft
#   G-6      A/B-IV   RSA width 500 ft (152.4 m) ROFA width 800 ft
#   G-7..12  C/D/E-*  RSA width 500 ft (152.4 m) ROFA width 800 ft
#
# HALF-widths (from the runway centreline) are half of the above.  Note
# the C/D/E half-width 76.2 m vs the live ICAO 75 m: the strip footprint
# widens ~1.2 m at FAA airports, which is the predicted KCLT row-6 delta.
#
# W1 (2026-08-08): these two tables are no longer hand-written literals.
# They are the CODE-LETTER VIEW of ``FAA_RSA_WIDTH_FT_BY_RDC`` /
# ``FAA_ROFA_WIDTH_FT_BY_RDC`` at the ``FAA_VISIBILITY_DEFAULT``
# (≥3/4-mile) column — one copy of every Appendix G number, and the
# three-axis matrix is where the missing A/B-III / A/B-IV rows and the
# visibility axis now live (F-9).  ``tests/test_fabric_reg_set_w1.py``
# pins each derived value against the literal the repo carried before
# the derivation, so this is a re-rooting, never a re-valuing.
FAA_RSA_HALF_WIDTH_M_BY_LETTER = {
    letter: faa_rsa_half_width_m(*rdc)
    for letter, rdc in FAA_RDC_BY_CODE_LETTER.items()
}
FAA_ROFA_HALF_WIDTH_M_BY_LETTER = {
    letter: faa_rofa_half_width_m(*rdc)
    for letter, rdc in FAA_RDC_BY_CODE_LETTER.items()
}

FAA_RULESET = Ruleset(
    key="faa",
    name="FAA AC 150/5300-13B",
    authority="FAA",

    # §3.16.1: maximum longitudinal grade 2.0 % for AAC A/B, 1.5 % for
    # AAC C/D/E.  Keyed here by the repo's runway CODE LETTER (the AAC
    # proxy — see ADG_BY_CODE_LETTER); at code letter C and above this
    # equals the live blended ``RUNWAY_MAX_GRADE``, which is why KCLT
    # (ADG V) sees no row-1 change.
    runway_max_grade=CodeTable(
        by_letter=_letters(narrow=0.020, wide=RUNWAY_MAX_GRADE),
        default=RUNWAY_MAX_GRADE),

    # §3.16.1: grades exceeding 0.8 % are not acceptable within the
    # LESSER of the first/last quarter and 2,500 ft (762 m), AAC C/D/E.
    # A/B carries no end-zone rule.
    runway_end_grade=CodeTable(
        by_letter=_letters(narrow=None, wide=RUNWAY_END_GRADE),
        default=RUNWAY_END_GRADE),
    runway_end_zone_max_length_m=762.0,
    runway_end_grade_precision_only_codes=frozenset(),

    # §3.16.1: maximum grade CHANGE ±2.0 % (A/B), ±1.5 % (C/D/E).
    runway_max_grade_change=CodeTable(
        by_letter=_letters(narrow=0.020, wide=0.015), default=0.015),

    # §3.16.1: vertical curve length 1,000 ft (305 m) per 1 % of grade
    # change for C/D/E, 300 ft (91.4 m) per 1 % for A/B; no vertical
    # curve is required where the grade change is less than 0.4 %.
    runway_vertical_curve_k_m=CodeTable(
        by_letter=_letters(narrow=91.4, wide=RUNWAY_VERTICAL_CURVE_K_M),
        default=RUNWAY_VERTICAL_CURVE_K_M),
    # §3.16.1.1 (AAC A/B) states "a vertical curve is not necessary when
    # the grade change is less than 0.40 percent"; §3.16.1.2 (C/D/E)
    # states NO such relief.  Jurisdictional fidelity ⇒ the relief is
    # granted only where the AC grants it; C-F get None (stricter
    # contained reading, same discipline as the ≤30,000 lb taxiway
    # relaxation below).
    runway_vertical_curve_min_change=CodeTable(
        by_letter=_letters(narrow=0.004, wide=None), default=None),

    # §3.16.5 Standards item 1: between the runway ends the RSA's
    # longitudinal grades, grade changes, vertical curves and distance
    # between changes "are the same as the comparable standards for the
    # runway and stopway" — i.e. the runway's own cap, code-invariant in
    # number but AAC-keyed exactly as row 1 is.
    strip_max_longitudinal_slope=CodeTable(
        by_letter=_letters(narrow=0.020,
                           wide=RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_FAA),
        default=RUNWAY_STRIP_MAX_LONGITUDINAL_SLOPE_FAA),
    # §3.16.5 item 5: "Limitations on longitudinal grade changes are
    # ±2.0 percent per 100 feet (30.5 m)."  Cited, not provisional.
    strip_arc_rate_per_m=0.02 / 30.5,
    strip_arc_rate_provisional=False,

    # RSA half-width from AC Appendix G — see
    # ``FAA_RSA_HALF_WIDTH_M_BY_LETTER`` below for the per-table pull and
    # the AAC-column reasoning.
    strip_half_width_m=CodeTable(
        by_letter=FAA_RSA_HALF_WIDTH_M_BY_LETTER, default=76.2),

    # ROWS 7/8 — DEFERRED (owner question 1), blended values retained on
    # BOTH rulesets.  The FAA numbers these fields hold are also the
    # blend's source: Fig 3-33 Detail A (3-5 % for the first 10 ft) and
    # Table 3-6 S-3 (RSA side slope 1.5-5 % A/B, 1.5-3 % C/D/E).
    strip_lip_width_m=ADJACENT_GROUND_LIP_WIDTH_M,
    strip_lip_min_down_slope=ADJACENT_GROUND_LIP_MIN_DOWN_SLOPE,
    strip_lip_max_down_slope=ADJACENT_GROUND_LIP_MAX_DOWN_SLOPE,
    strip_band_min_down_slope=RUNWAY_STRIP_BAND_MIN_DOWN_SLOPE,
    strip_band_max_down_slope=CodeTable(
        by_code=dict(RUNWAY_STRIP_BAND_MAX_DOWN_SLOPE_BY_CODE),
        default=0.03),

    # Rising ground beyond the graded strip: the FAA form of this limit
    # is the ROFA BACK SLOPE (Table 3-7 S-5), bound per-ADG below; the
    # 5 % here remains the fallback outside the ROFA band.
    ungraded_strip_max_up_slope=ADJACENT_GROUND_UNGRADED_STRIP_MAX_UP_SLOPE,

    # §3.16.5 items 2-5: the first 200 ft (61 m) beyond the runway end
    # falls 0 to −3 %; beyond that −5 %; grade changes ±2 % per 100 ft
    # (30.5 m).  These are the repo's LIVE end-skirt constants.
    # These four numbers are the repo's LIVE end-skirt law; ``grade_law``
    # re-exports them from HERE under its existing
    # ``RUNWAY_END_SKIRT_*`` names, so there is exactly one copy.
    end_skirt_near_zone_m=61.0,
    end_skirt_near_max_down_grade=0.03,
    end_skirt_max_down_grade=0.05,
    end_skirt_max_grade_change_per_m=0.02 / 30.5,
    end_skirt_rate_provisional=False,

    # §3.16.5 item 6 + Table 3-6 S-3: within the first 200 ft (61 m)
    # beyond the end the RSA transverse takes the S-3 band —
    # 1.5-5 % (A/B), 1.5-3 % (C/D/E).  Beyond 61 ft the AC states no
    # transverse number in text; Figure 3-35 shows ±5.0 % across the RSA
    # width, which is what ``resa_transverse_max`` binds.
    resa_transverse_near=CodeTable(
        by_letter=_letters(narrow=0.015, wide=0.015), default=0.015),
    resa_transverse_near_max=CodeTable(
        by_letter=_letters(narrow=0.05, wide=0.03), default=0.03),
    resa_transverse_max=0.05,

    # §4.14.1: taxiway longitudinal grade 1.5 %.  The AC permits 2 % on
    # pavement serving exclusively airplanes ≤30,000 lb; that relaxation
    # is NOT taken — the builder does not know a taxiway's fleet, so the
    # stricter contained reading applies (noted, not silent).
    taxi_max_grade=CodeTable(
        by_letter=_letters(narrow=TAXI_MAX_GRADE, wide=TAXI_MAX_GRADE),
        default=TAXI_MAX_GRADE),
    # §4.14.2 item 1a: taxiway transverse grade 1.0-1.5 %.
    taxi_transverse_max=CodeTable(
        by_letter=_letters(narrow=TAXI_MAX_GRADE, wide=TAXI_MAX_GRADE),
        default=TAXI_MAX_GRADE),
    # RECORDED, NOT BOUND (owner question 5): the 1.0 % lower bound of
    # §4.14.2 item 1a, and Table 3-6 S-1's runway transverse minimum.
    taxi_transverse_min=0.010,
    runway_transverse_min=0.010,
    runway_transverse_max=CodeTable(
        by_letter=_letters(narrow=0.020, wide=0.015), default=0.015),

    # §5.9.2 (recommendation): aircraft parking positions ≤1 %.
    stand_max_grade=0.01,
    # §5.9.1 Standards: "Provide a minimum 0.5 percent apron gradient"
    # and a maximum apron grade change of 2 %.
    apron_min_drainage_grade=0.005,
    apron_max_grade_change=0.02,

    # §4.14.2 item 5: TSA transverse 1.5-5 %.  The TSA's width (§4.5.3,
    # half the ADG wingspan) is v2's ``zones.toml [adjacent_ground.taxi]
    # half_width_faa_m`` (RULINGS 2026-10-15l (1)).
    taxiway_strip_band_min_down_slope=0.015,
    taxiway_strip_band_max_down_slope=0.05,

    # Table 3-6 S-2 / §4.14.2 item 3: paved shoulders 1.5-5.0 % down.
    # §4.14.2 item 2 (repeated for aprons at §5.9.1): the paved-to-
    # unpaved edge drop-off is 1.5 in ± 0.5 in = 38 ± 13 mm — a MANDATED
    # small step, which is why the step checks carry an FAA-only
    # exemption for it (§B1).
    shoulder_transverse_min=0.015,
    shoulder_transverse_max=0.05,
    shoulder_edge_dropoff_m=0.038,
    shoulder_edge_dropoff_tol_m=0.013,

    # NO FAA EQUIVALENT of the radio altimeter operating area: the
    # string "radio altimeter" does not appear in AC 150/5300-13B.  The
    # §A4 family is therefore a no-op under this ruleset — KCLT is
    # unaffected by it (jurisdictional fidelity).
    raoa_length_m=None,
    raoa_half_width_m=None,
    raoa_max_grade_change_per_m=None,

    # Table 3-7 — RUNWAY OBJECT FREE AREA.  The owner APPROVED the
    # existing-runway exemption (docs/RULINGS.md 2026-08-02): S-4, the
    # ≤0 % side-slope rule, does NOT bind.  S-5, the BACK SLOPE, does:
    # 8:1 (ADG I-II), 10:1 (III-IV), 16:1 (V-VI) — run:rise, so 8:1 is a
    # 12.5 % maximum rise.  D-1 is the run over which it is measured.
    rofa_back_slope_ratio_by_adg=_by_adg(
        I=8.0, II=8.0, III=10.0, IV=10.0, V=16.0, VI=16.0),
    rofa_back_slope_run_m_by_adg=_by_adg(
        I=7.6, II=12.2, III=18.0, IV=26.2, V=32.6, VI=39.9),
    rofa_half_width_m_by_adg=FAA_ROFA_HALF_WIDTH_M_BY_LETTER,

    # ══════════════════════════════════════════════════════════════════
    # THE FABRIC-MODEL REG SET — FAA side (W1, PV-2026-08-08)
    # ══════════════════════════════════════════════════════════════════

    # F-1 is an ICAO finding: the AC has no instrument/non-instrument
    # split at all — Appendix G keys AAC × ADG × VISIBILITY MINIMUM, and
    # that third axis is ``FAA_RSA_WIDTH_FT_BY_RDC`` above.
    strip_half_width_m_instrument=None,

    # Q5 — NOT encoded here either.  The AC has NO precision-approach
    # widening at all: its RSA width is a flat 500 ft (76.2 m
    # half-width) for every C/D/E code, and the only visibility-driven
    # widening is in the A/B families (F-9).  That missing anchor is the
    # owner's stated reason for the reversal — "If there's no FAA
    # citation for the 105 m precision strip, we can drop it as well"
    # (RULINGS 2026-08-08 "105 m precision strip DROPPED").

    # Reg-set ruling 1 — the FAA side KEEPS the mandatory fall, and it
    # is that authority's own Standard: Table 3-6 row S-3, RSA side
    # slope 1.5 %-5.0 % (AAC-A, AAC-B) and 1.5 %-3.0 % (AAC-C, D, E) —
    # a real MINIMUM of 1.5 %.  KCLT keeps the FAA form.
    strip_band_mandatory_down=True,
    strip_band_min_down_slope_authority=0.015,
    strip_band_drop_provisional=False,

    # F-10 — THE SECOND LIP FAMILY.  ¶4.14.2 *Standards* item 4, on
    # p. 4-46, verbatim: "For an unpaved surface adjacent to a paved
    # surface, design a 5 ±0.5 percent transverse gradient for a minimum
    # distance of 10 feet (3 m) from the paved surface" ⇒ 4.5 %-5.5 %
    # over the first 3 m at ANY paved→unpaved edge — taxiway, taxilane
    # and (because the clause is written for "an unpaved surface
    # adjacent to a paved surface") apron edges too.
    # THIS IS NOT THE RUNWAY LIP.  The runway/shoulder/stopway edge is
    # Figure 3-33 Detail A note 2, "Maintain between a 3% -5% negative
    # grade for 10 ft (3 m)".  The widths agree (3 m); the bands differ
    # in BOTH directions — steeper at the floor (4.5 vs 3.0) and above
    # the runway ceiling (5.5 vs 5.0).  The repo consumes the runway
    # band on both branches today (W2 flip list).
    taxiway_lip_width_m=3.0,
    taxiway_lip_min_down_slope=0.045,
    taxiway_lip_max_down_slope=0.055,
    # ¶4.14.2 item 5 states the TSA band "except as noted in
    # subparagraph 4 above" — the lip is carved OUT of the 1.5-5 % TSA
    # band, so the two are a near-zone/far-zone pair like the RSA's.
    taxiway_lip_carved_out_of_band=True,

    # R24 — TOFA back slope, FAA ONLY, new this round.  ¶4.14.2
    # *Standards* item 6b + Figure 4-29 (p. 4-45): where a back slope is
    # necessary it is ≤4:1, "provided the area immediately adjacent to
    # the TSA edge permits positive drainage of surface water away from
    # the TSA".  Item 6a leaves the TOFA SIDE slope qualitative —
    # "design transverse gradient to promote positive drainage away from
    # the TSA", no number, unlike the runway ROFA's S-4.  A ceiling
    # (cut), never a mandate to shape; 4:1 is far steeper than any ROFA
    # value so it will rarely bind, but its absence left the FAA taxiway
    # branch with NO far-zone ceiling at all.
    tofa_back_slope_ratio=4.0,

    # R20 / reg-set ruling 2 — the taxiway cross-fall MINIMUM is the
    # FAA's own Standard.  ¶4.14.2 *Taxiway/Taxilane Transverse
    # Gradient*, Standards, item 1 (p. 4-46), verbatim: "Design
    # taxiway/taxilane pavement transverse gradient as follows: a. 1.0 to
    # 1.5 percent from centerline to pavement edge. b. For
    # taxiways/taxilanes exclusively serving aircraft weighing less than
    # 30,000 lbs (13,605 kg), it is acceptable to apply a cross-slope of
    # 1 to 2 percent. c. A constant slope section (aka shed section) may
    # be more suitable: i. For high-speed exit taxiways. ii. When
    # existing terrain makes it impractical to provide a crown and slope
    # cross section."  The ≤30,000 lb relaxation is NOT taken (the
    # builder does not know a taxiway's fleet).
    # BIND THE MINIMUM, NOT THE CROWN FORM: the cross-fall is a
    # *Standard*; the centre crown is only a *Recommended Practice* on
    # the same page ("The ideal configuration is a center crown with
    # equal, constant transverse grades on either side"), and item 1c
    # explicitly admits a constant-slope shed section.  So 1.0 % is
    # primary-sourced and bindable while a mandated crown is not.
    taxi_transverse_min_provisional=False,
    taxi_crown_form_binding=False,

    # F-11 / §4.4 — taxiway shoulder WIDTH is keyed by TDG (Table 4-2
    # row *Taxiway Shoulder Width* + fn 3, p. 4-10, reached via ¶4.13.1
    # *Standards* item 1), while PROVISION stays ADG-keyed (¶4.13.1
    # item 2: paved for ADG-IV and larger).  The repo carried the width
    # "by ADG"; that key was wrong even though no number was.
    taxiway_shoulder_width_m_by_tdg=dict(
        FAA_TAXIWAY_SHOULDER_WIDTH_M_BY_TDG),
    taxiway_shoulder_width_m_tdg6_four_engine=(
        FAA_TAXIWAY_SHOULDER_WIDTH_M_TDG6_FOUR_ENGINE),
    taxiway_shoulder_paved_from_adg="IV",
    taxiway_plus_shoulders_total_width_m=None,

    # R11 / F-12 / reg-set ruling 3 — the FAA end corridor.  DATUM:
    # App. G fn 9, the runway end, or the STOPWAY end where a stopway is
    # present.  LENGTH: dims R and P, PER END, a function of RDC ×
    # visibility minimum × vertical guidance (fn 11) — see
    # :func:`faa_rsa_end_length_m`.  It is deliberately NOT a constant:
    # flattening it is exactly the hole F-12 names, where an FAA
    # airport's end-corridor length is today the ICAO-derived blend.
    resa_length_datum="runway_or_stopway_end",
    strip_beyond_end_m=None,        # the FAA has no separate "strip"
    strip_beyond_end_m_instrument=None,
    resa_length_min_m=None,
    resa_length_recommended_m=None,
    resa_length_recommended_m_instrument=None,
    resa_length_is_per_end_function=True,
)


# ══════════════════════════════════════════════════════════════════════
# THE REGISTRY + REGION RESOLUTION (spec §1, §2)
# ══════════════════════════════════════════════════════════════════════
#: Ruleset key → constants record.  Open-ended by construction: "tp312"
#: (Canada), "casa" (Australia) etc. are added by appending a
#: ``Ruleset(...)`` here, with no structural change and no new branch at
#: any law site (the owner's "multiple rulesets in the future" clause).
RULESETS = {
    ICAO_RULESET.key: ICAO_RULESET,
    FAA_RULESET.key: FAA_RULESET,
}

#: The fail-safe key.  The owner's own words are "FAA applies within the
#: USA, and ICAO everywhere else", so "everywhere else" is also what an
#: unparseable identifier gets.
DEFAULT_RULESET = "icao"

#: ICAO location-indicator prefixes that select the FAA ruleset.
#: "K" = the contiguous United States.  The two-letter P-prefixes are the
#: US territories that keep FAA jurisdiction: PA (Alaska), PH (Hawaii),
#: PG (Guam / Northern Marianas), PJ (Johnston Atoll), PM (Midway),
#: PW (Wake).  Other P… indicators (PK Marshall Is., PT Micronesia/
#: Palau, PL Kiribati) are sovereign states and stay ICAO.
FAA_RULESET_FIRST_LETTERS = frozenset({"K"})
FAA_RULESET_TWO_LETTER_PREFIXES = frozenset({
    "PA", "PH", "PG", "PJ", "PM", "PW"})

#: TESTING OVERRIDE ONLY — not a law gate.  The resolver twin and the
#: cross-authority twins force a key on a fixture airport with this; an
#: empty/unset value is the production path (resolve from the ICAO
#: identifier).  Read at call time, never cached, so a monkeypatched
#: environment takes effect inside one process.
_RULESET_ENV = "O4_RULESET"


def resolve_ruleset(icao) -> str:
    """The RULESET KEY that governs airport ``icao`` — owner ruling
    2026-08-02, "FAA applies within the USA, and ICAO everywhere else".

    USA = the contiguous states (K…) plus the FAA-jurisdiction Pacific
    and Alaskan territories (PA/PH/PG/PJ/PM/PW).  Everything else —
    including Canada (C…) and Mexico (M…) — is ICAO under the owner's
    own text; an empty or unparseable identifier is ICAO too, which is
    the owner's stated default rather than a stricter-of guess.

    NOT the same resolver as ``eat_surface_slope_and_setback`` /
    ``EAT_FAA_ICAO_PREFIXES`` ({K, C, P, M}).  That set implements a
    DIFFERENT and earlier owner ruling — "FAA for North America" —
    scoped to the end-around-taxiway departure surface, and it is
    deliberately untouched here.  The two coexist, each citing its own
    ruling; harmonizing them is an owner question, not an assumption.
    """
    forced = _os.environ.get(_RULESET_ENV, "").strip().lower()
    if forced:
        if forced not in RULESETS:
            raise ValueError(
                f"{_RULESET_ENV}={forced!r} is not a known ruleset "
                f"({sorted(RULESETS)})")
        return forced
    code = str(icao or "").strip().upper()
    if not code:
        return DEFAULT_RULESET
    if code[0] in FAA_RULESET_FIRST_LETTERS:
        return "faa"
    if code[:2] in FAA_RULESET_TWO_LETTER_PREFIXES:
        return "faa"
    return DEFAULT_RULESET


def get_ruleset(ruleset=None) -> Ruleset:
    """Coerce ``ruleset`` — a key, a :class:`Ruleset`, or ``None`` — to
    the record.  ``None`` means the default ruleset; callers that have an
    ICAO identifier should pass ``resolve_ruleset(icao)`` instead so the
    law they read is the law the airport is governed by.

    An unknown key raises: a law must never silently fall back to
    another authority's numbers.
    """
    if ruleset is None:
        return RULESETS[DEFAULT_RULESET]
    if isinstance(ruleset, Ruleset):
        return ruleset
    key = str(ruleset).strip().lower()
    try:
        return RULESETS[key]
    except KeyError:
        raise ValueError(
            f"unknown ruleset {ruleset!r} (known: {sorted(RULESETS)})")


#: Every SPLIT family, as ``(accessor name, keying)``.  The lockstep twin
#: iterates this so a family added to :class:`Ruleset` without an
#: accessor — or an accessor that reads a bare module constant instead of
#: the ruleset — is caught by a test rather than by an airport.
RULESET_SPLIT_FAMILIES = (
    ("runway_max_grade", "code_number|code_letter"),
    ("runway_end_grade", "code_number|code_letter"),
    ("runway_max_grade_change", "code_number|code_letter"),
    ("runway_vertical_curve_k_m", "code_number|code_letter"),
    ("runway_vertical_curve_min_change", "code_number|code_letter"),
    ("strip_max_longitudinal_slope", "code_number|code_letter"),
    ("strip_half_width_m", "code_number|code_letter"),
    ("strip_half_width_m_instrument", "code_number"),
    ("strip_band_max_down_slope", "code_number"),
    ("strip_beyond_end_m", "code_number"),
    ("strip_beyond_end_m_instrument", "code_number"),
    ("resa_length_recommended_m", "code_number"),
    ("resa_length_recommended_m_instrument", "code_number"),
    ("resa_transverse_near", "code_letter"),
    ("resa_transverse_near_max", "code_letter"),
    ("taxi_max_grade", "code_letter"),
    ("taxi_transverse_max", "code_letter"),
    ("runway_transverse_max", "code_letter"),
)


# ── Family accessors — the ONLY way a law site reads a split constant ──
# Each takes the class keys it needs plus ``ruleset`` (a key or record),
# and both the emitter and the validator call the same one.

def ruleset_runway_max_grade(code_number=None, code_letter=None,
                             ruleset=None) -> float:
    """§4 row 1 — runway longitudinal grade cap."""
    return get_ruleset(ruleset).runway_max_grade.value(
        code_number, code_letter)


def ruleset_runway_end_grade(code_number=None, code_letter=None,
                             approach_class=None, ruleset=None):
    """§4 row 2 — the first/last-quarter longitudinal cap, or ``None``
    where this authority states none for the class.

    ICAO applies the 0.8 % limit unconditionally at code 4 but at code 3
    only on a PRECISION APPROACH CATEGORY II OR III runway (§3.1.14);
    ``approach_class`` is the per-end class from
    the v1 vocabulary (``"precision"`` / other).  Passing ``None`` for it means
    "unknown", which resolves to the CAP APPLYING — missing data must
    never buy the permissive reading.
    """
    rs = get_ruleset(ruleset)
    cap = rs.runway_end_grade.value(code_number, code_letter)
    if cap is None:
        return None
    if (code_number is not None
            and int(code_number) in rs.runway_end_grade_precision_only_codes
            and approach_class is not None
            and str(approach_class) != "precision"):
        return None
    return cap


def ruleset_runway_end_zone_length_m(runway_length_m: float,
                                     ruleset=None) -> float:
    """§4 row 2 — the LENGTH of one end zone.  ICAO says "the first and
    last quarter of the length"; FAA §3.16.1.2 says the LESSER of that
    quarter and 2,500 ft (762 m)."""
    rs = get_ruleset(ruleset)
    quarter = rs.runway_end_zone_fraction * float(runway_length_m or 0.0)
    if rs.runway_end_zone_max_length_m is None:
        return quarter
    return min(quarter, rs.runway_end_zone_max_length_m)


def ruleset_runway_max_grade_change(code_number=None, code_letter=None,
                                    ruleset=None) -> float:
    """§4 row 3 — maximum change between two consecutive runway slopes."""
    return get_ruleset(ruleset).runway_max_grade_change.value(
        code_number, code_letter)


def ruleset_runway_vertical_curve_k_m(code_number=None, code_letter=None,
                                      ruleset=None) -> float:
    """§4 row 4 — metres of vertical curve per 1 % of grade change."""
    return get_ruleset(ruleset).runway_vertical_curve_k_m.value(
        code_number, code_letter)


def ruleset_runway_max_grade_change_per_m(code_number=None, code_letter=None,
                                          ruleset=None) -> float:
    """§4 row 4, in the segment-smoother's unit: grade change (as a
    fraction, not a percent) per metre of pavement — the ruleset-keyed
    replacement for ``RUNWAY_MAX_GRADE_CHANGE_PER_M``.

    ``K`` metres per 1 % ⇒ 0.01 grade per K metres ⇒ 0.01/K per metre.
    (ICAO code 4: K = 300 ⇒ 1/30000, which is the live blended value.)
    """
    k = ruleset_runway_vertical_curve_k_m(code_number, code_letter, ruleset)
    if not k:
        return RUNWAY_MAX_GRADE_CHANGE_PER_M
    return 0.01 / float(k)


def ruleset_runway_vertical_curve_min_change(code_number=None,
                                             code_letter=None, ruleset=None):
    """§4 row 4 — grade change below which the authority requires no
    vertical curve, or ``None`` where it grants no such relief."""
    return get_ruleset(ruleset).runway_vertical_curve_min_change.value(
        code_number, code_letter)


def ruleset_strip_max_longitudinal_slope(code_number=None, code_letter=None,
                                         ruleset=None) -> float:
    """§4 row 5 — the graded strip's along-runway slope cap."""
    return get_ruleset(ruleset).strip_max_longitudinal_slope.value(
        code_number, code_letter)


def ruleset_strip_arc_rate_per_m(ruleset=None):
    """§A3(b) — rate of longitudinal slope change on the graded strip
    (grade change per metre).  PROVISIONAL under ICAO: see
    ``Ruleset.strip_arc_rate_provisional`` and owner question 2."""
    return get_ruleset(ruleset).strip_arc_rate_per_m


def ruleset_strip_half_width_m(code_number=None, code_letter=None,
                               ruleset=None) -> float:
    """§4 row 6 — graded runway-strip / RSA half-width from the
    centreline."""
    return get_ruleset(ruleset).strip_half_width_m.value(
        code_number, code_letter)


def ruleset_strip_band_max_down_slope(code_number=None, ruleset=None) -> float:
    """§4 row 7 — zone-2 maximum down slope.  BOTH rulesets currently
    carry the blended value; owner question 1 gates the split."""
    return get_ruleset(ruleset).strip_band_max_down_slope.value(code_number)


def ruleset_taxi_max_grade(code_letter=None, ruleset=None) -> float:
    """§4 row 13 — taxiway longitudinal grade cap."""
    return get_ruleset(ruleset).taxi_max_grade.value(None, code_letter)


def ruleset_taxi_transverse_max(code_letter=None, ruleset=None) -> float:
    """§4 row 14 — taxiway transverse (cross-slope) cap."""
    return get_ruleset(ruleset).taxi_transverse_max.value(None, code_letter)


def ruleset_stand_max_grade(ruleset=None) -> float:
    """§4 row 15 — aircraft-stand maximum slope (IDENT across
    authorities; the accessor exists so a future ruleset can differ)."""
    return get_ruleset(ruleset).stand_max_grade


def ruleset_apron_min_drainage_grade(ruleset=None):
    """§B3 — minimum apron gradient, or ``None`` where the authority
    states no number (ICAO §3.13.4 is qualitative)."""
    return get_ruleset(ruleset).apron_min_drainage_grade


def ruleset_apron_max_grade_change(ruleset=None):
    """§B3 — maximum apron grade change (FAA §5.9.1.3, 2 %)."""
    return get_ruleset(ruleset).apron_max_grade_change


def ruleset_shoulder_transverse_band(ruleset=None):
    """§B1 — ``(min, max)`` transverse for a PAVED shoulder.  ``min`` is
    ``None`` where the authority mandates flush instead of a fall."""
    rs = get_ruleset(ruleset)
    return (rs.shoulder_transverse_min, rs.shoulder_transverse_max)


def ruleset_shoulder_edge_dropoff(ruleset=None):
    """§B1 — ``(drop_m, tolerance_m)`` of the MANDATED paved→unpaved edge
    step, or ``(None, None)`` where the authority mandates flush."""
    rs = get_ruleset(ruleset)
    return (rs.shoulder_edge_dropoff_m, rs.shoulder_edge_dropoff_tol_m)


# ══════════════════════════════════════════════════════════════════════
# THE FABRIC-MODEL REG SET — accessors (W1, 2026-08-08)
# ══════════════════════════════════════════════════════════════════════
# ONE accessor per family, exactly as the 2026-08-02 rulesets ruling
# requires: "Emitters and validators read the SAME ruleset (lockstep)."
# Every W1 family gets its reader HERE even where W2 will be the first
# caller — a family whose emitter and validator each grow their own
# reader is the census-wrapper defect in a different costume.

def ruleset_strip_half_width_m_instrument(code_number=None, ruleset=None):
    """F-1 — the INSTRUMENT-runway graded half-width (Annex 14 §3.4.8 /
    CS ADR-DSN.B.175(a)), or ``None`` where the authority does not split
    on instrument status.

    :func:`ruleset_strip_half_width_m` is the NON-instrument table
    (§3.4.9); the two differ only at code 1 (40 m vs 30 m)."""
    table = get_ruleset(ruleset).strip_half_width_m_instrument
    return None if table is None else table.value(code_number)


# NO ``ruleset_strip_precision_*`` accessor: Q5's 105 m graded strip is
# NOT part of this reg set.  RULINGS 2026-08-08 "105 m precision strip
# DROPPED" reversed the same-day adoption — specification values only.


def ruleset_strip_band_authority_min_down_slope(ruleset=None):
    """Reg-set ruling 1 — the authority's OWN mandatory fall across the
    graded strip, or ``None`` where it mandates none.

    NOT ``Ruleset.strip_band_min_down_slope``, which is the LIVE BLEND
    the emitter reads with W2's ``O4_FABRIC_W2_ICAO_STRIP_AUTHORITY`` flag
    OFF; see ``RULESET_W2_FLIPS``."""
    return get_ruleset(ruleset).strip_band_min_down_slope_authority


def ruleset_strip_band_mandatory_down(ruleset=None) -> bool:
    """Whether this authority mandates a DOWNWARD graded-strip band at
    all (FAA yes, Table 3-6 S-3; ICAO no, ruling 1 — PROVISIONAL)."""
    return bool(get_ruleset(ruleset).strip_band_mandatory_down)


def ruleset_runway_edge_lip(ruleset=None):
    """F-10, lip family 1 — ``(width_m, min_down, max_down)`` of the lip
    at a RUNWAY / shoulder / stopway edge.

    ICAO §3.4.15 final clause: the first 3 m outward "shall be negative"
    and "may be as great as 5 per cent".  FAA Figure 3-33 Detail A note
    2: "Maintain between a 3% -5% negative grade for 10 ft (3 m) of
    unpaved surface adjacent to the paved surface." """
    rs = get_ruleset(ruleset)
    return (rs.strip_lip_width_m, rs.strip_lip_min_down_slope,
            rs.strip_lip_max_down_slope)


def ruleset_taxiway_edge_lip(ruleset=None):
    """F-10, lip family 2 — ``(width_m, min_down, max_down)`` of the lip
    at a TAXIWAY / TAXILANE / APRON (any paved→unpaved) edge, or
    ``(None, None, None)`` where the authority states none.

    FAA ¶4.14.2 *Standards* item 4: 5 ±0.5 % over ≥10 ft (3 m) ⇒
    4.5-5.5 %.  ICAO: no lip clause at all (§3.11.5 / D.330(b) — absence
    verified by full read), so the ICAO taxiway lip is UNSOURCED."""
    rs = get_ruleset(ruleset)
    return (rs.taxiway_lip_width_m, rs.taxiway_lip_min_down_slope,
            rs.taxiway_lip_max_down_slope)


def ruleset_taxiway_lip_carved_out_of_band(ruleset=None) -> bool:
    """¶4.14.2 item 5's "except as noted in subparagraph 4 above" — the
    taxiway lip is carved OUT of the TSA band (a near-zone/far-zone
    pair), never an alternative to it."""
    return bool(get_ruleset(ruleset).taxiway_lip_carved_out_of_band)


def ruleset_tofa_back_slope_ratio(ruleset=None):
    """R24 — the taxiway/taxilane object-free-area BACK slope ceiling as
    a run:rise ratio (FAA 4.0 ⇒ 25 % maximum rise), or ``None`` where
    the authority has no object-free-area family.

    A CEILING (cut), never a mandate to shape."""
    return get_ruleset(ruleset).tofa_back_slope_ratio


def ruleset_taxi_transverse_min_provisional(ruleset=None) -> bool:
    """Reg-set ruling 2 — True where ``taxi_transverse_min`` is a named
    repo HOUSE CONSTANT rather than that authority's own number."""
    return bool(get_ruleset(ruleset).taxi_transverse_min_provisional)


def ruleset_taxi_crown_form_binding(ruleset=None) -> bool:
    """Whether a centre CROWN is mandated (as against the cross-fall
    MINIMUM being mandated).  False on both rulesets: the FAA crown is a
    *Recommended Practice* and ICAO mandates no crown at all."""
    return bool(get_ruleset(ruleset).taxi_crown_form_binding)


def ruleset_taxiway_shoulder_width_m(tdg=None, ruleset=None, *,
                                     four_engine: bool = False):
    """F-11 — paved taxiway-shoulder width PER SIDE, keyed by TAXIWAY
    DESIGN GROUP (AC Table 4-2), or ``None`` where the authority states
    no per-side width (ICAO gives an overall taxiway-plus-shoulders
    width instead — :func:`ruleset_taxiway_plus_shoulders_total_width_m`).

    Table 4-2 fn 3: a TDG-6 taxiway whose most demanding aircraft has
    four or more engines takes 40 ft (12.2 m)."""
    rs = get_ruleset(ruleset)
    widths = rs.taxiway_shoulder_width_m_by_tdg
    if widths is None:
        return None
    key = str(tdg).upper() if tdg is not None else None
    if (four_engine and key == "6"
            and rs.taxiway_shoulder_width_m_tdg6_four_engine is not None):
        return rs.taxiway_shoulder_width_m_tdg6_four_engine
    return widths.get(key)


def ruleset_taxiway_shoulder_paved_from_adg(ruleset=None):
    """F-11 — PROVISION stays ADG-keyed: the smallest ADG at which paved
    taxiway shoulders are a Standard (FAA ¶4.13.1 item 2: "IV"), or
    ``None``.  Width TDG, provision ADG — two axes, kept apart."""
    return get_ruleset(ruleset).taxiway_shoulder_paved_from_adg


def ruleset_taxiway_plus_shoulders_total_width_m(code_letter=None,
                                                 ruleset=None):
    """ICAO §3.10.1 / CS ADR-DSN.D.305(a) — OVERALL taxiway-plus-
    shoulders width by code letter, or ``None`` (the FAA states a
    per-side width instead)."""
    widths = get_ruleset(ruleset).taxiway_plus_shoulders_total_width_m
    if widths is None or not code_letter:
        return None
    return widths.get(str(code_letter).upper())


def ruleset_resa_length_datum(ruleset=None):
    """Reg-set ruling 3 — where THIS authority measures the end corridor
    from: ``"strip_end"`` (ICAO §3.5.3) or ``"runway_or_stopway_end"``
    (AC App. G fn 9)."""
    return get_ruleset(ruleset).resa_length_datum


def ruleset_strip_beyond_end_m(code_number=None, ruleset=None,
                               instrument: bool = False):
    """ICAO §3.4.2 — how far the runway STRIP extends beyond the runway
    or stopway end (the ICAO datum's offset), or ``None`` where the
    authority has no separate strip (the FAA)."""
    rs = get_ruleset(ruleset)
    table = (rs.strip_beyond_end_m_instrument if instrument
             else rs.strip_beyond_end_m)
    return None if table is None else table.value(code_number)


def ruleset_resa_length_m(code_number=None, ruleset=None, *,
                          instrument: bool = False,
                          mandate: str = "shall"):
    """The ICAO end-corridor length measured from ITS OWN datum (the
    strip end), or ``None`` where the authority states no such constant.

    ``mandate="shall"`` returns the §3.5.3 hard floor (90 m);
    ``mandate="recommended"`` the §3.5.4 recommendation (240 m at code
    3/4; 120 m at code 1/2 instrument; 30 m at code 1/2 non-instrument).
    Mandate-vs-recommendation is handled as a KEY, per ruling 3, so a
    caller can never silently take the softer number.

    The FAA returns ``None`` here on purpose: its length is a per-end
    FUNCTION (:func:`faa_rsa_end_length_m`), and
    ``Ruleset.resa_length_is_per_end_function`` records that."""
    rs = get_ruleset(ruleset)
    if mandate == "shall":
        return rs.resa_length_min_m
    if mandate == "recommended":
        table = (rs.resa_length_recommended_m_instrument if instrument
                 else rs.resa_length_recommended_m)
        return None if table is None else table.value(code_number)
    raise ValueError(
        f"unknown RESA length mandate {mandate!r} "
        f"(known: 'shall', 'recommended')")


# ── WHAT W2 FLIPPED ───────────────────────────────────────────────────
# W1 was CONSTANTS ONLY (fabric-phase-b-spec.md: "W1 first (constants;
# offline + twins)"): three W1 entries were authority-true numbers whose
# live consumers still read a BLEND, listed here as a hand-off checklist
# under the name ``RULESET_W2_PENDING_FLIPS`` (now retired).
#
# W2 FLIPPED ALL THREE.  ``grade_law.adjacent_ground_envelope`` now reads
# the AUTHORITY-TRUE entry, each behind its own default-ON flag
# (``fabric_flags``), so the flip is bisectable one family at a time and
# reg-set ruling 1's PROVISIONAL status stays literally gate-revertable
# for the owner's sim look.
#
# BOTH FIELDS SURVIVE, and that is deliberate: the LIVE field is what the
# flag-OFF arm reads, so it is the byte-identity proof, not dead weight.
# The twin still pins that the two DISAGREE — a live constant quietly
# edited to match its authority twin would move the flag-OFF arm, which
# is emitted geometry and therefore a STOP, not a landing.
#
# (family, live field, authority-true entry, who, the flag that selects)
RULESET_W2_FLIPS = (
    ("graded-strip mandatory down",
     "strip_band_min_down_slope", "strip_band_min_down_slope_authority",
     "icao", "O4_FABRIC_W2_ICAO_STRIP_AUTHORITY"),
    ("taxiway/apron edge lip",
     "strip_lip_min_down_slope", "taxiway_lip_min_down_slope", "faa",
     "O4_FABRIC_W2_TAXIWAY_LIP_AUTHORITY"),
    ("taxiway/apron edge lip",
     "strip_lip_max_down_slope", "taxiway_lip_max_down_slope", "faa",
     "O4_FABRIC_W2_TAXIWAY_LIP_AUTHORITY"),
)


# ══════════════════════════════════════════════════════════════════════
# REG-SET PROVENANCE — value · citation · authority class · PV date
# ══════════════════════════════════════════════════════════════════════
# fabric-phase-b-spec.md W1 requires every entry to carry all four.
# Comments carry them for the reader; this table carries them for the
# MACHINE, so "a constant with no citation" is a test failure rather
# than a code-review opinion.  Source of every row:
# docs/specs/fabric-model-reg-set.md (fully primary-verified
# 2026-08-08) — never memory, never a summary.

#: The AC's own normative hierarchy (§1.2.1) plus ICAO's shall/should
#: split plus the two owner-adoption labels this reg set needs.
REG_AUTHORITY_CLASSES = frozenset({
    "Standard",                      # FAA ¶1.2.1 — the benchmark level
    "Recommended Practice",          # FAA ¶1.2.1 — discretionary
    "Design Consideration",          # FAA ¶1.2.1 — weakest
    "shall",                         # ICAO/EASA specification
    "should",                        # ICAO/EASA recommendation
    "guidance",                      # Annex 14 Notes / Attachments, GM
    "absent",                        # the authority states nothing
    # The two owner-adoption labels below are UNUSED as of 2026-08-08:
    # the one entry that carried them, Q5's 105 m precision strip, was
    # dropped by the owner's reversal the same day ("specification
    # values only").  They stay in the vocabulary because the reg set
    # must be able to SAY "this exceeds its citation" the moment
    # another ruling adopts guidance — an unlabelled exceedance is
    # exactly the failure the labels exist to prevent.
    "owner-adopted (guidance)",      # RULINGS adopts guidance as law
    "owner-adopted-beyond-citation",  # RULINGS goes past the source
    "house constant (PROVISIONAL)",  # a repo choice, labelled as one
})


@_dc.dataclass(frozen=True)
class RegEntry:
    """The provenance of one reg-set constant.

    ``field`` is a :class:`Ruleset` field name or a module-level
    constant; ``ruleset`` is ``"faa"``, ``"icao"`` or ``"both"``.
    ``citation`` is the document, section, table and page as the
    verified reg-set table records them — a pointer that resolves to
    another surface silently defeats the provenance contract in
    ``regs/README.md`` (that is finding F-11), so it is spelled out.
    """

    field: str
    ruleset: str
    value: str
    citation: str
    authority_class: str
    pv_date: str = "2026-08-08"
    note: str = ""

    def __post_init__(self):
        if self.authority_class not in REG_AUTHORITY_CLASSES:
            raise ValueError(
                f"unknown authority class {self.authority_class!r} for "
                f"{self.field!r} (known: {sorted(REG_AUTHORITY_CLASSES)})")
        if self.ruleset not in ("faa", "icao", "both"):
            raise ValueError(
                f"unknown ruleset {self.ruleset!r} for {self.field!r}")


REG_SET_ENTRIES = (
    # ── F-9 · the three-axis RSA / ROFA width matrix ──────────────────
    RegEntry(
        field="FAA_RSA_WIDTH_FT_BY_RDC", ruleset="faa",
        value="RSA width by AAC group × ADG × visibility minimum: "
              "A/B-I 120 ft, A/B-II 150 ft, A/B-III 300 ft, A/B-IV and "
              "all C/D/E 500 ft; at minimums lower than 3/4 mile "
              "A/B-I→300, A/B-II→300, A/B-III→400 ft (C/D/E flat)",
        citation="AC 150/5300-13B Chg 1, App. G Tables G-1…G-12 row "
                 "'RSA Width' (dim C), via ¶3.10.1 Dimensions",
        authority_class="Standard",
        note="Closes F-9: the repo carried correct numbers off a "
             "one-column table. A/B-III and A/B-IV were missing "
             "outright and the visibility axis was absent. fn 13 gives "
             "a relief (400 ft where 500 ft 'is not practical', "
             "C/D/E-I and C/D/E-II only) which is NOT taken "
             "automatically."),
    RegEntry(
        field="FAA_ROFA_WIDTH_FT_BY_RDC", ruleset="faa",
        value="ROFA width: 400 ft A/B-I, 500 ft A/B-II, 800 ft "
              "elsewhere, 800 ft in every <3/4-mile column; 250 ft for "
              "the A/B-I small-aircraft table",
        citation="AC 150/5300-13B Chg 1, App. G Tables G-1…G-12 row "
                 "'ROFA Width' (dim Q)",
        authority_class="Standard"),
    RegEntry(
        field="FAA_RSA_HALF_WIDTH_M_BY_LETTER", ruleset="faa",
        value="the code-letter VIEW of the matrix at the ≥3/4-mile "
              "column: 18.3 / 22.9 / 76.2 / 76.2 / 76.2 / 76.2 m",
        citation="AC 150/5300-13B Chg 1, App. G (as above); the letter "
                 "proxy is this repo's own runway_code_letter",
        authority_class="Standard",
        note="Derived, not re-valued — the twin pins every entry "
             "against the literal carried before W1."),
    # ── F-12 / R11 · the per-end RSA length function ──────────────────
    RegEntry(
        field="FAA_RSA_LENGTH_BEYOND_END_FT_BY_RDC", ruleset="faa",
        value="dim R per END: 240 ft A/B-I, 300 ft A/B-II, 600 ft "
              "A/B-III, 1,000 ft A/B-IV and all C/D/E; the <3/4-mile "
              "column raises A/B-I and A/B-II to 600 ft and A/B-III to "
              "800 ft",
        citation="AC 150/5300-13B Chg 1, App. G Tables G-1…G-12 + "
                 "footnotes 9, 10, 11 (p. G-13)",
        authority_class="Standard",
        note="Never a flattened constant (F-12): the length is a "
             "function of RDC × visibility × vertical guidance, and "
             "the datum is fn 9's runway-or-stopway end."),
    RegEntry(
        field="FAA_RSA_LENGTH_PRIOR_TO_THRESHOLD_FT_BY_RDC", ruleset="faa",
        value="dim P per END: 240 / 300 / 600 / 600 ft, 600 ft for "
              "every C/D/E row; applies only where that end has "
              "electronic or visual vertical guidance (fn 11)",
        citation="AC 150/5300-13B Chg 1, App. G + fn 11 (p. G-13)",
        authority_class="Standard",
        note="CIFP supplies the guidance key per end (RULINGS "
             "'Instrument truth is law', 2026-08-06). With no such "
             "guidance the end takes dim R."),
    RegEntry(
        field="resa_length_datum", ruleset="faa",
        value="runway end, or the STOPWAY end where a stopway is present",
        citation="AC 150/5300-13B Chg 1, App. G footnote 9 (p. G-13)",
        authority_class="Standard"),
    RegEntry(
        field="resa_length_datum", ruleset="icao",
        value="the END OF THE RUNWAY STRIP (itself 60 m past the runway "
              "end; 30 m at code 1 non-instrument)",
        citation="ICAO Annex 14 Vol I 8th ed. §3.5.3 with §3.4.2; "
                 "CS ADR-DSN.C.215(a)(1), B.155",
        authority_class="shall"),
    RegEntry(
        field="resa_length_min_m", ruleset="icao",
        value="90 m from the strip end",
        citation="ICAO Annex 14 Vol I 8th ed. §3.5.3; CS "
                 "ADR-DSN.C.215(a)(1)",
        authority_class="shall"),
    RegEntry(
        field="resa_length_recommended_m", ruleset="icao",
        value="240 m (code 3/4); 30 m (code 1/2 non-instrument)",
        citation="ICAO Annex 14 Vol I 8th ed. §3.5.4; CS "
                 "ADR-DSN.C.215(a)",
        authority_class="should"),
    RegEntry(
        field="resa_length_recommended_m_instrument", ruleset="icao",
        value="240 m (code 3/4); 120 m (code 1/2 instrument)",
        citation="ICAO Annex 14 Vol I 8th ed. §3.5.4; CS "
                 "ADR-DSN.C.215(a)",
        authority_class="should"),
    RegEntry(
        field="strip_beyond_end_m", ruleset="icao",
        value="60 m (code 2, 3, 4); 30 m (code 1 non-instrument)",
        citation="ICAO Annex 14 Vol I 8th ed. §3.4.2; CS ADR-DSN.B.155",
        authority_class="shall"),
    RegEntry(
        field="strip_beyond_end_m_instrument", ruleset="icao",
        value="60 m at every code, including code 1 instrument",
        citation="ICAO Annex 14 Vol I 8th ed. §3.4.2; CS ADR-DSN.B.155",
        authority_class="shall"),
    # ── F-10 · the two lip families ───────────────────────────────────
    RegEntry(
        field="strip_lip_min_down_slope", ruleset="faa",
        value="runway / shoulder / stopway edge: 3 %-5 % negative over "
              "10 ft (3 m)",
        citation="AC 150/5300-13B Chg 1, Figure 3-33 Detail A note 2 "
                 "(p. 3-57)",
        authority_class="Standard",
        note="Lip family 1. Verbatim: 'Maintain between a 3% -5% "
             "negative grade for 10 ft (3 m) of unpaved surface "
             "adjacent to the paved surface.'"),
    RegEntry(
        field="strip_lip_min_down_slope", ruleset="icao",
        value="runway / shoulder / stopway edge: the first 3 m shall be "
              "negative and may be as great as 5 %",
        citation="ICAO Annex 14 Vol I 8th ed. §3.4.15 final clause; "
                 "CS ADR-DSN.B.185(a)",
        authority_class="shall"),
    RegEntry(
        field="taxiway_lip_min_down_slope", ruleset="faa",
        value="taxiway / taxilane / apron edge: 5 ±0.5 % ⇒ 4.5 %-5.5 % "
              "over a minimum of 10 ft (3 m)",
        citation="AC 150/5300-13B Chg 1, ¶4.14.2 Standards item 4 "
                 "(p. 4-46)",
        authority_class="Standard",
        note="Lip family 2, and NOT the runway band: steeper at the "
             "floor (4.5 vs 3.0) and above the runway ceiling (5.5 vs "
             "5.0). Written for 'an unpaved surface adjacent to a "
             "paved surface', so it reaches apron edges too."),
    RegEntry(
        field="taxiway_lip_min_down_slope", ruleset="icao",
        value="none — the taxiway-strip clause states flush, an up cap "
              "and a down cap, and no lip",
        citation="ICAO Annex 14 Vol I 8th ed. §3.11.5; CS "
                 "ADR-DSN.D.330(b) — absence verified by full read",
        authority_class="absent",
        note="F-3: the ICAO taxiway lip the repo applies today is "
             "UNSOURCED."),
    RegEntry(
        field="taxiway_lip_carved_out_of_band", ruleset="faa",
        value="the lip is carved OUT of the 1.5-5 % TSA band",
        citation="AC 150/5300-13B Chg 1, ¶4.14.2 Standards item 5 "
                 "(p. 4-46) — 'except as noted in subparagraph 4 above'",
        authority_class="Standard"),
    # ── F-11 · taxiway shoulder width by TDG ──────────────────────────
    RegEntry(
        field="taxiway_shoulder_width_m_by_tdg", ruleset="faa",
        value="per side: 10 ft (3.0 m) TDG 1A/1B, 15 ft (4.6 m) 2A/2B, "
              "20 ft (6.1 m) 3/4, 30 ft (9.1 m) 5/6",
        citation="AC 150/5300-13B Chg 1, Table 4-2 row 'Taxiway "
                 "Shoulder Width' (p. 4-10), via ¶4.13.1 Standards "
                 "item 1",
        authority_class="Standard",
        note="DISCREPANT KEY (F-11): the repo carried this 'by ADG'. "
             "Width is TDG-keyed; PROVISION stays ADG-keyed."),
    RegEntry(
        field="taxiway_shoulder_width_m_tdg6_four_engine", ruleset="faa",
        value="40 ft (12.2 m) where the most demanding aircraft has "
              "four engines and is TDG 6",
        citation="AC 150/5300-13B Chg 1, Table 4-2 footnote 3 (p. 4-10)",
        authority_class="Standard"),
    RegEntry(
        field="taxiway_shoulder_paved_from_adg", ruleset="faa",
        value="paved taxiway shoulders for ADG-IV and larger",
        citation="AC 150/5300-13B Chg 1, ¶4.13.1 Standards item 2",
        authority_class="Standard"),
    RegEntry(
        field="taxiway_plus_shoulders_total_width_m", ruleset="icao",
        value="overall taxiway + shoulders ≥25 m (C), 34 m (D), 38 m "
              "(E), 44 m (F); no per-side width, no slope number",
        citation="ICAO Annex 14 Vol I 8th ed. §3.10.1; CS "
                 "ADR-DSN.D.305(a)",
        authority_class="should"),
    # ── R24 · TOFA back slope ─────────────────────────────────────────
    RegEntry(
        field="tofa_back_slope_ratio", ruleset="faa",
        value="≤4:1 (25 % rise) where a TOFA back slope is necessary",
        citation="AC 150/5300-13B Chg 1, ¶4.14.2 Standards item 6b "
                 "(p. 4-46) + Figure 4-29 (p. 4-45)",
        authority_class="Standard",
        note="R24, new at the 2026-08-08 primary read. A ceiling "
             "(cut), never a mandate to shape. Its absence left the "
             "FAA taxiway branch with no far-zone ceiling at all. The "
             "TOFA SIDE slope, item 6a, stays QUALITATIVE — 'design "
             "transverse gradient to promote positive drainage away "
             "from the TSA', no number, unlike the runway ROFA's S-4 — "
             "so no field encodes it."),
    RegEntry(
        field="tofa_back_slope_ratio", ruleset="icao",
        value="none — ICAO has no object-free-area family; §3.11.6 caps "
              "ground beyond the graded portion at 5 % up or down",
        citation="ICAO Annex 14 Vol I 8th ed. §3.11.6; CS "
                 "ADR-DSN.D.330(c)",
        authority_class="absent"),
    # ── R20 / ruling 2 · the 1.0 % taxiway cross-fall ─────────────────
    RegEntry(
        field="taxi_transverse_min", ruleset="faa",
        value="1.0 % minimum cross-fall, centreline to pavement edge "
              "(the band is 1.0-1.5 %)",
        citation="AC 150/5300-13B Chg 1, ¶4.14.2 Standards item 1a "
                 "(p. 4-46); Table 3-6 row S-1 for the runway twin",
        authority_class="Standard",
        note="BIND THE MINIMUM, NOT THE CROWN FORM: the cross-fall is "
             "a Standard, the centre crown only a Recommended Practice "
             "on the same page, and item 1c admits a constant-slope "
             "shed section."),
    RegEntry(
        field="taxi_crown_form_binding", ruleset="faa",
        value="the centre crown is NOT binding",
        citation="AC 150/5300-13B Chg 1, ¶4.14.2 Recommended Practices "
                 "item 2 (p. 4-46) — 'The ideal configuration is a "
                 "center crown…'",
        authority_class="Recommended Practice"),
    RegEntry(
        field="taxi_transverse_min", ruleset="icao",
        value="1.0 %, adopted as a named house constant; ICAO itself "
              "states NO minimum and no crown, only 'sufficient to "
              "prevent the accumulation of water' and a 1.5 % (C-F) / "
              "2 % (A/B) ceiling",
        citation="RULINGS 2026-08-08 reg-set ruling 2, standing in for "
                 "ICAO Annex 14 Vol I 8th ed. §3.9.11 / CS "
                 "ADR-DSN.D.280(b)",
        authority_class="house constant (PROVISIONAL)",
        note="F-6: the owner took reading (b) of Q2. House, not "
             "cited — a future ICAO amendment stating a real floor "
             "REPLACES this rather than re-blessing it. 1.0 % sits "
             "inside the ICAO ceiling with 0.5 pp of headroom."),
    # ── Q5 · the 105 m precision strip is DROPPED, not encoded ────────
    # RULINGS 2026-08-08 "105 m precision strip DROPPED (owner;
    # supersedes the same-day adoption)" — specification values only.
    # There is deliberately NO RegEntry: a provenance row would make the
    # value look encodable.  The Annex 14 §3.4.8 Note stays recorded as
    # UNADOPTED guidance in docs/specs/fabric-model-reg-set.md §2.1.
    # ── ruling 1 · the graded-strip mandatory DOWN ────────────────────
    RegEntry(
        field="strip_band_min_down_slope_authority", ruleset="faa",
        value="1.5 % minimum fall across the graded strip (band 1.5-5 % "
              "AAC-A/B, 1.5-3 % AAC-C/D/E)",
        citation="AC 150/5300-13B Chg 1, Table 3-6 row S-3 (p. 3-60) + "
                 "¶3.16.5 item 6",
        authority_class="Standard",
        note="KCLT keeps the FAA form (ruling 1)."),
    RegEntry(
        field="strip_band_min_down_slope_authority", ruleset="icao",
        value="none — a 2.5 % (code 3/4) / 3 % (code 1/2) CEILING and "
              "the 3 m negative lip, with no minimum stated anywhere",
        citation="ICAO Annex 14 Vol I 8th ed. §3.4.15; CS "
                 "ADR-DSN.B.185(a); dropped by RULINGS 2026-08-08 "
                 "reg-set ruling 1 (PROVISIONAL)",
        authority_class="absent",
        note="F-2. PROVISIONAL: the owner revisits at the sim look at "
             "a strip without the band. Strip bands stop being emitted "
             "at SPJC/SPLP/CYXY/HECA once W2 flips the consumer."),
    # ── F-1 · the ICAO instrument graded-strip key ────────────────────
    RegEntry(
        field="strip_half_width_m_instrument", ruleset="icao",
        value="graded half-width 40 m (code 1 and 2), 75 m (code 3 and "
              "4) on an INSTRUMENT runway",
        citation="ICAO Annex 14 Vol I 8th ed. §3.4.8; CS "
                 "ADR-DSN.B.175(a)",
        authority_class="should",
        note="F-1: the live table is the NON-instrument one (§3.4.9), "
             "which gives 30 m at code 1. Affects code-1 instrument "
             "runways only — none in the five-airport battery."),
    RegEntry(
        field="strip_half_width_m_instrument", ruleset="faa",
        value="none — the AC has no instrument/non-instrument split; "
              "Appendix G keys AAC × ADG × visibility minimum instead",
        citation="AC 150/5300-13B Chg 1, App. G Tables G-1…G-12",
        authority_class="absent"),
)

#: ``(ruleset, field)`` → :class:`RegEntry`.  The lookup a twin uses to
#: prove every W1 field has provenance.
REG_SET_ENTRY_INDEX = {(e.ruleset, e.field): e for e in REG_SET_ENTRIES}


def reg_entry(field: str, ruleset: str = "both"):
    """The :class:`RegEntry` for ``field`` under ``ruleset``, falling
    back to a ``"both"`` entry.  ``None`` when the constant carries no
    provenance record — which, for a W1 field, is a test failure."""
    return (REG_SET_ENTRY_INDEX.get((ruleset, field))
            or REG_SET_ENTRY_INDEX.get(("both", field)))


# ── GROUNDSIDE DRAINAGE MINIMUM (§B3, region-invariant) ───────────────
# The lot/service-road precedent (docs/RULINGS.md 2026-08-03): no
# aviation authority regulates a landside grade, so there is no FAA/ICAO
# split to apply and the constant stays out of the registry.  Every
# civil source carries a minimum in the 0.6-2 % range (the constants
# round's research trail cites Iowa SUDAS §8B-1 among others); 1.0 % is
# the PROVISIONAL mid-range value.  OWNER QUESTION 3 — the owner
# approves the number exactly as he approved lot 5 % / service 8 %.
#
# OWNER QUESTION 3 IS ANSWERED, AND THE ANSWER IS NO LAW (RULINGS
# 2026-08-13b, amended by the 2026-08-14 scope clarification: what
# retires is "ADDING drainage curvature (crown / minimum-slope
# requirements) to TAXIWAY and ROAD pavement surfaces; those may be flat
# for the sim").  This constant IS that landside requirement, so nothing
# reads it any more — ``grade_law._DRAINAGE_MIN_GROUNDSIDE_ROLES`` is the
# empty set.  The APRON minimum (the rulesets' own
# ``apron_min_drainage_grade``, FAA §5.9.1.1) did NOT retire and binds as
# before.
#
# KEPT, not deleted: the owner withdrew the LAW, not the constants
# round's research trail, and a later version that re-opens landside
# drainage should find the number and its citations here rather than
# re-derive them.  Reading it again re-instates a retired law and needs
# its own ruling.
GROUNDSIDE_MIN_DRAINAGE_GRADE = 0.010
GROUNDSIDE_MIN_DRAINAGE_GRADE_PROVISIONAL = True

# ── RECORDED, NOT BOUND — the crown minimum (owner question 5) ────────
# FAA Table 3-6 S-1 puts a 1.0 % MINIMUM on the runway transverse grade
# (1.0-2.0 % AAC A/B, 1.0-1.5 % AAC C/D/E) and §4.14.2 item 1a puts the
# same 1.0 % minimum on taxiways; ICAO §3.1.19 says the runway transverse
# "should not exceed 1.5 per cent or 2 per cent, as applicable, nor be
# less than 1 per cent except at runway or taxiway intersections".
# BINDING IT MODELS A REAL CROWN ON EVERY RUNWAY AND TAXIWAY — a visible
# cross-section change at every airport (~22 cm of rise on a 45 m runway
# at 1 %).  That is an owner-intent question, not an implementation
# choice, so the values are CARRIED on the rulesets
# (``runway_transverse_min`` / ``taxi_transverse_min``) and READ by the
# validator as an informational class, but no generation-binding
# constraint asserts them.  Flip = give the transverse solver rows a
# lower bound as well as an upper one (§B2 machinery, one line).
# BOUND ON RUNWAYS (owner ruling d48bc0a, 2026-08-05): "this version
# implements ONLY (1) runway crowns and (2) pavement-edge (unpaved areas)
# drainage… RUNWAY CROWNS: generated and bound (this answers open question
# Q5 for runways — the crown minimum BINDS on runways; taxiway/apron
# crowns stay recorded-unbound with citations)."  So the answer is
# PER-FAMILY, not one global flag: generation may not emit a runway crown
# flatter than the ruleset minimum, while the taxiway minimum stays an
# informational class with its citation intact.
CROWN_MINIMUM_BOUND_RUNWAYS = True
CROWN_MINIMUM_BOUND_TAXIWAYS = False

# ── RECORDED, NOT BOUND — the honest inventory tail (spec §"Recorded") ─
# Each has its citation so the gap census stays complete; none is
# silently dropped.
#   * ICAO effective slope ≤1 %/2 % (§3.1.13).
#   * Runway sight distance (ICAO §3.1.17) and taxiway sight distance
#     (§3.9.10).
#   * PVI spacing: ICAO §3.1.18 max(K·Σ|Δg|, 45 m) with K =
#     30 000/15 000/5 000 by code number; FAA §3.16.1 250 ft × Σ|Δg%|
#     (AAC A/B) and 1 000 ft × Σ|Δg%| (AAC C/D/E).
#   * Taxiway vertical curves: ICAO §3.9.9 1 %/30 m (C-F), 1 %/25 m
#     (A/B); FAA §4.14.1.1.3 100 ft (30.5 m) per 1 %, max change 3.0 %,
#     none below 0.40 %.
#   * Stopway arc relaxation: ICAO §3.7.2(b) 0.3 % per 30 m.
#   * Runway/runway intersections: FAA §3.16.4 — 3 in (76 mm) maximum
#     crown-to-edge difference on the higher-category runway, 150 ft
#     (46 m) minimum transition, 0.5 % minimum transverse for positive
#     drainage.
#   * TOFA back slope max 4:1 (FAA §4.14.2 item 6).
#   * Apron taxilane recommended maxima 1.5 % / 2.0 % by weight
#     (FAA §5.9.2.1.2-.3) — the repo binds the stricter 1 % apron cap
#     (owner constant), which contains them.
#   * NFPA 415 fuelling-pavement slope (FAA §5.9.1.2 cross-reference).


# ── PROJECTION SELF-LIMITS, RE-DERIVED (debug lane A 2026-08-05) ────────
# Owner directive relayed 2026-08-05: "every loop cap, retry bound and
# self-limit constant in route_profile/* gets re-derived from what the law
# demands, not what prototype fear chose — change it or document why the
# law itself sets it."
#
# WHAT THE LAW DEMANDS.  The projection is a POCS / Gauss-Seidel sweep over
# the law-edge graph.  The law demands a CERTIFIED surface — every edge
# inside its slab to ``tol`` — and says nothing whatever about a number of
# sweeps.  A sweep cap is therefore NOT a law quantity: it is a
# NON-TERMINATION GUARD, and the only honest derivation of its magnitude is
# the propagation distance a correction must travel, which for a
# nearest-neighbour sweep is ONE law edge per sweep.  The bound the law
# implies is thus the longest law-edge path in the graph (its diameter);
# the node count ``n`` is that path's trivial upper bound.
#
# WHERE WE WERE — measured, not asserted (debug lane A, integrate/
# evidence, composed SPJC and HECA):
#     [stall-report] edges=127520 n=72472: UNCERTIFIED EXIT at sweep
#     2400/2400 ... active violating edges 1349; worst residual 0.146
# The hand-set guard was BINDING — the loop spent its whole budget and
# still exited with 1,349 edges over cap, so on those airports the SURFACE
# WAS DECIDED BY THE GUARD rather than by convergence.  A non-termination
# guard that chooses a surface is a defect, not a tuning question, and no
# hand-set number can be proved above a graph it has never seen.
#
# BE PRECISE ABOUT THE "~30x" IN THE LANE-A WRITE-UP: it compared 2,400 to
# ``n`` = 72,472 — the TRIVIAL bound on a path length, not that graph's
# diameter.  The BFS bound below is far tighter, and it is entirely
# possible that on this graph it lands NEAR 2,400.  That would not make
# the change cosmetic — it would mean the 2400/2400 exit was never budget
# exhaustion at all but an EMPTY POLYTOPE wearing a cap's clothing, which
# is precisely the confusion a derived budget removes and the new exit
# report names.
#
# WHAT LANDED (2026-08-05).  The four per-role constants are DELETED.  The
# budget is DERIVED PER PROJECTION, FROM THE PROJECTION'S OWN GRAPH:
#
#     budget = clamp(SWEEP_BUDGET_SLACK × hop_eccentricity_bound(edges, n),
#                    SWEEP_BUDGET_MIN, SWEEP_BUDGET_MAX)
#
# ``hop_eccentricity_bound`` is one BFS per connected component from an
# arbitrary member (``one_solve._hop_eccentricity_bound``, O(V+E), run once
# per projection, never inside the sweep loop): a BFS from any node gives
# that component's eccentricity ``e``, and the hop-diameter is at most
# ``2e``, so ``2·max_c e_c`` bounds the propagation distance of the WHOLE
# graph including a disconnected one.
#
# CONSEQUENCE, and the point of the change: an UNCERTIFIED EXIT no longer
# means "we ran out of the number someone typed" — the budget is derived
# rather than typed.
#
# ⚠ THE INFERENCE THAT USED TO STAND HERE IS FALSE, AND THIS FILE ALREADY
# RECORDS ITS FALSIFICATION ~70 LINES BELOW.  The old text read: "With the
# budget provably above the graph's propagation distance, it means the
# polytope is EMPTY."  The sweeps ladder measured otherwise — ~33 % of
# HECA's and ~57 % of HEAZ's fp#8 residual closes with sweeps ALONE — and
# the derivation's SHAPE is why: a hop-diameter bound prices BALLISTIC
# propagation while cyclic Gauss-Seidel POCS propagates DIFFUSIVELY
# (distance ~ √sweeps), so the bound is quadratic in the diameter, not
# linear.  Being above a ballistic bound therefore says nothing about the
# polytope.  Keeping the claim here while the measurement sat below it is
# the shape of defect the cycle-7.5 instrument sweep exists to remove
# (RULINGS 2026-08-06, "Instrument truth is law", binding point 2).
#
# WHAT AN UNCERTIFIED EXIT ACTUALLY MEANS: the sweep loop stopped without
# a KKT certificate, by one of four MEASURED criteria (materiality,
# convergence-patience, caller's bound, hard cap).
# ``one_solve._uncertified_exit_report`` now prints that criterion, the
# constants that define it, the n_material trajectory and the derived
# budget with the eccentricity bound it came from — numbers the debug
# phase can attribute without re-deriving anything, and WITHOUT a claim
# about the feasible set.  The one licensed infeasibility statement in
# that module is the ``L > U`` envelope gap on raw-law budgets, which is a
# proof and is frame-stamped as one.
#
# COST is deliberately NOT priced here.  The sweep loop exits on its KKT
# certificate, so a converging graph pays for convergence and not for the
# budget; only a genuinely non-converging projection spends the extra
# sweeps, and that projection is a defect report.  The wall-time arm
# belongs to the test phase (docs/RULINGS.md 2026-08-05,
# build-complete-then-debug).

# ══════════════════════════════════════════════════════════════════════
# FLAT-SITE DETECTOR (report-only)
# ══════════════════════════════════════════════════════════════════════
# docs/specs/flat-site-detector-spec.md (2026-08-09, FROZEN), phase 1 of
# the owner's charter "we want to see if we can implement a
# simplification for airports like OTHH that are pretty much at sea
# level, and are genuinely flat".  The detector (auto_patch/flat_site.py)
# MEASURES and RECORDS; no solver, emitter or law reads these values.
#
# THE MEASURED FOUNDATION (spec section 1, 2026-08-09 — cited, never
# re-derived).  OTHH, the type specimen: all four CIFP thresholds 13 ft =
# 3.96 m, spread 0; apt.dat 13 ft; the pack's 9,226 non-drainage object
# seat requests median 4.00 m (|delta| vs CIFP 0.04 m, p95-p5 2.17 m);
# and the raw DEM (Viewfinder 3-arcsec, 93 m posts, integer metres) over
# the airport extent reads median 0 m — 4 m BELOW instrument truth, 69 %
# exactly 0 (coastal/reclaimed void-fill) — with p95-p5 6.0 m, plane-fit
# slope 0.067 % and residual std 1.82 m.  Every metre of "relief" the
# solver chases there is DEM noise.  The negative type specimen is HECA:
# ~85 m of REAL relief, DEM and CIFP agreeing, which must never classify
# flat.

# S2.  The MARGIN RING around (pavement u boundary).  REPORT-ONLY since
# the v3 amendment (spec section 2 (a), owner 2026-08-09): the gate
# statistics are taken over PAVEMENT u BOUNDARY alone, and the ring is
# kept as audit context in the record's ``s2_ring_*`` fields.
#
# WHY IT LOST ITS VETO.  The flat-site mode flattens the AIRPORT and
# feathers outward, so surrounding terrain has no standing to refuse it:
# VMMC's flat 1.73 km2 strip was being refused by Taipa's hills sitting
# in a 3.03 km2 ring — measured 2026-08-09 at ring relief 38.11 m and
# slope 0.70 % against pavement figures of 7.31 m and 0.165 % that would
# have passed.  The case the ring guarded — an airport whose own
# surfaces hide relief — is carried by the pavement statistics, S1 and
# S4.  200 m remains the scale at which the adjacent-ground zones stop
# grading and raw DEM resumes, so the reported ring is still the band
# the mode's feather has to cross.
FLAT_SITE_MARGIN_M = 200.0

# ══════════════════════════════════════════════════════════════════════
# FLAT-SITE MODE (phase 2) — the DEM SOURCE SUBSTITUTION
# ══════════════════════════════════════════════════════════════════════
# docs/specs/flat-site-mode-spec.md (2026-08-09, FROZEN).  When the
# detector above returns ``flat_candidate`` for an airport, DEM prep
# manufactures a SYNTHETIC CONSTANT INSET at the threshold-consensus Z0
# over the detector's own extent and feeds it through the EXISTING
# airport-inset feathering machinery — the same path a Copernicus/LIDAR
# inset takes today.  It is a DEM SOURCE SUBSTITUTION, not a new solve
# path: everything downstream is unchanged and runs against a truthful
# flat input.  ``not_flat`` / ``lidar_credible`` / ``no_data`` airports
# take the normal path byte-identically (spec §3.1).
#
# DEFAULT ON (spec §2.2).  ``O4_FLAT_SITE_MODE=0`` restores pre-change
# behaviour everywhere — the whole-feature kill switch, and the arm the
# degeneracy twins measure byte-identity against.
FLAT_SITE_MODE = _os.environ.get("O4_FLAT_SITE_MODE", "1") == "1"

# R11-1 (docs/specs/round11-kmci-flat-claim-spec.md) — the BELT-AND-
# SUSPENDERS bound on a claimed-object CLUSTER extension.  A cluster
# whose centroid lies further than this from the claiming airport's own
# apt.dat extent is refused with a counted finding, whatever the claim
# machinery said: HZMB, the motivating VHHH case, is ~1 km out, while
# KFLV (Z0 234.24 m) reached 19 km to claim the KMCI pack's placements
# and flattened KMCI's real ~300 m terrain under 12 synthetic insets.
# Distance, not count, is what separates those two.
FLAT_SITE_CLUSTER_MAX_KM = float(
    _os.environ.get("O4_FLAT_SITE_CLUSTER_MAX_KM", "5.0"))


# ══════════════════════════════════════════════════════════════════════
# HECA APRON ROUND 2 (docs/specs/heca-apron-round2-spec.md, 2026-08-25)
# ══════════════════════════════════════════════════════════════════════
# Three constants and two flags, one per spec section.  The evidence is
# the 2026-08-25 HECA apron attribution: the same-spot cliff (a FEED GAP
# in the apt.dat taxi-route graph — taxiway J ends at node 462 and the
# next route starts 254 m north at node 470, no edge between and OSM
# empty there, so the slice cuts NO interior vertices and the patch
# carries a 215 x 430 m NODELESS region) and the back-edge ripples (the
# ``graded_strip`` band was a per-node DEM clamp with no coupling and no
# fairing, so terrain bumps passed straight through at 0.5-1.1 m).


# ══════════════════════════════════════════════════════════════════════
# ROAD ↔ AIRSIDE CROSSING CONFORMANCE
# (docs/specs/road-airside-crossing-conformance-spec.md, 2026-08-26;
#  owner sim read of 1.0.260, RULINGS 2026-08-26b item 2)
# ══════════════════════════════════════════════════════════════════════
# Owner: "Service roads crossing taxiways, like here: 30.104671,
# 31.3973462, have to grade smoothly to match the apron elevation, not
# leave a cliff."  AIRSIDE IS KING: the road takes the airside value and
# the airside surface feels ZERO pull.
#
# WHY NO STANDING LAW FIRES THERE (measured, patch
# ``/tmp/harness/HECA_20260826T213425.osm``).  Three near-misses, one
# defect:
#   * the 2026-08-25b edge-conformance term is scoped
#     ``APRON_CONTACT_ROLES = {"apron"}`` AND keys on literally shared
#     edge vertices — the road stands 1.5 m from junctions -10250/-10257
#     with an ``adjacent_ground`` strip between and shares NO node, so it
#     matches neither half;
#   * the 2026-08-25h apron-spine complement derives from that same
#     apron contact, so the spine stops at the apron edge;
#   * the free-road width test (2026-07-27 + R7a) reads WIDTH ONLY, so
#     the road's crossing stretch — the centerline runs at 0.00 m INSIDE
#     junction rings -10250 / -12453 / -12452 / -12708 for tens of
#     metres — prices as FREE road (axis 709, cap 0.08) against ambient
#     terrain while the pavement it crosses sits ~4 m higher.
#
# §1.1 CONTACT POPULATION: a service-road centerline stretch whose
# cross-section stands in AIRSIDE pavement (``enclaves.
# ENCLAVE_AIRSIDE_ROLES`` — THE canonical register, imported, never
# re-spelled) is a CONFORMING stretch, priced at the crossed surface's
# cap instead of the road's.
# §1.2 VALUES: the stretch is PINNED to the airside solved surface at
# its entry/exit of the airside polygon; between pins it rides that
# surface, away from it the road transitions at ``SERVICE_ROAD_MAX_GRADE``.
# The pins are ONE-DIRECTIONAL — they READ ``elev`` at two airside ring
# vertices and WRITE only service nodes, the 2026-08-15 proximity-mouth
# posture, whose recipe/hold/reseat machinery they reuse verbatim.
#
# DEFAULT ON.  ``O4_ROAD_AIRSIDE_CROSSING_CONFORM=0`` mints no conforming
# stretch and no pin, so every downstream reader sees the pre-ruling
# graph byte for byte.
ROAD_AIRSIDE_CROSSING_CONFORM = (
    _os.environ.get("O4_ROAD_AIRSIDE_CROSSING_CONFORM", "1") != "0")

# §1.1's 25b CONTACT-SET WIDENING, on its own gate (spec Amendment 2 §2).
# Under adoption-only values the widening carries NONE of this law's
# acceptance, and it is the last term in the arm that can still reach the
# AIRSIDE solve — through the lateral pass's cuts, which change road ring
# geometry and therefore ``grade_graph.build_context``'s membership sets.
# ``O4_ROAD_AIRSIDE_CONTACT_WIDEN=0`` is the Fable-authorized diagnostic.
ROAD_AIRSIDE_CONTACT_WIDEN = (
    _os.environ.get("O4_ROAD_AIRSIDE_CONTACT_WIDEN", "1") != "0")

# ── EDGE CONTACT IS A VALUE LAW, NOT A CAP LAW ───────────────────────
# (owner 2026-08-28e, HECA round 5 items 2/3/4; spec
# ``docs/specs/heca-round5-drainage-and-ramps-spec.md`` LAW 2, verbatim:
# "THE DEFECT IS SCOPING, NOT A MISSING CONSTANT: all four stretches
# carry ``o4_grade_law_cap 0.010000`` — classified as APRON SPINES …
# even where the owner says they have left the apron … fix the scoping
# so the stretch beyond the apron prices and solves at the 8 % free
# class."  ``SERVICE_ROAD_MAX_GRADE`` IS that class and it already
# exists: this round adds NO law constant and changes none.)
#
# ``lateral_contiguity.edge_shared_roles`` is ring-level by construction
# — 25b put "the road ring" under the apron's law — so a road that meets
# airside pavement at an END FACE carried 1 % along its whole run.  At
# HECA (this tree, arm r5base) that is service_road 2863 held at 0.010000
# over the 130 m it runs from the apron to taxiway junction -12711, and
# 2854 / 2859 likewise; the owner's ramps (3.5 %, 6.4 % and a 6.6 m
# descent) are all lawful under the 8 % class and impossible under 1 %.
#
# ON ⇒ contact binds VALUES only (the canonical-identity welds
# and the apron-CONTACT DATUM seeding, both untouched) and the CAP comes
# from the LATERAL walk, which still reads an apron a road stands inside
# or alongside.  ``O4_ROAD_CONTACT_CAP_SCOPE=0`` restores the ring-wide
# contact pricing byte-identically.
#
# DEFAULT OFF AT MERGE (Fable, 2026-08-28, merge 52d54c6e): the scoping
# alone re-prices the stretches at 8 % but NO PASS yet builds the ramp
# profile (round-5 spec law 3 — un-implemented), so the measured effect
# of ON today is item-2's site 0.70 m WORSE (|de| 1.76 → 2.46 m) plus 9
# MOVED airside rows against the zero-moved gate.  The road-profile
# round (one-way weld + whole-path ≤8 % profile pass) flips this ON in
# the same arm that closes the cliffs; until then OFF is byte-identical
# to the pre-round tree (proven at CYXY/SPJC).
# DEFAULT ON since round 5b (spec ``free-road-profile-pass-spec.md``
# law 4, "one flag day, one measured round"): the scoping shipped OFF at
# 52d54c6e/9ac6ee55 because re-pricing alone builds no profile — it left
# the cliffs and made item 2's site 0.70 m worse.  The profile pass
# beside it is what the free class was being scoped FOR.
# …AND FLIPPED BACK OFF BY THE MEASUREMENT (lane/hecar5b).  The round-5b
# arm was specced to flip this ON beside the profile pass; the profile
# pass did not meet its acceptance (the pass itself is RETIRED — see the
# note below), so
# the scoping goes back to the state 9ac6ee55 put it in until the metric
# ruling lands.  Measured with BOTH on: HECA 6820 -> 7230 (+410).
ROAD_CONTACT_CAP_SCOPE = (
    _os.environ.get("O4_ROAD_CONTACT_CAP_SCOPE", "1") != "0")

# THE FREE-ROAD PROFILE PASS LIVED HERE — RETIRED 2026-08-31 with its
# four flags (RULINGS 31b, spec linear-transport-redesign-spec.md §3.1).
# Its chord/self-pin model made 86 % of HECA's road stations a straight
# line between end values, emitting an 8 %-lawful hill dead flat
# (POSTMORTEM-20260831 Task A).  ONE law now: the core clamps general
# roads (O4_Vector_Utils.cap_lipschitz_profile) and
# ``road_transition.solve_road_transitions`` profiles the airside-contact
# transition with the SAME function.  Deleted, not gated (29f).
# ── THE ROAD'S OWN PATH METRIC (owner ruling 2026-08-28, round-5b spec
# Amendment 1 clause 1) ──────────────────────────────────────────────
# "WITHIN-SHAPE ROAD-FAMILY PAIRS ARE PRICED ALONG THE ROAD'S OWN PATH
# METRIC — the route-metric-within-shape precedent extended to the road
# family."  ONE implementation (``grade_law.road_pair_distance``, applied
# in ``grade_graph.shape_constraints``), so the census and the solve
# cannot price one road pair at two distances.  It composes with the
# STANDING gap-chord skip in ``grade_law.classify_pair`` ("a non-adjacent
# chord that leaves the pavement is not a surface path"), which is the
# ruling's other half.  "0" restores the euclidean chord exactly.
ROAD_PATH_METRIC = (
    _os.environ.get("O4_ROAD_PATH_METRIC", "1") != "0")


# ── THE CUMULATIVE CAP-DISTANCE (lane/rampsites, site-first re-open;
# spec ``site-first-reopen-spec.md`` "Open mechanism question") ───────
# The per-station cap vector (Amendment 2 clause 1) is a Lipschitz bound
# whose constant VARIES along the chain.  The retired free-road pass's
# envelope read it as ``min(cap over the span) x span``, so ONE 1 %
# station anywhere on a chain priced the WHOLE chain at 1 % — and a
# chain whose pinned ends then failed that bound was declared infeasible
# and left EXACTLY as the solve made it, ramp unbuilt and cliff intact.
# MEASURED on this tree, CYXY control build ``cyxybase`` (body
# 1ff1faab4b86): all SEVEN refused chains needed 1.3-4.3 % over their
# own spans, against cumulative allowances of 2.4-19.2 m; five of the
# seven are feasible by metres and were refused by the metric alone.
# The correction integrates instead: each interval contributes its own
# cap times its own length, so a 1 % station bounds the grade through
# its own neighbourhood and nothing beyond it — which is the owner's
# 2026-08-28e "once it LEAVES the apron it can descend at up to 8 %"
# read at the granularity the cap actually lives at.


# ══════════════════════════════════════════════════════════════════════
# HECA ROUND 4 (docs/specs/heca-round4-spec.md; owner sim read RULINGS
# 2026-08-28b items 1/2/3/5, attribution lane/hecar2 843137cb).  Five
# flags, ALL DEFAULT ON, each OFF byte-identical.
# ══════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# PADS AS BAND-BOUNDED VARIABLES (owner rulings RULINGS 2026-08-27 late,
# "pads move within their band" + "GRADE LAW OUTRANKS SHARED-DATUM
# PRESERVATION"; spec docs/specs/pads-as-band-variables-spec.md §1.5)
# ══════════════════════════════════════════════════════════════════════
#
# Owner's words: *"why anchor the building pads at all, but allow them to
# move — within their band — to accommodate the ideal pavement grade?"*
#
# A DERIVED AIRSIDE PAD IS ONE FREE FLAT VARIABLE whose DOMAIN is the
# INTERSECTION of the narrowed band intervals over its RING VERTICES (the
# pad is flat: one value must be lawful at every vertex).  The seat is no
# longer CHOSEN ahead of the narrowing and then defended — it is the value
# the joint pass settles on inside that domain, which is the direct answer
# to the ``BAND_SEAT_ANCHORS`` refutation recorded above ("a rigid
# pre-committed seat contradicts the narrowing computed after it").
#
# THE FLAG, DEFAULT ON.  ``O4_PADS_BAND_VARIABLES=0`` restores the
# ring-median / frontage-box seat pass exactly — same domains, same
# targets, same coupling, no pack-group variable, no split ledger, no
# pad-domain contradiction row: BYTE-IDENTICAL to the pre-ruling build
# (spec §1.5).


# ── STRICT CLAIM AT A SHARED NODE — A CONTACT IS A VALUE QUESTION, ────
#    NEVER A CAP QUESTION (owner 2026-08-29c; spec
#    ``docs/specs/runway-crossing-strict-claim-spec.md``).
#
# Two enforcement points, two gates, so each arm is attributable on its
# own.  ``layout.AUTHORITY_PRECEDENCE`` is THE claimant order both read
# (runway > taxi family > apron > building > road > groundside) — no
# second rank table is minted here.
#
# (1) THE CAP.  ``grade_law.classify_pair``'s road-carve relaxation
# raised ANY host's pair to ``SERVICE_ROAD_MAX_GRADE`` when both
# endpoints stood in the service-road carve zone, with no guard on the
# host's own role.  Measured at HECA (owner's 1.0.267 patch, built
# 2026-08-29 10:27): runway 05C/23C ring -12210 carries THREE
# ``within_shape runway|runway`` rows priced at cap 8.0 (101.53 %,
# 85.19 %, 59.26 %) where the service corridor -12136 crosses it, while
# the same ring's rows 22-30 m away carry the lawful 1.5.  A
# runway|runway row at a foreign cap is structurally impossible under
# the owner's ruling: the strictest claimant's LAW wins at a contact.
# ON ⇒ the relaxation may not raise a pair above its host's own law
# when the host OUTRANKS the road roles.  ``O4_STRICT_CLAIM_CAP=0``
# restores the unguarded relaxation BYTE-IDENTICALLY.
STRICT_CLAIM_CAP = (
    _os.environ.get("O4_STRICT_CLAIM_CAP", "1") != "0")

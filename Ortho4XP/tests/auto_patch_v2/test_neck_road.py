"""A neck's road leg beyond its taxi routes' territory is the road
(``classify/neck_road``; owner sim read 2026-11-19, a fuel-farm loop road
read as a taxi junction)."""
from auto_patch_v2.classify import load_rules
from auto_patch_v2.classify.neck_road import road_beyond_routes, roads_under_decks
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

RULES = load_rules()
TERRITORY = box(0, 0, 60, 60)


def _no_stand(_p):
    return False


def test_road_wide_leg_beyond_the_territory_is_the_road():
    face = unary_union([TERRITORY, box(60, 20, 260, 31)])
    keep, roads = road_beyond_routes(face, TERRITORY, RULES, _no_stand)
    assert len(roads) == 1
    part, width = roads[0]
    assert abs(part.area - 200 * 11) < 1.0
    assert 9.0 < width < 12.0
    assert abs(keep.area - 60 * 60) < 1.0


def test_wide_remainder_stays_with_the_junction():
    face = unary_union([TERRITORY, box(60, 0, 260, 60)])   # 60 m wide: a plate
    assert road_beyond_routes(face, TERRITORY, RULES, _no_stand) == (None, [])


def test_a_stand_on_the_leg_keeps_it():
    face = unary_union([TERRITORY, box(60, 20, 260, 31)])
    stand = Point(150, 25)
    assert road_beyond_routes(face, TERRITORY, RULES,
                              lambda p: p.contains(stand)) == (None, [])


def test_no_territory_no_reading():
    face = box(0, 20, 200, 31)
    assert road_beyond_routes(face, None, RULES, _no_stand) == (None, [])


def test_of_a_corridor_page_only_an_arm_met_end_on_is_the_road():
    """KDFW ``pav1130``: the perimeter road, 4.8 km on a taxiway's page; a
    strip that runs along the taxiway is its shoulder."""
    arm = unary_union([TERRITORY, box(60, 20, 360, 28)])
    assert len(road_beyond_routes(arm, TERRITORY, RULES, _no_stand, True)[1]) == 1
    way = box(0, 0, 400, 60)
    along = unary_union([way, box(0, 60, 400, 68)])
    assert road_beyond_routes(along, way, RULES, _no_stand, True) == (None, [])


def test_past_a_taxiway_bridge_no_route_enters_is_the_road_below():
    """KDFW 32.884564, -97.039552: the highway lane south of the bridge."""
    deck, page = box(100, -50, 160, 50), box(0, 0, 400, 12)
    road, route = LineString([(0, 6), (400, 6)]), LineString([(130, -50), (130, 50)])
    keep, roads = roads_under_decks(page, deck, [], [road], False, RULES)
    assert abs(sum(p.area for p, _w in roads) - 340 * 12) < 1.0
    assert abs(keep.area - 60 * 12) < 1.0
    # a taxi route on the page beside the deck keeps that part
    beside = LineString([(160, 6), (400, 6)])
    keep, roads = roads_under_decks(page, deck, [route, beside], [road], False, RULES)
    assert abs(sum(p.area for p, _w in roads) - 100 * 12) < 1.0
    # no deck, nothing below one
    assert roads_under_decks(page, None, [], [road], False, RULES) == (page, [])

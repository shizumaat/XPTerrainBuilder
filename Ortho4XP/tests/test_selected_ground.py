"""``O4_Selected_Ground``: where an airport's lidar points go, and what they
never touch.  Synthetic lattices; no network, no X-Plane, no mesher."""

import pickle
import types

import numpy
import O4_Selected_Ground as SELECTED
import O4_Triangle_Binary as TRI_BIN
import pytest
import shapely

STEP = 3.0 / 111120.0


def _box(lidar):
    (rows, cols) = lidar.shape
    dem = types.SimpleNamespace(x0=0.0, x1=1.0, y0=0.0, y1=1.0,
                                nxdem=11, nydem=11)
    return SELECTED._Box(0.4 + STEP * numpy.arange(cols),
                         0.6 - STEP * numpy.arange(rows),
                         lidar, (111120.0, 111120.0), dem)


def _cliff(shape=(200, 200), height=20.0):
    lidar = numpy.zeros(shape)
    lidar[:, shape[1] // 2:] = height
    return lidar


def _targeted(lidar, held=None, held_z=0.0):
    box = _box(lidar)
    none = numpy.zeros(lidar.shape, dtype=bool)
    held = none if held is None else held
    SELECTED._set_target(box, lidar.copy(), lidar, none, held,
                         numpy.broadcast_to(held_z, lidar.shape).astype(float))
    return box


def _fit(box):
    SELECTED._fit_boxes([(box, numpy.empty((0, 3)))],
                        SELECTED.POINTS_PER_KM2
                        * max(box.area_km2, SELECTED.MIN_BOX_KM2))


def test_the_points_gather_on_the_cliff():
    box = _targeted(_cliff())
    _fit(box)
    near = box.chosen[:, 90:110].sum() / 20
    far = box.chosen[:, 20:60].sum() / 40
    assert near > 10 * far
    assert box.tolerance == SELECTED.TOLERANCE_M


def test_a_box_never_takes_more_points_than_it_may(monkeypatch):
    rough = numpy.random.default_rng(1).normal(0.0, 3.0, (150, 150))
    monkeypatch.setattr(SELECTED, "MIN_BOX_KM2", 0.2)
    box = _targeted(rough)
    _fit(box)
    assert box.chosen.sum() <= SELECTED.POINTS_PER_KM2 * 0.21
    assert box.tolerance > SELECTED.TOLERANCE_M


def test_flat_ground_ends_at_its_start_points():
    box = _targeted(numpy.zeros((200, 200)))
    SELECTED._fit_boxes([(box, numpy.empty((0, 3)))], 5)
    starts = box.chosen.sum()
    assert starts > 5
    box.start = 100
    SELECTED._fit_boxes([(box, numpy.empty((0, 3)))], 5)
    assert box.chosen.sum() <= 5


@pytest.mark.parametrize("edge", [2.0, -3.0])
def test_open_ground_meets_an_edge_and_eases_to_the_lidar(edge):
    held = numpy.zeros((200, 200), dtype=bool)
    held[:, 90:110] = True
    box = _targeted(numpy.zeros((200, 200)), held, edge)
    line = box.target[100, 109:]
    assert line[0] == line[1] == pytest.approx(edge)
    assert abs(line[7:60]).max() == pytest.approx(0.0, abs=1e-9)
    assert abs(numpy.diff(line)).max() <= 3.0 * SELECTED.EASE_GRADE + 1e-9
    assert not box.open[:, 89:111].any()


def test_a_wall_is_left_as_it_stands():
    held = numpy.zeros((200, 200), dtype=bool)
    held[:, 90:110] = True
    box = _targeted(numpy.zeros((200, 200)), held, 9.0)
    assert box.target[100, 109] == 9.0
    assert abs(box.target[100, 110:]).max() == 0.0


def test_the_ease_never_passes_the_edge_height():
    """The lidar falls away from a road it stood above: no trench."""
    lidar = numpy.zeros((200, 200))
    lidar[:, 105:] = numpy.maximum(3.0 - numpy.arange(95), -4.0)
    held = numpy.zeros((200, 200), dtype=bool)
    held[:, 90:106] = True
    box = _targeted(lidar, held, 0.0)
    assert box.target.min() >= lidar.min() - 1e-9


def test_a_bank_between_two_edges_runs_from_one_to_the_other():
    """Halfway across, the ground does not jump from one edge's height to the
    other's (KBIL 2026-12-23: a 2 m cliff the lattice drew as teeth)."""
    (row, col) = numpy.indices((120, 120))
    across = row - col / 3.0 - 40.0           # a strip oblique to the lattice
    held = (across < 0) | (across > 4)
    lidar = numpy.full(held.shape, 101.7)
    box = _targeted(lidar, held, numpy.where(across < 0, 103.0, 100.0))
    strip = box.target[30:90, 30:60]
    assert numpy.abs(numpy.diff(strip, axis=0)).max() < 1.5
    assert strip.max() == 103.0 and strip.min() == 100.0


def test_a_vertex_of_pavement_or_water_keeps_its_height():
    box = _targeted(numpy.full((200, 200), 7.0))
    vertices = numpy.zeros((4, 6))
    vertices[:, 0] = box.x[[50, 100, 150, 100]]
    vertices[:, 1] = box.y[[100, 100, 100, 150]]
    vertices[3, :2] = 0.9                       # outside the box
    flat = vertices.ravel()
    taken = numpy.array([[0, 0, 0]])
    assert SELECTED.apply_heights([box], flat, taken) == 2
    assert flat.reshape(-1, 6)[:, 2].tolist() == pytest.approx([0, 7, 7, 0])


def test_the_shading_is_smoothed_and_the_heights_are_not():
    rough = numpy.zeros((200, 200))
    rough[::2] = 1.0                      # ridges one lattice step wide
    rough[100:] += 30.0
    box = _targeted(rough)
    table = numpy.zeros((2, 6))
    table[:, :2] = [(box.x[90], box.y[60]), (box.x[90], box.y[99])]
    vertices = table.ravel()
    SELECTED.apply_heights([box], vertices, numpy.zeros((0, 3), int))
    given = vertices.reshape(-1, 6)
    assert given[0, 2] == pytest.approx(box.target[60, 90])
    assert abs(given[0, 4]) < 0.05        # the ridges are not in the shading
    assert abs(given[1, 4]) > 0.9         # the cliff is


def test_the_drape_reads_the_triangle_over_each_point():
    box = _box(numpy.zeros((40, 40)))
    corners = numpy.array([[[0, 0, 0], [39, 0, 39], [0, 39, 0]],
                           [[39, 39, 39], [39, 0, 39], [0, 39, 0]]], float)
    (height, face) = SELECTED._drape(box, corners)
    assert numpy.allclose(height, numpy.arange(40)[None, :])
    assert face[1, 1] == 0 and face[38, 38] == 1


def test_no_fine_inset_no_box(monkeypatch):
    import O4_Airport_Elevation_Insets as INSETS

    monkeypatch.setattr(SELECTED.SHARP, "sharp_layer", lambda tile: None)
    monkeypatch.setattr(INSETS, "baked_inset_boxes",
                        lambda tile: [((0.2, 0.2, 0.8, 0.8), 30.0, "x.tif")])
    tile = types.SimpleNamespace(
        lat=0, lon=0, dem=types.SimpleNamespace(y0=0.0, y1=1.0, nydem=3601))
    weights = numpy.ones((1001, 1001), dtype=numpy.float32)
    assert SELECTED.plan(tile, weights) == []
    assert (weights == 1.0).all()


def test_the_sharp_ground_is_fitted_inside_its_area_only(monkeypatch):
    """Two boxes over one area meet without a gap or an overlap, and only
    points inside the area are open."""
    monkeypatch.setattr(
        SELECTED.ROCK_MESH, "_lidar_heights",
        lambda paths, west, north, step, shape: numpy.zeros(shape))
    tile = types.SimpleNamespace(lat=0, lon=0, dem=types.SimpleNamespace(
        x0=0.0, x1=1.0, y0=0.0, y1=1.0, nxdem=11, nydem=11))
    area = shapely.box(0.09, 0.06, 0.11, 0.07)
    boxes = SELECTED._sharp_boxes(tile, "x.tif", area)
    assert len(boxes) == 2
    cells = 0
    for box in boxes:
        none = numpy.zeros(box.shape, dtype=bool)
        SELECTED._set_target(box, numpy.ones(box.shape), numpy.ones(box.shape),
                             none, none, numpy.ones(box.shape))
        (row, col) = numpy.nonzero(box.open)
        assert shapely.contains_xy(area, box.x[col], box.y[row]).all()
        cells += len(row)
        assert box.most == pytest.approx(
            SELECTED.SHARP_POINTS_PER_KM2 * 1.236, rel=0.02)
    assert cells * (STEP * SELECTED.SHARP_LATTICE_M / SELECTED.LATTICE_M
                    ) ** 2 == pytest.approx(area.area, rel=0.01)


def test_a_long_range_takes_no_more_than_its_own(monkeypatch):
    """Boxes near each other are one range: only the one that takes more
    points than a range may is fitted again; a lone rock keeps its own."""
    def sharp(west, east, points):
        return (types.SimpleNamespace(
            area=shapely.box(west, 0, east, 1), scale=(1000.0, 1000.0),
            most=10.0, chosen=numpy.ones(points, dtype=bool)), None)
    (rock, one, two) = (sharp(0, 1, 90), sharp(5, 6, 90), sharp(6.4, 7, 90))
    fitted = []
    monkeypatch.setattr(SELECTED, "RANGE_POINTS", 100)
    monkeypatch.setattr(SELECTED, "_tolerance_for", lambda boxes, most: None)
    monkeypatch.setattr(SELECTED, "_fit_boxes", lambda boxes, most:
                        fitted.append((boxes, most)))
    SELECTED._fit_sharp([rock, one, two])
    assert [boxes for (boxes, _most) in fitted] == [
        [rock, one, two], [one, two]]
    assert [most for (_boxes, most) in fitted] == pytest.approx([33, 110])


def test_the_points_follow_the_given_vertices(tmp_path, monkeypatch):
    """``fit`` runs the mesher twice more, the given vertices first and
    unchanged, and says so when a run fails."""
    given = numpy.arange(12.0).reshape(2, 6)
    base = tmp_path / "t.b"
    TRI_BIN.write_node_binary(f"{base}.node", given)
    box = _targeted(_cliff())

    def choose(boxes, *_files):
        _fit(boxes[0])

    monkeypatch.setattr(SELECTED, "_choose", choose)
    monkeypatch.setattr(SELECTED, "_refine", lambda *_a: 0)
    asked = []
    assert SELECTED.fit([box], "", "", f"{base}.poly",
                        lambda points: asked.append(points) or True)
    table = TRI_BIN.read_node(f"{base}.node").values
    assert asked == [len(table) - 2] * 2 and asked[0] > 0
    assert numpy.array_equal(table[:2], given)
    assert not SELECTED.fit([box], "", "", f"{base}.poly", lambda points: False)


# -- the rest of the tile ---------------------------------------------------

def _tile(monkeypatch, tmp_path, airports=(), posting=30.0):
    import O4_Curv_Data_Posting as DATA_POSTING
    import O4_File_Names as FNAMES

    apt = tmp_path / "t.apt"
    apt.write_bytes(pickle.dumps(
        {n: {"boundary": area} for (n, area) in enumerate(airports)}))
    monkeypatch.setattr(FNAMES, "apt_file", lambda tile: str(apt))
    monkeypatch.setattr(DATA_POSTING, "finest_posting_m", lambda tile:
                        numpy.full((1001, 1001), posting, numpy.float32))
    return types.SimpleNamespace(
        lat=0, lon=0, curvature_tol=2.0, dem=types.SimpleNamespace(
            x0=0.0, x1=1.0, y0=0.0, y1=1.0, nxdem=3601, nydem=3601))


def test_the_tile_is_covered_once_and_the_airport_left_alone(
        monkeypatch, tmp_path):
    airport = shapely.box(0.4, 0.4, 0.43, 0.42)
    tile = _tile(monkeypatch, tmp_path, [airport])
    weights = numpy.full((1001, 1001), 3.0, dtype=numpy.float32)
    boxes = SELECTED.plan_tile(tile, weights, [])
    assert weights[590, 415] == 3.0                    # on the airport
    assert weights[100, 100] == numpy.float32(SELECTED.BOX_WEIGHT)
    x = numpy.concatenate([b.x[b.core[1]] for b in boxes[:SELECTED.TILE_BOXES]])
    assert numpy.allclose(numpy.diff(x), x[1] - x[0])
    assert x[0] < 0.001 and x[-1] > 0.999
    closed = sum(int(b.closed[b.core].sum()) for b in boxes)
    cell = (boxes[0].lattice / 111320.0) ** 2
    assert closed * cell == pytest.approx(airport.area, rel=0.03)


def test_the_ground_is_held_tighter_beside_an_airport(monkeypatch, tmp_path):
    tile = _tile(monkeypatch, tmp_path, [shapely.box(0.4, 0.4, 0.43, 0.42)])
    boxes = SELECTED.plan_tile(tile, numpy.ones((1001, 1001)), [])
    assert min(b.allow.min() for b in boxes) == numpy.float32(
        SELECTED.NEAR_MISS_M)
    assert boxes[0].allow.min() == numpy.float32(SELECTED.TILE_MISS_M)


def test_the_lattice_follows_the_data_and_has_a_limit(monkeypatch, tmp_path):
    coarse = _tile(monkeypatch, tmp_path, posting=30.0)
    ones = numpy.ones((1001, 1001))
    assert SELECTED.plan_tile(coarse, ones, [])[0].lattice == 30.0
    fine = _tile(monkeypatch, tmp_path, posting=1.0)
    monkeypatch.setattr(SELECTED, "TILE_CELLS", 2.0e6)
    boxes = SELECTED.plan_tile(fine, ones, [])
    cells = sum(b.closed[b.core].size for b in boxes)
    assert cells == pytest.approx(2.0e6, rel=0.02)


def _tile_box(raster):
    box = _box(raster)
    (box.lidar, box.lattice, box.tolerance) = (None, 6.3, 1.0)
    (rows, cols) = raster.shape
    box.core = (slice(0, rows), slice(0, cols))
    box.closed = numpy.zeros(raster.shape, dtype=bool)
    box.allow = numpy.full(raster.shape, 3.4)
    return box


def test_a_ridge_is_rounded_and_a_cliff_edge_is_not():
    across = numpy.abs(numpy.arange(200) - 100.0) * 6.3
    ridge = numpy.tile(200.0 - across, (200, 1))        # 45 degrees each side
    edge = numpy.tile(numpy.minimum(200.0, 200.0 - (
        numpy.arange(200) - 100.0) * 6.3), (200, 1))
    kept = numpy.zeros((200, 200), dtype=bool)
    rounded = SELECTED._rounded(_tile_box(ridge), ridge, kept, 6.3)
    assert 2.0 < ridge[100, 100] - rounded[100, 100] < 9.0
    assert abs(rounded - ridge)[:, :80].max() < 0.2     # the flanks stand
    assert abs(SELECTED._rounded(_tile_box(edge), edge, kept, 6.3)
               - edge).max() < 0.2


@pytest.mark.parametrize("sharp, hole", (
    (True, False), (True, True), (False, False)))
def test_only_the_holes_of_the_lidar_have_their_ridges_rounded(
        monkeypatch, sharp, hole):
    """A measured rock fin keeps its teeth; a hole's guessed one is worn."""
    ridge = numpy.tile(300.0 - 1.7 * numpy.abs(numpy.arange(200) - 100.0)
                       * SELECTED.LATTICE_M, (200, 1))
    box = _box(ridge)
    if sharp:
        (box.area, box.closed) = (shapely.box(0, 0, 1, 1),
                                  numpy.zeros(ridge.shape, dtype=bool))
    if hole:
        box.lidar = box.lidar.copy()
        box.lidar[60:140, 60:140] = numpy.nan
    node = numpy.zeros((3, 6))
    node[:, :2] = ((-2, -2), (-1, -2), (-2, -1))
    monkeypatch.setattr(SELECTED.TRI_BIN, "read_node",
                        lambda path: types.SimpleNamespace(values=node))
    monkeypatch.setattr(
        SELECTED.TRI_BIN, "read_ele", lambda path: types.SimpleNamespace(
            triangles=numpy.array([[1, 2, 3]]), attributes=numpy.zeros((1, 1))))
    monkeypatch.setattr(SELECTED.TRI_IO, "read_poly_segments",
                        lambda path: (numpy.zeros((0, 2), int), numpy.zeros(0)))
    monkeypatch.setattr(SELECTED, "_raster_window", lambda path, box: (
        ridge, ridge, numpy.zeros(ridge.shape, dtype=bool)))
    monkeypatch.setattr(SELECTED, "_drape", lambda box, corners: (
        ridge, numpy.zeros(box.shape, int)))
    monkeypatch.setattr(SELECTED, "_held_lines",
                        lambda *a: numpy.zeros((0, 3)))
    monkeypatch.setattr(SELECTED, "_fit_sharp", lambda sharp: None)
    seen = []
    monkeypatch.setattr(SELECTED, "_set_target",
                        lambda box, raster, lidar, *rest: seen.append(lidar))
    monkeypatch.setattr(SELECTED, "_fit_boxes", lambda boxes, most: None)
    monkeypatch.setattr(SELECTED, "_faces_near", lambda *a: (
        numpy.zeros((1, 3, 3)), numpy.zeros(1, int)))
    SELECTED._choose([box], "", "", "", "", 0)
    lost = ridge[100, 100] - seen[0][100, 100]
    # 60 degrees each side, worn 10 m round: 10 / cos(60) - 10
    assert lost == (pytest.approx(10.0, abs=3.0) if hole else 0.0)


def test_weather_wears_what_stands_out_and_fills_nothing():
    """A rock fin with a gully beside it: the crest is worn round, the walls
    and the gully's floor stay."""
    across = numpy.arange(200) * 3.0
    ground = numpy.interp(across, (0, 270, 290, 310, 330, 420, 450, 480, 600),
                          (0, 0, 80, 80, 0, 0, -30, 0, 0))
    z = numpy.tile(ground, (60, 1))
    worn = SELECTED._weathered(z, 3.0, 8.0, 1.0)[30]
    assert (worn <= ground + 1e-9).all()
    assert worn[150] == pytest.approx(-30.0)
    assert worn[100] == pytest.approx(80.0, abs=2.0)
    assert ground[97] - worn[97] > 1.0                      # its edge is round
    steep = [numpy.abs(numpy.diff(g))[:115].max() for g in (ground, worn)]
    assert steep[1] > 0.85 * steep[0]
    assert (SELECTED._weathered(z, 3.0, 8.0, 0.0) == z).all()


def test_a_road_on_a_ridge_keeps_its_ground():
    ridge = numpy.tile(200.0 - numpy.abs(numpy.arange(200) - 100.0) * 6.3,
                       (200, 1))
    kept = numpy.zeros((200, 200), dtype=bool)
    kept[95:105] = True
    rounded = SELECTED._rounded(_tile_box(ridge), ridge, kept, 6.3)
    assert (rounded[95:105] == ridge[95:105]).all()


def test_points_stay_off_closed_ground_and_in_the_core():
    box = _tile_box(_cliff(height=60.0))
    box.closed[:80] = True
    box.core = (slice(0, 150), slice(0, 200))
    none = numpy.zeros((200, 200), dtype=bool)
    SELECTED._set_target(box, _cliff(height=60.0), _cliff(height=60.0), none,
                         none, numpy.zeros((200, 200)))
    _fit(box)
    assert box.chosen[80:150].any()
    assert not box.chosen[:80].any() and not box.chosen[150:].any()
    table = numpy.zeros((2, 6))
    table[:, :2] = [(box.x[150], box.y[40]), (box.x[150], box.y[120])]
    table[:, 2] = -1.0
    flat = table.ravel()
    SELECTED.apply_heights([box], flat, numpy.zeros((0, 3), int))
    assert flat.reshape(-1, 6)[:, 2].tolist() == [-1.0, 60.0]

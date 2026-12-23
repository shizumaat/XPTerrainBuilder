"""``O4_Selected_Ground``: where an airport's lidar points go, and what they
never touch.  Synthetic lattices; no network, no X-Plane, no mesher."""

import types

import numpy
import O4_Selected_Ground as SELECTED
import O4_Triangle_Binary as TRI_BIN
import pytest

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


def test_the_points_gather_on_the_cliff():
    box = _targeted(_cliff())
    SELECTED._fit_box(box, numpy.empty((0, 3)))
    near = box.chosen[:, 90:110].sum() / 20
    far = box.chosen[:, 20:60].sum() / 40
    assert near > 10 * far
    assert box.tolerance == SELECTED.TOLERANCE_M


def test_a_box_never_takes_more_points_than_it_may(monkeypatch):
    rough = numpy.random.default_rng(1).normal(0.0, 3.0, (150, 150))
    monkeypatch.setattr(SELECTED, "MIN_BOX_KM2", 0.2)
    box = _targeted(rough)
    SELECTED._fit_box(box, numpy.empty((0, 3)))
    assert box.chosen.sum() <= SELECTED.POINTS_PER_KM2 * 0.21
    assert box.tolerance > SELECTED.TOLERANCE_M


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

    monkeypatch.setattr(INSETS, "baked_inset_boxes",
                        lambda tile: [((0.2, 0.2, 0.8, 0.8), 30.0, "x.tif")])
    tile = types.SimpleNamespace(
        lat=0, lon=0, dem=types.SimpleNamespace(y0=0.0, y1=1.0, nydem=3601))
    weights = numpy.ones((1001, 1001), dtype=numpy.float32)
    assert SELECTED.plan(tile, weights) == []
    assert (weights == 1.0).all()


def test_the_points_follow_the_given_vertices(tmp_path, monkeypatch):
    """``fit`` runs the mesher twice more, the given vertices first and
    unchanged, and says so when a run fails."""
    given = numpy.arange(12.0).reshape(2, 6)
    base = tmp_path / "t.b"
    TRI_BIN.write_node_binary(f"{base}.node", given)
    box = _targeted(_cliff())

    def choose(boxes, *_files):
        SELECTED._fit_box(boxes[0], numpy.empty((0, 3)))

    monkeypatch.setattr(SELECTED, "_choose", choose)
    monkeypatch.setattr(SELECTED, "_refine", lambda *_a: 0)
    asked = []
    assert SELECTED.fit([box], "", "", f"{base}.poly",
                        lambda points: asked.append(points) or True)
    table = TRI_BIN.read_node(f"{base}.node").values
    assert asked == [len(table) - 2] * 2 and asked[0] > 0
    assert numpy.array_equal(table[:2], given)
    assert not SELECTED.fit([box], "", "", f"{base}.poly", lambda points: False)

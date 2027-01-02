import ctypes
import os
from math import ceil, sqrt, atan2
import numpy
from shapely import geometry, affinity
from shapely import ops
from shapely.prepared import prep
from rtree import core as rtree_core
from rtree import index
import O4_UI_Utils as UI
import O4_Geo_Utils as GEO
import O4_Road_Grade as ROADGRADE
import O4_ZProv as ZPROV

_RTREE_DOUBLE2 = ctypes.c_double * 2


class Edge_Index(index.Index):
    """``rtree.index.Index`` plus an id-only query with the wrapper's
    per-call Python taken out.

    THE SAME C QUERY WITH THE SAME VALUES, hence the same ids IN THE SAME
    ORDER — and the order is the whole reason this class is careful: it
    decides which encroachment :meth:`Vector_Map.insert_edge` resolves
    first, hence which node ids get minted, hence the bytes of
    ``Data+XX+YYY.node``.

    ``insert_edge`` used to ask for ``objects=True`` and read only
    ``hit.id`` off each :class:`rtree.index.Item`.  Building those Items
    — one Python object per hit, each carrying the stored bounds — is
    most of the query's cost, and the bounds it carried are
    ``bbox_from_node_ids(id2, id3)`` recomputed exactly, since a node's
    coordinates never change once minted.  Measured here (interleaved
    arms, 60 k boxes / 20 k queries, five rounds, medians): **17.93 us
    per query with ``objects=True``, 7.14 us through this method.**

    ``insert`` and ``delete`` are deliberately NOT specialised.  The same
    measurement priced stock ``insert`` at 16.42 us against 16.48 us for
    a direct ``Index_InsertData`` call: libspatialindex's own tree work
    is the cost there, the Python wrapper is noise, and an override would
    have been risk for nothing.

    Only the 2-D interleaved non-TPR case is specialised; anything else
    falls through to the stock method.  Twin:
    ``tests/test_vector_edge_index.py`` holds the ids AND THEIR ORDER
    equal to both stock spellings, including after a delete/re-insert
    history.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Asked ONCE, here: ``properties.dimension`` and
        # ``properties.type`` are ctypes round-trips into the library,
        # which stock re-pays on every call.
        self.fast_path = bool(
            self.properties.dimension == 2
            and self.properties.type != index.RT_TPRTree
            and self.interleaved
        )

    def intersection_ids(self, coordinates):
        """The ids meeting ``coordinates`` — the same ids, in the same
        order, as ``self.intersection(coordinates)``.

        A separate name rather than an ``intersection`` override: the
        stock signature also serves ``objects=True``/``"raw"`` callers,
        and a method that quietly ignored that argument would be the
        silently-different-copy defect.
        """
        if not self.fast_path:
            return self.intersection(coordinates)
        n_results = ctypes.c_uint64(0)
        it = ctypes.pointer(ctypes.c_int64())
        rtree_core.rt.Index_Intersects_id(
            self.handle,
            _RTREE_DOUBLE2(coordinates[0], coordinates[1]),
            _RTREE_DOUBLE2(coordinates[2], coordinates[3]),
            2, ctypes.byref(it), ctypes.byref(n_results))
        return self._get_ids(it, n_results.value)


# Some functions further down rely not only on a vector structure but also on a
# metric (distances of course but more importantly angles and normals).
# Since our base coordinates x,y will eventually be lon/lat (shifted into
# the interval [0,1] for maximal floating point precision), we need to introduce
# a metric for that purpose. We assume the base coordinates are orthogonal and
# simple potentially have different scales.
scalx = 1
scaly = 1
# These parameters are meant to be updated at runtime by the program, typically
# with scaly=1 and scalx=cos(lat*pi/180).


# The first class we introduce is a vector map: this is simply a set of nodes
# and edges with an insert_edge function that will compute and resolve all edge
# intersections in order to maintain the property that any two edges of the
# vector map either don't intersect or have exactly one point of intersection
# being a common end-point of both.
# Edges in a vector map have attributes, the goal of which being to determine
# bounding regions with these attributes. Indeed the topology problem we will
# eventually have to face is to pass a vector based geographical information
# (mostly OSM way tags) into a region based information (mesh triangles).
# This is achieved by droping seeds with given attributes on appropriate
# locations and letting them plague the mesh triangles untill they are blocked
# by edges of that same attribute (side note :attributes are actally powers of
# two and the blocking uses bitwise arthmetic, this allows to have regions with
# multiple attributes with no risk of leaking during the plague algorithm in
# Triangle4XP).

# Large collections of edges for insertion can be sent in the form of
# MultiLineStrings or MultiPolygons as defined in the SHAPELY Python module by
# Sean Gillies.

################################################################################
class Vector_Map:

    dico_attributes = {
        "DUMMY": 0,
        "WATER": 1,
        "SEA": 2,
        "SEA_EQUIV": 4,
        "INTERP_ALT": 8,
        "RUNWAY": 16,
        "TAXIWAY": 32,
        "APRON": 64,
        "HANGAR": 128,
    }

    def __init__(self):
        self.dico_nodes = {}
        # keys are tuples of 2 floats (in our case (lon-base_lon), lat-base_lat)
        # and values are ints (ids)
        #: §39 (iv): a coarse spatial hash of the node coordinates, so the
        #: CROSSING mint can ask "is there already a node here" in O(1).
        #: ``insert_node``'s own dedupe stays exact — this is consulted
        #: only where ``insert_edge`` would MINT a node.
        self._node_cells: dict = {}
        #: §39 (iv) / owner RULINGS 2026-09-13cp: how many times a crossing
        #: resolved to an EXISTING node and that node took the crossed
        #: chain's interpolated altitude.  Reported by the tile build so
        #: the branch's reach is a number, not an assumption.
        self.split_z_carried = 0
        self.dico_edges = {}
        # keys are tuples of 2 ints (end-points ids) and values are ints (ids).
        # An egde id is needed for the index (bbox)
        self.nodes_dico = {}
        # inverse of dico_nodes : ids to 2-uples (coordinates)
        self.edges_dico = {}
        # inverse of dico_edges : ids to 2-uples (end-points ids)
        self.ebbox = Edge_Index()
        self.data_nodes = {}
        # keys are ints (ids) and values are floats (vector altitude)
        # could easily be upgraded to arrays if necessary
        self.data_edges = {}
        # keys are ints (ids) and values are ints (attribute)
        self.next_node_id = 1
        self.next_edge_id = 1
        self.holes = []
        self.seeds = {}
        #: THE BANK ANNULUS IS A TRIANGLE REGION (owner RULINGS
        #: 2026-09-09x).  ``{(key, index into self.seeds[key]): max
        #: triangle area}`` in ``.poly`` units for the seeds that carry a
        #: REGIONAL AREA CONSTRAINT.  A seed absent from here is written
        #: exactly as before — four fields, no area — and Triangle4XP
        #: then copies the region's ATTRIBUTE into its area slot
        #: (Triangle4XP.c:15035), a number of order 1..128 in square
        #: degrees, i.e. unconstrained beside a 1 deg tile.  Sized by
        #: ``O4_Bank_Annulus.bank_annulus_region_areas``.
        self.seed_areas = {}
        #: #1323: the log of every z write a patch ``alt_abs`` reaches
        #: (``O4_ZProv``), written beside the ``.node`` — what lets a
        #: height-only patch edit skip the vector step.
        self.zprov = ZPROV.ZProvLog()

    def insert_node(self, x, y, z, src=None):
        """The node at ``(x, y)``: an existing one keeps its z (the first
        producer wins); a new one takes ``z``.  ``src``: the patch node
        ``z`` is the ``alt_abs`` of (``O4_ZProv``), else ``None``."""
        # One tuple and one hash lookup instead of two of each: node ids
        # start at 1, so ``None`` cannot be a stored id.
        key = (x, y)
        node_id = self.dico_nodes.get(key)
        if node_id is None:
            node_id = self.next_node_id
            self.dico_nodes[key] = node_id
            self.nodes_dico[node_id] = key
            self.data_nodes[node_id] = z
            self.next_node_id += 1
            cells = self._node_cells
            if cells is not None:
                cells.setdefault(self._node_cell(x, y), []).append(node_id)
            if src is not None:
                self.zprov.base(node_id, src, z)
        return node_id

    #: §39 (iv) (owner RULINGS 2026-09-13cg/13cj): the cell size of the
    #: node hash the CROSSING mint consults, in tile-relative degrees.
    #: One cell per weld radius, so a query reads nine cells.
    _NODE_CELL_DEG = 1.0e-5                       # ~1.1 m

    def _node_cell(self, x, y):
        c = self._NODE_CELL_DEG
        return (int(x // c), int(y // c))

    def _node_near(self, x, y, radius_m, m_lat, m_lon):
        """THE MINT'S OWN IDENTITY JOIN (§39 (iv)).  ``insert_node`` dedupes
        on EXACT float equality (owner RULINGS 2026-09-13bu named it), so
        two crossings of the SAME line by two different edges mint two
        nodes however close they fall — and the segment between them is a
        constrained sliver nobody authored.  MEASURED at LEMD: the
        orthogrid line at lon −3.581542969 was crossed by two patch ring
        edges 0.8 MILLIMETRES apart, and the 0.0008 m grid segment that
        left is the tile's worst remaining ``short_segments`` /
        ``bent_chords`` pair (40.497989, −3.581543, slenderness 79 —
        13cj).  So before a crossing node is minted, an existing node
        within ``radius_m`` of it IS that node.

        Nothing is ever MOVED: the authored vertex keeps its coordinate and
        the crossing simply resolves to it.  Returns the id or ``None``.
        """
        best = None
        cx, cy = self._node_cell(x, y)
        for ax in (cx - 1, cx, cx + 1):
            for ay in (cy - 1, cy, cy + 1):
                for nid in self._node_cells.get((ax, ay), ()):
                    p = self.nodes_dico.get(nid)
                    if p is None:
                        continue
                    d = sqrt(((p[0] - x) * m_lon) ** 2
                             + ((p[1] - y) * m_lat) ** 2)
                    if d <= radius_m and (best is None or d < best[0]):
                        best = (d, nid)
        return None if best is None else best[1]

    def update_edge(self, nodeid0, nodeid1, marker):
        if nodeid0 == nodeid1:
            return 1
        # Same two orientations, same order, one lookup each (edge ids
        # start at 1, so ``None`` cannot be a stored id).
        dico_edges = self.dico_edges
        edge_id = dico_edges.get((nodeid0, nodeid1))
        if edge_id is None:
            edge_id = dico_edges.get((nodeid1, nodeid0))
            if edge_id is None:
                return 0
        self.data_edges[edge_id] = (
            self.data_edges[edge_id] | marker
        )  # bitwise add new marker if necessary
        return 1

    def create_edge(self, nodeid0, nodeid1, marker):
        if self.update_edge(nodeid0, nodeid1, marker):
            return
        edge_id = self.next_edge_id
        self.next_edge_id += 1
        self.dico_edges[(nodeid0, nodeid1)] = edge_id
        self.edges_dico[edge_id] = (nodeid0, nodeid1)
        self.data_edges[edge_id] = marker
        self.ebbox.insert(edge_id, self.bbox_from_node_ids(nodeid0, nodeid1))
        return

    #: §39 (i) (owner RULINGS 2026-09-13bu): the metric radius the edge
    #: split test and the post-snap weld both run at.  Defaults to the
    #: DEGENERATE floor, not to ``emit.identity.min_distinct_spacing_m``
    #: (0.5 m): welding every constrained node pair half a metre apart
    #: would fuse ordinary OSM geometry (KCLT carries 2,245 constrained
    #: segments under 0.5 m and only 28 under 10 mm).  An assumption, and
    #: a DEVIATION from the ruling's letter, recorded as one.
    split_spacing_m = float(os.environ.get("O4_VECTOR_SPLIT_M", "0.010"))
    #: THE POST-SNAP WELD's radius — 0.0 = OFF.  Round 1 shipped it OFF:
    #: welding one node onto its senior at 10 mm produced a ``.poly``
    #: Triangle4XP refused outright ("Internal error in
    #: segmentintersection(): Topological inconsistency after splitting a
    #: segment ... at (0.715087891, 0.111688666)" — a subsegment split AT
    #: its own endpoint), because MOVING a node re-nodes nothing: an edge
    #: that passed BESIDE the junior now passes THROUGH the senior and the
    #: arrangement is no longer noded.  RE-ARMED under owner RULINGS
    #: 2026-09-13cg (ii) as weld + RE-NODE (:meth:`_renode_at`) — and
    #: WITHDRAWN AGAIN, second attempt, on the measurement.  With the
    #: re-noding pass in place (which provably restores the invariant on
    #: the twin's fixture, in BOTH directions) the LEMD tile STILL refuses
    #: with the IDENTICAL message and coordinates, and ``_renode_at``
    #: reports 0 splits — so whatever the one welded node does to
    #: Triangle4XP is not the un-noded arrangement this pass repairs.  The
    #: matched control settles it: the same tree with ``O4_VECTOR_WELD_M=0``
    #: builds (rc 0, 2,745,898 triangles, 1,636 sub-0.1 m^2 in the LEMD
    #: box), and with it armed refuses at "Splitting subsegment
    #: (0.715087891, 0.111688666) (0.715087891, 0.103639220544) at
    #: (0.715087891, 0.111688666)".  Ships OFF; the code and its twins stay
    #: for the lane that attributes the refusal itself.  ``O4_VECTOR_WELD_M``
    #: arms it.
    weld_spacing_m = float(os.environ.get("O4_VECTOR_WELD_M", "0.0"))

    def _near_endpoint(self, c_x, c_y, ids):
        """The nearest of ``ids`` to ``(c_x, c_y)`` within
        :attr:`weld_spacing_m`, or ``None``.  Metres, at the tile's own
        latitude scale — the whole point of §39 (i) is that the old test
        was dimensionless."""
        m_lat = GEO.lat_to_m
        m_lon = GEO.lon_to_m(self.nodes_dico[ids[0]][1] + 0.5)
        best = None
        for nid in ids:
            x, y = self.nodes_dico[nid]
            d = sqrt(((x - c_x) * m_lon) ** 2 + ((y - c_y) * m_lat) ** 2)
            if d <= self.split_spacing_m and (best is None or d < best[0]):
                best = (d, nid)
        return None if best is None else best[1]

    def insert_edge(self, id0, id1, marker, check=True):
        if not check:
            self.create_edge(id0, id1, marker)
        if self.update_edge(id0, id1, marker):
            return
        weight_list = []

        # affine coordinates of points in between pts id0 and id1 that belong
        # to existing edges
        id_list = []  # ids of these points
        nodes_dico = self.nodes_dico
        edges_dico = self.edges_dico
        data_edges = self.data_edges
        # a, b and everything derived from them are INVARIANT across the
        # hits — they used to be rebuilt, and their norm recomputed, once
        # per candidate edge.  Built lazily so an edge with no hit at all
        # (the common case) pays for none of it.
        a = b = ab = norm_ab = None
        # ``intersection_ids`` over ``intersection(..., objects=True)``:
        # the loop needs only the id, and the bbox it used to read off the
        # Item is ``bbox_from_node_ids(id2, id3)`` recomputed exactly —
        # node coordinates never change once minted — which is wanted only
        # on the rare branches that actually split an edge.
        for edge_id in self.ebbox.intersection_ids(
            self.bbox_from_node_ids(id0, id1)
        ):  # which other edges to search for instersection
            (id2, id3) = edges_dico[edge_id]
            c_marker = data_edges[edge_id]
            if a is None:
                a = numpy.array(nodes_dico[id0], dtype=float)
                b = numpy.array(nodes_dico[id1], dtype=float)
                ab = b - a
                norm_ab = numpy.linalg.norm(ab)
            # check for encroachment, slightly different than intersection, see
            # the details below in the function definition
            coeffs = self.are_encroached(
                a,
                b,
                numpy.array(nodes_dico[id2], dtype=float),
                numpy.array(nodes_dico[id3], dtype=float),
                ab=ab,
                norm_ab=norm_ab,
            )
            # coeffs=[]
            if not coeffs:
                continue
            if len(coeffs) == 2:  # transverse encroachment
                (alpha, beta) = coeffs
                c_x = (1 - alpha) * self.nodes_dico[id0][0] \
                    + alpha * self.nodes_dico[id1][0]
                c_y = (1 - alpha) * self.nodes_dico[id0][1] \
                    + alpha * self.nodes_dico[id1][1]
                # §39 (i) THE SPLIT TEST IS METRIC (owner RULINGS
                # 2026-09-13bu).  ``are_encroached``'s ``eps`` is
                # DIMENSIONLESS (1e-8), so a crossing 1 micrometre from a
                # 20 m edge's endpoint reads as "interior" and this minted a
                # node there — KCLT: the tile's water edge crossed patch node
                # n11592 2.7913 mm away, was split, and the 2.7913 mm
                # constrained WATER segment that left carried 481,602
                # triangles under 0.1 m^2.  A crossing within
                # ``weld_spacing_m`` of ANY of the four endpoints IS that
                # endpoint: no node is minted and no sub-spacing segment can
                # be born.
                near = self._near_endpoint(c_x, c_y, (id0, id1, id2, id3))
                if near in (id2, id3):
                    # the crossing IS one of the old edge's own endpoints:
                    # nothing to split, nothing to mint
                    c_id = near
                elif near is not None:
                    # the crossing is at one of the NEW edge's endpoints —
                    # split the old edge THERE and share that node, so the
                    # arrangement stays planar and no sub-spacing segment is
                    # born (this is KCLT's cure).
                    #
                    # AND THE SHARED NODE CARRIES THE OLD CHAIN'S ALTITUDE
                    # (owner RULINGS 2026-09-13cp).  The rule is the one
                    # stated three lines below and as old as this function
                    # — "important to rely on the old id2 id3 for the z
                    # value" — and shipping the branch without it put the
                    # NEW way's z into the OLD chain: measured at LEMD on
                    # app 1.0.329, 10,438 of 56,830 WATER input nodes
                    # emitted more than 2 m off their own ``.node`` z, the
                    # worst -25.1 m at 40.9122564, -3.4733278.  A node is
                    # ONE altitude; where a crossing makes two ways share
                    # one, the crossed chain's interpolated value is it.
                    c_id = near
                    (z2, z3) = (self.data_nodes[id2], self.data_nodes[id3])
                    self.data_nodes[c_id] = (1 - beta) * z2 + beta * z3
                    self.zprov.lin(c_id, beta, id2, z2, id3, z3)
                    self.split_z_carried += 1
                    del self.dico_edges[(id2, id3)]
                    del self.edges_dico[edge_id]
                    del self.data_edges[edge_id]
                    self.ebbox.delete(edge_id,
                                      self.bbox_from_node_ids(id2, id3))
                    self.create_edge(id2, c_id, c_marker)
                    self.create_edge(c_id, id3, c_marker)
                elif beta not in (0, 1):
                    # ! important to rely on the old id2 id3 for the z value !
                    (z2, z3) = (self.data_nodes[id2], self.data_nodes[id3])
                    c_z = (1 - beta) * z2 + beta * z3
                    # §39 (iv): an existing node within the radius of the
                    # crossing IS the crossing — never a second node 0.8 mm
                    # from the first (:meth:`_node_near`).
                    c_id = self._node_near(
                        c_x, c_y, self.split_spacing_m, GEO.lat_to_m,
                        GEO.lon_to_m(self.nodes_dico[id0][1] + 0.5))
                    if c_id is None:
                        minted = self.next_node_id
                        c_id = self.insert_node(c_x, c_y, c_z)
                        if c_id == minted:      # a new node took c_z
                            self.zprov.lin(c_id, beta, id2, z2, id3, z3)
                    else:
                        # 13cp again: the reused node now belongs to the
                        # OLD chain too, so it carries the old chain's z.
                        self.data_nodes[c_id] = c_z
                        self.zprov.lin(c_id, beta, id2, z2, id3, z3)
                        self.split_z_carried += 1
                    # destroy old edge
                    del self.dico_edges[(id2, id3)]
                    del self.edges_dico[edge_id]
                    del self.data_edges[edge_id]
                    self.ebbox.delete(
                        edge_id, self.bbox_from_node_ids(id2, id3))
                    # and create two new ones
                    self.create_edge(id2, c_id, c_marker)
                    self.create_edge(c_id, id3, c_marker)
                elif beta == 0:  # the intersection is an existing node (id2)
                    c_id = id2
                else:  # the intersection is an existing node (id3)
                    c_id = id3
                weight_list.append(alpha)
                id_list.append(c_id)
            else:  # parallel encroachment
                (alpha0, alpha1, beta0, beta1) = coeffs
                ordered_data = sorted(
                    zip((beta0, beta1, 0, 1), (id0, id1, id2, id3))
                )
                for i in range(1, 3):
                    if ordered_data[i][0] > 0 and ordered_data[i][0] < 1:
                        # destroy old edge
                        del self.dico_edges[(id2, id3)]
                        del self.edges_dico[edge_id]
                        del self.data_edges[edge_id]
                        self.ebbox.delete(
                        edge_id, self.bbox_from_node_ids(id2, id3))
                        # create new ones as needed
                        self.create_edge(
                            ordered_data[i - 1][1], ordered_data[i][1], c_marker
                        )
                        self.create_edge(
                            ordered_data[i][1], ordered_data[i + 1][1], c_marker
                        )
                        if ordered_data[i + 1][0] < 1:
                            self.create_edge(
                                ordered_data[i + 1][1],
                                ordered_data[i + 2][1],
                                c_marker,
                            )
                        break
                if alpha0 > 0 and alpha0 < 1:
                    weight_list.append(alpha0)
                    id_list.append(id2)
                if alpha1 > 0 and alpha1 < 1:
                    weight_list.append(alpha1)
                    id_list.append(id3)
        if (
            not weight_list
        ):  # nothing inside and we have already checked for update -> create
            self.create_edge(id0, id1, marker)
            return
        if 0 not in weight_list:
            weight_list.append(0)
            id_list.append(id0)
        if 1 not in weight_list:
            weight_list.append(1)
            id_list.append(id1)
        id_list = list(zip(*(sorted(zip(weight_list, id_list)))))[1]
        for i in range(0, len(id_list) - 1):
            if (id_list[i], id_list[i + 1]) in self.dico_edges:
                edge_id = self.dico_edges[(id_list[i], id_list[i + 1])]
                self.data_edges[edge_id] = self.data_edges[edge_id] | marker
            elif (id_list[i + 1], id_list[i]) in self.dico_edges:
                edge_id = self.dico_edges[(id_list[i + 1], id_list[i])]
                self.data_edges[edge_id] = self.data_edges[edge_id] | marker
            else:
                self.create_edge(id_list[i], id_list[i + 1], marker)

    def insert_way(self, way, marker, check=True, zsrc=None):
        """Insert ``way`` (rows x, y, z) as a chain of ``marker`` edges.
        ``zsrc``: per row, the patch node whose ``alt_abs`` is its z, or
        ``None`` (``O4_ZProv``)."""
        if isinstance(marker, str):
            marker = self.dico_attributes[marker]
        if zsrc is None:
            node0_id = self.insert_node(*way[0])
            for node_array in way[1:]:
                node1_id = self.insert_node(*node_array)
                self.insert_edge(node0_id, node1_id, marker, check)
                node0_id = node1_id
            return
        node0_id = self.insert_node(*way[0], src=zsrc[0])
        for node_array, src in zip(way[1:], zsrc[1:], strict=True):
            node1_id = self.insert_node(*node_array, src=src)
            self.insert_edge(node0_id, node1_id, marker, check)
            node0_id = node1_id

    def bbox_from_node_ids(self, id0, id1):
        # takes the ids of two nodes
        # returns a 4-uple of the form (xmin,ymin,xmax,ymax) taken from the
        # nodes coords
        # Two dict lookups, not eight, and no tuple built to be thrown
        # away: the same values, ordered by the same comparisons (a tuple
        # is always truthy, so the old ``and``/``or`` chain WAS an
        # if/else).  Called two to three times per constrained edge.
        (x0, y0) = self.nodes_dico[id0]
        (x1, y1) = self.nodes_dico[id1]
        if x0 <= x1:
            (xmin, xmax) = (x0, x1)
        else:
            (xmin, xmax) = (x1, x0)
        if y0 <= y1:
            (ymin, ymax) = (y0, y1)
        else:
            (ymin, ymax) = (y1, y0)
        return (xmin, ymin, xmax, ymax)

    def are_encroached(self, a, b, c, d, ab=None, norm_ab=None):
        # A crucial one !
        # returns False if the only mutual points of the closed segments a->b
        #    and c->d are in {a,b,c,d}
        # returns [alpha,beta] where (1-alpha)*a * alpha*b =
        #    (1-beta)*c+beta*d otherwise and if the segments otherwise cut each
        #    other transversally (possibly only in one point)
        # returns [alpha0,alpha1,beta0,beta1] where
        #    alpha0*(a-b)=(a-c), alpha1*(a-b)=(a-d),
        #    beta0*(c-d)=(c-a), beta1*(c-d)=(c-b)
        #    otherwise and if the segments are colinear.
        # In the last case we hence have :
        #    c=(1-alpha0)*a+alpha0*b, d=(1-alpha1)*a+alpha1*b,
        #    a=(1-beta0)*c+beta0*d, b=(1-beta1)*c+beta1*d
        # First a speed check when a==d (should happen for any new edge within
        # insert_way) or when (b==c) (should happen once at closing within
        # insert_way)
        #
        # ``ab`` / ``norm_ab`` may be supplied by the caller: within one
        # ``insert_edge`` they are the SAME two values for every candidate
        # edge, and recomputing them per candidate is the whole of their
        # cost.  Bit-for-bit the same values either way (``b - a``,
        # ``numpy.linalg.norm(ab)``) — nothing here is re-associated.
        if ab is None:
            ab = b - a
        dc = c - d
        if norm_ab is None:
            norm_ab = numpy.linalg.norm(ab)
        pnorm = norm_ab * numpy.linalg.norm(dc)
        ac = c - a
        ab_dot_dc = numpy.dot(ab, dc)
        # ``(a == d).all()`` builds a bool array and reduces it; the
        # component spelling is the same predicate on the same floats
        # (including under NaN, where both are False) without the two
        # temporaries — and these four tests run on every candidate edge.
        if ((a[0] == d[0] and a[1] == d[1])
                or (b[0] == c[0] and b[1] == c[1])) \
                and ab_dot_dc < 0.9999 * pnorm:
            return False
        if ((a[0] == c[0] and a[1] == c[1])
                or (b[0] == d[0] and b[1] == d[1])) \
                and ab_dot_dc > -0.9999 * pnorm:
            return False
        eps = 1e-8
        oneminuseps = 1.0 - eps
        # ``numpy.column_stack`` for a 2x2 is several microseconds of pure
        # Python (atleast_2d + concatenate).  A C-contiguous (2, 2) filled
        # column-wise holds the identical bytes, so LAPACK below sees the
        # identical matrix.
        A = numpy.empty((2, 2))
        A[:, 0] = ab
        A[:, 1] = dc
        if abs(numpy.linalg.det(A)) > eps * pnorm:
            # ad and bc are not considered parallel
            [alpha, beta] = numpy.linalg.solve(A, ac)
            return (
                (alpha >= 0 and alpha <= 1)
                and (beta >= 0 and beta <= 1)
                and (
                    (alpha > eps and alpha < oneminuseps)
                    or (beta > eps and beta < oneminuseps)
                )
                and (alpha, beta)
            )
        elif abs(ab[0] * ac[1] - ab[1] * ac[0]) > eps * numpy.linalg.norm(ab) * numpy.linalg.norm(ac):
            # ad and bc are parallel but not colinear
            return False
        else:
            # ad and bc are parallel and colinear
            g_idx = numpy.argmax(abs(ab))
            d_idx = numpy.argmax(abs(dc))
            alpha0, alpha1 = ac[g_idx] / ab[g_idx], (d - a)[g_idx] / ab[g_idx]
            beta0, beta1 = ac[d_idx] / dc[d_idx], (c - b)[d_idx] / dc[d_idx]
            return (
                (alpha0 > eps or alpha1 > eps)
                and (alpha0 < oneminuseps or alpha1 < oneminuseps)
                and (alpha0, alpha1, beta0, beta1)
            )
    
    def are_encroached_old(self, a, b, c, d):
        # A crucial one !
        # returns False if the only mutual points of the closed segments a->b
        #    and c->d are in {a,b,c,d}
        # returns [alpha,beta] where (1-alpha)*a * alpha*b =
        #    (1-beta)*c+beta*d otherwise and if the segments otherwise cut each
        #    other transversally (possibly only in one point)
        # returns [alpha0,alpha1,beta0,beta1] where
        #    alpha0*(a-b)=(a-c), alpha1*(a-b)=(a-d),
        #    beta0*(c-d)=(c-a), beta1*(c-d)=(c-b)
        #    otherwise and if the segments are colinear.
        # In the last case we hence have :
        #    c=(1-alpha0)*a+alpha0*b, d=(1-alpha1)*a+alpha1*b,
        #    a=(1-beta0)*c+beta0*d, b=(1-beta1)*c+beta1*d
        # First a speed check when a==d (should happen for any new edge within
        # insert_way) or when (b==c) (should happen once at closing within
        # insert_way)
        if ((a == d).all() or (b == c).all()) and numpy.dot(b - a, c - d) / (
            numpy.linalg.norm(b - a) * numpy.linalg.norm(c - d)
        ) < 0.999:
            return False
        if ((a == c).all() or (b == d).all()) and numpy.dot(b - a, d - c) / (
            numpy.linalg.norm(b - a) * numpy.linalg.norm(c - d)
        ) < 0.999:
            return False
        eps = 1e-14
        A = numpy.column_stack((b - a, c - d))
        F = c - a
        if abs(numpy.linalg.det(A)) > eps:
            [alpha, beta] = numpy.linalg.solve(A, F)
            enc_lim = 1e-7
            return (
                (alpha >= 0 and alpha <= 1)
                and (beta >= 0 and beta <= 1)
                and (
                    (alpha > enc_lim and alpha < 1 - enc_lim)
                    or (beta > enc_lim and beta < 1 - enc_lim)
                )
                and [alpha, beta]
            )
        elif abs(numpy.linalg.det(numpy.column_stack((b - a, c - a)))) > eps:
            return False
        else:
            g_idx = numpy.argmax(abs(a - b))
            d_idx = numpy.argmax(abs(c - d))
            alpha0, alpha1 = (a - c)[g_idx] / (a - b)[g_idx], (a - d)[g_idx] / (
                a - b
            )[g_idx]
            beta0, beta1 = (c - a)[d_idx] / (c - d)[d_idx], (c - b)[d_idx] / (
                c - d
            )[d_idx]
            return (
                (alpha0 > 0 or alpha1 > 0)
                and (alpha0 < 1 or alpha1 < 1)
                and [alpha0, alpha1, beta0, beta1]
            )

    def encode_MultiPolygon(
        self,
        multipol,
        pol_to_alt,
        marker,
        area_limit=1e-10,
        check=True,
        simplify=False,
        refine=False,
        cut=True,
    ):
        UI.progress_bar(1, 0)
        if isinstance(multipol, dict):
            iterloop = multipol.values()
            todo = len(multipol)
        else:
            iterloop = list(ensure_MultiPolygon(multipol).geoms)
            todo = len(iterloop)
        step = int(todo / 100) + 1
        done = 0
        for pol in iterloop:
            if cut:
                pol = cut_to_tile(pol)
            if simplify:
                pol = pol.simplify(simplify)
            for polygon in ensure_MultiPolygon(pol).geoms:
                if polygon.area <= area_limit:
                    continue
                try:
                    polygon = geometry.polygon.orient(
                        polygon
                    )  # important for certain pol_to_alt instances
                except:
                    continue
                way = numpy.array(polygon.exterior.coords)
                if refine:
                    way = refine_way(way, refine)
                alti_way = pol_to_alt(way).reshape((len(way), 1))
                self.insert_way(numpy.hstack([way, alti_way]), marker, check)
                for linestring in polygon.interiors:
                    if linestring.is_empty:
                        continue
                    way = numpy.array(linestring.coords)
                    if refine:
                        way = refine_way(way, refine)
                    alti_way = pol_to_alt(way).reshape((len(way), 1))
                    self.insert_way(
                        numpy.hstack([way, alti_way]), marker, check
                    )
                try:
                    if marker in self.seeds:
                        self.seeds[marker].append(
                            numpy.array(polygon.representative_point().coords[0])
                        )
                    else:
                        self.seeds[marker] = [
                            numpy.array(polygon.representative_point().coords[0])
                        ]
                except Exception as e:
                    UI.lvprint(
                        2,
                        "Topologal inconsistency trying to tag a polygon ",
                        "with node ",
                        list(polygon.exterior.coords)[0],
                    )
            done += 1
            if done % step == 0:
                UI.progress_bar(1, int(100 * done / todo))
                if UI.red_flag:
                    return 0
        return 1

    def encode_MultiLineString(
        self,
        multilinestring,
        line_to_alt,
        marker,
        check=True,
        refine=False,
        skip_cut=False,
    ):
        UI.progress_bar(1, 0)
        multilinestring = ensure_MultiLineString(multilinestring)
        todo = len(multilinestring.geoms)
        step = int(todo / 100) + 1
        done = 0
        for line in multilinestring.geoms:
            if not skip_cut:
                line = cut_to_tile(line)
            for linestring in ensure_MultiLineString(line).geoms:
                if linestring.is_empty:
                    continue
                way = numpy.array(linestring.coords)
                if refine:
                    way = refine_way(way, refine)
                alti_way = line_to_alt(way).reshape((len(way), 1))
                self.insert_way(numpy.hstack([way, alti_way]), marker, check)
            done += 1
            if done % step == 0:
                UI.progress_bar(1, int(100 * done / todo))
                if UI.red_flag:
                    return 0
        return 1

    #: §39 (i) THE VECTOR MAP IS THE LAST SITE (owner RULINGS 2026-09-13bu).
    #: Marker bits that make a node SENIOR: it is a datum other geometry
    #: welds ONTO, never away from ("water is a datum", 09m).
    _WELD_SENIOR_BITS = (2 | 4 | 1)          # SEA | SEA_EQUIV | WATER

    def weld_hairlines(self, radius_m, lat, *, report=None):
        """§39 (i) (owner RULINGS 2026-09-13bu): WELD every constrained node
        pair inside ``radius_m`` onto the SENIOR node and drop the degenerate
        segment.  Run AFTER :meth:`snap_to_grid`, which is a 1e-9 deg = 0.11
        mm grid — finer than the mismatch it has to remove.

        WHY HERE.  KCLT: patch node −23317 of ``bank:51`` entered as n11592,
        the tile's OSM WATER edge passed 2.7913 mm away, :meth:`insert_edge`
        split that edge and minted n849288 — a 2.7913 mm constrained WATER
        segment, and 481,602 triangles under 0.1 m² off it (723,015 at the
        second site, 0.2401 mm).  Whatever pass laid the two nodes that
        close, they are ONE node as far as any mesher is concerned, and this
        is the one place every pass's output has already arrived.

        THE SENIOR NODE keeps its coordinate: a node on the tile's OUTER
        boundary first (Triangle4XP's ``-Y`` may not move it at all), then
        one carrying a water bit, then the lower id — so a bank foot welds
        onto the shore and never the shore onto the bank.

        Returns the number of nodes welded away.  ``radius_m`` is a
        REPORTING/repair threshold and an assumption, never a law.
        """
        from scipy.spatial import cKDTree
        m_lat = GEO.lat_to_m
        m_lon = GEO.lon_to_m(lat + 0.5)
        ids = sorted(self.nodes_dico)
        if len(ids) < 2:
            return 0
        pts = numpy.array([(self.nodes_dico[i][0] * m_lon,
                            self.nodes_dico[i][1] * m_lat) for i in ids])
        pairs = cKDTree(pts).query_pairs(radius_m, output_type="ndarray")
        if len(pairs) == 0:
            return 0
        bits = {}
        for (n0, n1), edge_id in self.dico_edges.items():
            mk = self.data_edges[edge_id]
            bits[n0] = bits.get(n0, 0) | mk
            bits[n1] = bits.get(n1, 0) | mk

        def rank(nid):
            x, y = self.nodes_dico[nid]
            on_border = (min(abs(x), abs(x - 1.0)) < 1.0e-9
                         or min(abs(y), abs(y - 1.0)) < 1.0e-9)
            return (0 if on_border else 1,
                    0 if bits.get(nid, 0) & self._WELD_SENIOR_BITS else 1,
                    nid)

        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        for i, j in pairs:
            a, b = find(ids[int(i)]), find(ids[int(j)])
            if a == b:
                continue
            keep, drop = (a, b) if rank(a) <= rank(b) else (b, a)
            parent[drop] = keep
        remap = {nid: find(nid) for nid in ids}
        welded = sum(1 for nid, tgt in remap.items() if tgt != nid)
        if not welded:
            return 0
        for nid, tgt in remap.items():
            if tgt != nid:
                key = self.nodes_dico[nid]
                if self.dico_nodes.get(key) == nid:
                    del self.dico_nodes[key]
                del self.nodes_dico[nid]
                del self.data_nodes[nid]
                self.zprov.dead(nid)
        dico_edges, edges_dico, data_edges = {}, {}, {}
        next_edge_id = 1
        dropped = 0
        for (n0, n1), edge_id in self.dico_edges.items():
            a, b = remap[n0], remap[n1]
            if a == b:
                dropped += 1
                continue
            marker = self.data_edges[edge_id]
            if (a, b) in dico_edges:
                data_edges[dico_edges[(a, b)]] |= marker
            elif (b, a) in dico_edges:
                data_edges[dico_edges[(b, a)]] |= marker
            else:
                dico_edges[(a, b)] = next_edge_id
                edges_dico[next_edge_id] = (a, b)
                data_edges[next_edge_id] = marker
                next_edge_id += 1
        self.dico_edges, self.edges_dico, self.data_edges = (
            dico_edges, edges_dico, data_edges)
        # THE RE-NODING PASS (§39 (ii), owner RULINGS 2026-09-13cg).
        # MOVING a node re-nodes nothing: an edge that passed BESIDE the
        # junior now passes THROUGH the senior, the arrangement is no
        # longer noded, and Triangle4XP refuses the whole tile — "Internal
        # error in segmentintersection(): Topological inconsistency after
        # splitting a segment", measured on the LEMD arm-2 ``.poly``
        # (13cd), from ONE welded node.  So every edge that now passes
        # within the radius of a senior is SPLIT AT that senior.
        seniors = {tgt for nid, tgt in remap.items() if tgt != nid}
        split = self._renode_at(seniors, radius_m, m_lat, m_lon)
        if report is not None:
            report.update({"welded": welded, "degenerate_edges": dropped,
                           "renoded": split, "radius_m": radius_m})
        UI.vprint(1, f"   Hairline weld (§39 (i)/(ii)): {welded} constrained "
                     f"node(s) inside {radius_m * 1000:g} mm welded onto the "
                     f"senior node, {dropped} degenerate segment(s) dropped, "
                     f"{split} edge(s) re-noded.")
        return welded

    def _rebuild_edge_index(self):
        """The r-tree after a wholesale edge rebuild.  ``snap_to_grid`` can
        leave it stale because it runs last and nothing queries it again;
        the re-noding pass DOES query it, so the weld rebuilds it."""
        self.ebbox = Edge_Index()
        for edge_id, (n0, n1) in self.edges_dico.items():
            self.ebbox.insert(edge_id, self.bbox_from_node_ids(n0, n1))

    def _renode_at(self, seniors, radius_m, m_lat, m_lon, rounds=6):
        """Restore the NODED invariant around every welded node: no node
        may stand in the INTERIOR of a constrained edge it is not an
        endpoint of, closer than ``radius_m``.  Returns the split count.

        BOTH DIRECTIONS have to be swept, because a weld changes two
        things at once.  An edge that passed BESIDE the junior now passes
        THROUGH the senior (split it at the senior); and every edge the
        junior CARRIED has been re-routed to the senior, so it now sweeps
        past nodes it never came near (split it at those).  The twin's
        fixture fails on the second alone.

        Bounded iteration: a split only shortens edges, so the fixed point
        comes in a round or two; ``rounds`` caps a pathological input.
        """
        if not seniors:
            return 0
        self._rebuild_edge_index()
        r_lon = radius_m / m_lon
        r_lat = radius_m / m_lat
        total = 0

        def _split(edge_id, nid):
            """Split ``edge_id`` at node ``nid``; the two halves' ids."""
            (n0, n1) = self.edges_dico[edge_id]
            marker = self.data_edges[edge_id]
            del self.dico_edges[(n0, n1)]
            del self.edges_dico[edge_id]
            del self.data_edges[edge_id]
            self.ebbox.delete(edge_id, self.bbox_from_node_ids(n0, n1))
            self.create_edge(n0, nid, marker)
            self.create_edge(nid, n1, marker)

        def _inside(nid, edge_id):
            """``True`` when ``nid`` stands in ``edge_id``'s interior within
            the radius (metres, the frame the ``.poly`` is straight in)."""
            (n0, n1) = self.edges_dico[edge_id]
            if nid in (n0, n1):
                return False
            (x0, y0) = self.nodes_dico[n0]
            (x1, y1) = self.nodes_dico[n1]
            (x, y) = self.nodes_dico[nid]
            ax, ay = x0 * m_lon, y0 * m_lat
            bx, by = x1 * m_lon, y1 * m_lat
            px, py = x * m_lon, y * m_lat
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy
            if L <= 0.0:
                return False
            t = ((px - ax) * dx + (py - ay) * dy) / L
            if not (0.0 < t < 1.0):
                return False
            return sqrt((px - (ax + t * dx)) ** 2
                        + (py - (ay + t * dy)) ** 2) <= radius_m

        from scipy.spatial import cKDTree
        for _round in range(rounds):
            split_here = 0
            # (a) an edge that now passes THROUGH a senior
            for nid in sorted(seniors):
                if nid not in self.nodes_dico:
                    continue
                x, y = self.nodes_dico[nid]
                box = (x - r_lon, y - r_lat, x + r_lon, y + r_lat)
                for edge_id in list(self.ebbox.intersection_ids(box)):
                    if edge_id in self.edges_dico and _inside(nid, edge_id):
                        _split(edge_id, nid)
                        split_here += 1
            # (b) an edge the weld RE-ROUTED, now sweeping past other nodes
            touched = [e for e, (n0, n1) in self.edges_dico.items()
                       if n0 in seniors or n1 in seniors]
            if touched:
                ids = sorted(self.nodes_dico)
                tree = cKDTree(numpy.array(
                    [(self.nodes_dico[i][0] * m_lon,
                      self.nodes_dico[i][1] * m_lat) for i in ids]))
                for edge_id in touched:
                    if edge_id not in self.edges_dico:
                        continue
                    (n0, n1) = self.edges_dico[edge_id]
                    (x0, y0) = self.nodes_dico[n0]
                    (x1, y1) = self.nodes_dico[n1]
                    a = numpy.array([x0 * m_lon, y0 * m_lat])
                    b = numpy.array([x1 * m_lon, y1 * m_lat])
                    mid = 0.5 * (a + b)
                    reach = 0.5 * float(numpy.linalg.norm(b - a)) + radius_m
                    for k in tree.query_ball_point(mid, reach):
                        nid = ids[k]
                        if edge_id not in self.edges_dico:
                            break
                        if _inside(nid, edge_id):
                            _split(edge_id, nid)
                            split_here += 1
                            break
            total += split_here
            if not split_here:
                break
        return total

    def node_vertices_on_edges(self, radius_m, lat, rounds=6):
        """§39 (1) NO VERTEX BESIDE AN EDGE, at the vector map (issue #71).

        Every constrained edge whose INTERIOR passes within ``radius_m`` of
        a node it does not end at is SPLIT AT that node; nothing moves.
        Returns the split count.

        WHY.  NLWF -14.31235, -178.06844: the shore weld projects a
        patch-ring vertex onto the coastline, and the ring runs along the
        coast to it and turns inland.  The tile's ``.poly`` carried the sea
        edge WHOLE beside that vertex and beside a seawall end (0.008-0.046
        mm after the 9-dp write, four pairs), and Triangle4XP filled the
        hairlines with 1,368,039 triangles under 0.01 m^2.  A synthetic
        :meth:`insert_edge` of the same coordinates DOES node them, so the
        insertion route that left the edge whole is unattributed; this pass
        is the one site every route has arrived at (4 splits, 4 -> 0
        UNMESHABLE, 1.47 M -> 69,890 triangles, pools level 14 -> 3).
        Run AFTER :meth:`snap_to_grid`, which is the last move
        any node makes.  ``radius_m`` is ``split_spacing_m`` — the same
        degenerate floor the crossing test already treats as ONE point.
        """
        if radius_m <= 0.0 or not self.edges_dico:
            return 0
        import shapely
        m_lat = GEO.lat_to_m
        m_lon = GEO.lon_to_m(lat + 0.5)
        total = 0
        for _round in range(rounds):
            # ONE vectorised candidate query (STRtree ``dwithin`` in the
            # metric frame), then the exact interior test in numpy: the
            # per-node r-tree loop cost 18.7 s on the LEMD tile's 389 k
            # nodes; this is the same predicate.
            nids = numpy.fromiter(self.nodes_dico, dtype=numpy.int64)
            nxy = numpy.array([self.nodes_dico[i] for i in nids.tolist()],
                              dtype=float) * (m_lon, m_lat)
            row = {int(n): k for k, n in enumerate(nids.tolist())}
            eids = list(self.edges_dico)
            e01 = numpy.array([(row[self.edges_dico[e][0]],
                                row[self.edges_dico[e][1]]) for e in eids],
                              dtype=numpy.int64)
            segs = shapely.linestrings(numpy.stack(
                [nxy[e01[:, 0]], nxy[e01[:, 1]]], axis=1))
            tree = shapely.STRtree(segs)
            pi, si = tree.query(shapely.points(nxy), predicate="dwithin",
                                distance=radius_m)
            keep = (e01[si, 0] != pi) & (e01[si, 1] != pi)
            pi, si = pi[keep], si[keep]
            a = nxy[e01[si, 0]]
            d = nxy[e01[si, 1]] - a
            L = (d * d).sum(axis=1)
            ok = L > 0.0
            t = numpy.zeros(len(pi))
            t[ok] = ((nxy[pi[ok]] - a[ok]) * d[ok]).sum(axis=1) / L[ok]
            inside = ok & (t > 0.0) & (t < 1.0)
            if not inside.any():
                break
            # every edge's nodes, in order along it: the edge becomes the
            # chain through them — ONE split per edge however many stand
            # on it
            by_edge: dict = {}
            for k in numpy.nonzero(inside)[0].tolist():
                by_edge.setdefault(int(si[k]), []).append(
                    (float(t[k]), int(nids[pi[k]])))
            for s_idx, hits in by_edge.items():
                edge_id = eids[s_idx]
                (n0, n1) = self.edges_dico[edge_id]
                marker = self.data_edges[edge_id]
                del self.dico_edges[(n0, n1)]
                del self.edges_dico[edge_id]
                del self.data_edges[edge_id]
                self.ebbox.delete(edge_id, self.bbox_from_node_ids(n0, n1))
                chain = [n0] + [n for _t, n in sorted(hits)] + [n1]
                # a piece may already exist (the ring along the coast):
                # ``create_edge`` ORs the marker in — ONE segment
                for p, q in zip(chain, chain[1:]):
                    if p != q:
                        self.create_edge(p, q, marker)
                total += len(hits)
        return total

    def drop_outside_tile(self, coverage=None, digits=9):
        """Drop what lies beyond the tile's unit square; return the number
        of edges dropped.

        The patch of an airport on two tiles carries both halves, and
        Triangle4XP clamps every vertex it writes to the square: a ring
        beyond the edge came out as zero-area triangles lying on it
        (107,976 on one tile).  Run once the tile's own edges are in
        (every ring that crosses them has its node there), just before
        :meth:`snap_to_grid`; ``digits`` is that grid's.  Nothing inside
        or on the edge moves.

        ``coverage`` (the patch area) closes the rings so cut: the tile's
        edge inside it carries INTERP_ALT, as it does for a road or a
        water polygon that ``cut_to_tile`` cut."""
        beyond, strictly_in = set(), set()
        for nid, (x, y) in self.nodes_dico.items():
            (x, y) = (round(x, digits), round(y, digits))
            if not (0 <= x <= 1 and 0 <= y <= 1):
                beyond.add(nid)
            elif 0 < x < 1 and 0 < y < 1:
                strictly_in.add(nid)
        if not beyond:
            return 0
        dropped, held = 0, set()
        for ends, edge_id in list(self.dico_edges.items()):
            if beyond.isdisjoint(ends):
                continue
            if not strictly_in.isdisjoint(ends):    # not noded at the edge
                held.update(ends)
                continue
            del self.dico_edges[ends]
            del self.edges_dico[edge_id]
            del self.data_edges[edge_id]
            dropped += 1
        for nid in beyond - held:
            del self.dico_nodes[self.nodes_dico.pop(nid)]
            del self.data_nodes[nid]
        square = geometry.box(0, 0, 1, 1)
        for key in list(self.seeds):
            self.seeds[key] = [
                seed for seed in self.seeds[key]
                if square.covers(geometry.Point(seed[0], seed[1]))]
            if not self.seeds[key]:
                del self.seeds[key]
        if coverage is not None and not square.covers(coverage):
            covered = prep(coverage)
            for edge_id, (id0, id1) in self.edges_dico.items():
                if id0 in strictly_in or id1 in strictly_in:
                    continue
                middle = (numpy.array(self.nodes_dico[id0])
                          + self.nodes_dico[id1]) / 2
                if (numpy.isin(numpy.round(middle, digits), (0, 1)).any()
                        and covered.contains(geometry.Point(middle))):
                    self.data_edges[edge_id] |= (
                        self.dico_attributes["INTERP_ALT"])
        return dropped

    def snap_to_grid(self, digits):
        next_node_id = 1
        next_edge_id = 1
        dico_nodes_new = {}
        dico_edges_new = {}
        nodes_dico_new = {}
        edges_dico_new = {}
        data_nodes_new = {}
        data_edges_new = {}
        dico_old_to_new = {}
        data_nodes = self.data_nodes
        data_edges = self.data_edges
        # O4_ZProv: the new nodes whose z comes from a tainted old node.
        taint = self.zprov.taint
        tainted_pairs = []
        # ``.items()`` in both loops: the old id and the old edge id were
        # each re-looked-up two or three times per entry, on dicts with a
        # million-plus entries.  Same iteration order (insertion order),
        # same values.
        for key, old_id in self.dico_nodes.items():
            key_new = (round(key[0], digits), round(key[1], digits))
            if key_new in dico_nodes_new:
                idx_new = dico_nodes_new[key_new]
            else:
                idx_new = next_node_id
                dico_nodes_new[key_new] = idx_new
                next_node_id += 1
                nodes_dico_new[idx_new] = key_new
                data_nodes_new[idx_new] = data_nodes[old_id]
                if taint and old_id in taint:
                    tainted_pairs.append((idx_new, old_id))
            dico_old_to_new[old_id] = idx_new
        self.zprov.renumber(tainted_pairs)
        for (id0, id1), old_edge_id in self.dico_edges.items():
            (id0n, id1n) = (dico_old_to_new[id0], dico_old_to_new[id1])
            if id0n == id1n:
                continue
            marker = data_edges[old_edge_id]
            if (id0n, id1n) in dico_edges_new:
                eid = dico_edges_new[(id0n, id1n)]
                data_edges_new[eid] = (
                    data_edges_new[eid] | marker
                )  # bitwise add new marker if necessary
            elif (id1n, id0n) in dico_edges_new:
                eid = dico_edges_new[(id1n, id0n)]
                data_edges_new[eid] = (
                    data_edges_new[eid] | marker
                )  # bitwise add new marker if necessary
            else:
                dico_edges_new[(id0n, id1n)] = next_edge_id
                edges_dico_new[next_edge_id] = (id0n, id1n)
                data_edges_new[next_edge_id] = marker
                next_edge_id += 1
        UI.vprint(
            2,
            "Simplified ",
            len(self.dico_nodes) - len(dico_nodes_new),
            "duplicate nodes and",
            len(self.dico_edges) - len(dico_edges_new),
            "zero length edges.",
        )
        (
            self.dico_nodes,
            self.nodes_dico,
            self.dico_edges,
            self.edges_dico,
            self.data_nodes,
            self.data_edges,
        ) = (
            dico_nodes_new,
            nodes_dico_new,
            dico_edges_new,
            edges_dico_new,
            data_nodes_new,
            data_edges_new,
        )

    def write_node_file(self, node_file_name):
        # note that Triangle4XP too is writing a(nother) node file, which as
        # more node attributes
        total_nodes = len(self.dico_nodes)
        f = open(node_file_name, "w", newline="\n")
        f.write(str(total_nodes) + " 2 1 0\n")
        # Same text, same ``.9f`` conversion (``format(v, '.9f')`` IS what
        # ``"{:.9f}".format(v)`` calls), assembled in blocks: this loop
        # runs once per node — a million times on a KCLT-class tile — and
        # was paying for a list, a join and a stream write per line.
        nodes_dico = self.nodes_dico
        data_nodes = self.data_nodes
        block = []
        append = block.append
        for idx in sorted(nodes_dico.keys()):
            (x, y) = nodes_dico[idx]
            append(f"{idx} {x:.9f} {y:.9f} {data_nodes[idx]:.9f}\n")
            if len(block) >= 8192:
                f.write("".join(block))
                block = []
                append = block.append
        if block:
            f.write("".join(block))
        f.close()

    def write_poly_file(self, poly_file_name):
        f = open(poly_file_name, "w", newline="\n")
        f.write("0 2 1 0\n")
        f.write("\n")
        total_edges = len(self.edges_dico)
        f.write(str(total_edges) + " 1\n")
        idx = 1
        # Blocked for the same reason as write_node_file, and reading the
        # endpoints once instead of twice.  Identical text: every field is
        # an int spelled by str().
        data_edges = self.data_edges
        block = []
        append = block.append
        for edge_id, (end0, end1) in self.edges_dico.items():
            append(f"{idx} {end0} {end1} {data_edges[edge_id]}\n")
            idx += 1
            if len(block) >= 8192:
                f.write("".join(block))
                block = []
                append = block.append
        if block:
            f.write("".join(block))
        f.write("\n" + str(len(self.holes)) + "\n")
        idx = 1
        for hole in self.holes:
            f.write(
                str(idx)
                + " "
                + " ".join(["{:.15f}".format(h) for h in hole])
                + "\n"
            )
            idx += 1
        total_seeds = numpy.sum([len(self.seeds[key]) for key in self.seeds])
        if total_seeds == 0:
            f.write("\n0\n")
        else:
            f.write("\n" + str(total_seeds) + "\n")
            idx = 1
            for long_key in sorted(
                self.dico_attributes.items(), key=lambda item: item[1]
            ):
                (key, marker) = long_key
                if key not in self.seeds:
                    continue
                for seed_index, seed in enumerate(self.seeds[key]):
                    # The fifth field is a REGIONAL AREA CONSTRAINT and is
                    # written ONLY for a seed that carries one (the bank
                    # annulus, RULINGS 2026-09-09x): every other region
                    # record stays byte-identical.
                    area = self.seed_areas.get((key, seed_index))
                    f.write(
                        str(idx)
                        + " "
                        + " ".join(["{:.15f}".format(s) for s in seed])
                        + " "
                        + str(marker)
                        + ("" if area is None else " {:.15g}".format(area))
                        + "\n"
                    )
                    idx += 1
        f.close()
        return


################################################################################
def MultiPolygon_to_Indexed_Polygons(multipol, merge_overlappings=True):
    def merge_pol(pol, id_pol):
        ids_to_merge = []
        for polid in idx_pol.intersection(pol.bounds):
            if pol.intersection(dico_pol[polid]).area:
                ids_to_merge.append(polid)
        if not ids_to_merge:
            idx_pol.insert(id_pol, pol.bounds)
            dico_pol[id_pol] = pol
            id_pol += 1
            return id_pol
        try:
            merged_pols = ops.unary_union(
                [dico_pol[polid] for polid in ids_to_merge] + [pol]
            )
        except Exception as e:
            UI.bug_report()
            UI.vprint(2, e)
            return id_pol
        for polid in ids_to_merge:
            idx_pol.delete(polid, dico_pol[polid].bounds)
            dico_pol.pop(polid, None)
        for pol in (
            merged_pols.geoms
            if "Multi" in merged_pols.geom_type
            else [merged_pols]
        ):
            assert isinstance(pol, geometry.Polygon)
            for subpol in [pol]:  # in split_polygon(merged_pols,10):
                idx_pol.insert(id_pol, subpol.bounds)
                dico_pol[id_pol] = subpol
                id_pol += 1
        return id_pol

    def add_pol(pol, id_pol):
        dico_pol[id_pol] = pol
        id_pol += 1
        return id_pol

    UI.progress_bar(1, 0)
    idx_pol = index.Index()
    dico_pol = {}
    id_pol = 0
    todo = len(multipol.geoms) if "Multi" in multipol.geom_type else 1
    step = int(todo / 100) + 1
    done = 0
    # we sort the geometries according to the area of their bounding box,
    # larger first since it is probably more efficient this way
    iterloop = (
        sorted(
            multipol.geoms,
            key=lambda geom: geometry.box(*geom.bounds).area,
            reverse=True,
        )
        if "Multi" in multipol.geom_type
        else [multipol]
    )
    for pol in iterloop:
        if not pol.area:
            done += 1
            continue
        if not pol.is_valid:
            UI.logprint(
                "Invalid polygon detected at", list(pol.exterior.coords)[0]
            )
            done += 1
            continue
        if merge_overlappings:
            id_pol = merge_pol(pol, id_pol)
        else:
            id_pol = add_pol(pol, id_pol)
        done += 1
        if done % step == 0:
            UI.progress_bar(1, int(100 * done / todo))
            if UI.red_flag:
                return 0
    return (idx_pol, dico_pol)


################################################################################
def cut_to_tile(
    input_geometry, xmin=0, xmax=1, ymin=0, ymax=1, strictly_inside=False
):
    if not strictly_inside:
        return input_geometry.intersection(
            geometry.Polygon(
                [
                    (xmin, ymin),
                    (xmax, ymin),
                    (xmax, ymax),
                    (xmin, ymax),
                    (xmin, ymin),
                ]
            )
        )
    else:
        return input_geometry.intersection(
            geometry.Polygon(
                [
                    (xmin, ymin),
                    (xmax, ymin),
                    (xmax, ymax),
                    (xmin, ymax),
                    (xmin, ymin),
                ]
            )
        ).difference(
            geometry.LineString(
                [
                    (xmin, ymin),
                    (xmax, ymin),
                    (xmax, ymax),
                    (xmin, ymax),
                    (xmin, ymin),
                ]
            )
        )


################################################################################
def ensure_MultiPolygon(input_geometry):
    if input_geometry.is_empty:
        return geometry.MultiPolygon()
    elif input_geometry.geom_type == "MultiPolygon":
        return input_geometry
    elif input_geometry.geom_type == "Polygon":
        return geometry.MultiPolygon([input_geometry])
    elif "Collection" in input_geometry.geom_type:
        return geometry.MultiPolygon(
            (pol for pol in input_geometry.geoms if pol.geom_type == "Polygon")
        )
    else:
        return geometry.MultiPolygon()


################################################################################
def ensure_MultiLineString(input_geometry):
    if input_geometry.is_empty:
        return geometry.MultiLineString()
    elif input_geometry.geom_type == "MultiLineString":
        return input_geometry
    elif input_geometry.geom_type in ["LineString", "LinearRing"]:
        return geometry.MultiLineString([input_geometry])
    elif "Collection" in input_geometry.geom_type:
        valid_lines = [line for line in input_geometry.geoms
                        if line.geom_type in ["LineString", "LinearRing"]]
        return geometry.MultiLineString(valid_lines or [])
    else:
        return geometry.MultiLineString()


################################################################################
def indexed_difference(idx_pol1, dico_pol1, idx_pol2, dico_pol2):
    idx_out = index.Index()
    dico_out = {}
    idnew = 0
    for polid1, pol1 in dico_pol1.items():
        for polid2 in idx_pol2.intersection(pol1.bounds):
            if pol1.intersects(dico_pol2[polid2]):
                pol1 = pol1.difference(dico_pol2[polid2])
        if pol1.area:
            for pol in pol1 if "Multi" in pol1.geom_type else [pol1]:
                idx_out.insert(idnew, pol.bounds)
                dico_out[idnew] = pol
                idnew += 1
    return idx_out, dico_out


################################################################################
def coastline_to_MultiPolygon(coastline, lat, lon, custom_source=False):
    def encode_to_next(coord, new_way, remove_coords):
        UI.vprint(3, "Computing next  coord for", coord)
        if coord in inits:
            UI.vprint(3, "    This is an init one")
            idx = inits.index(coord)
            new_way += segments[idx][2]
            next_coord = segments[idx][1]
            UI.vprint(3, "    End one is", next_coord)
            remove_coords.append(coord)
            remove_coords.append(next_coord)
        else:
            UI.vprint(3, "    This is and end one")
            idx = bdcoords.index(coord)
            if idx < len(bdcoords) - 1:
                next_coord = bdcoords[idx + 1]
                UI.vprint(3, "    The following one is", next_coord)
                next_coord_loop = next_coord
            else:
                next_coord = bdcoords[0]
                next_coord_loop = next_coord + 4
            interp_coord = ceil(coord)
            while interp_coord < next_coord_loop:
                new_way += bd_point(interp_coord)
                UI.vprint(3, "Interp coord", bd_point(interp_coord))
                interp_coord += 1
        return next_coord

    coastline = ensure_MultiLineString(coastline)
    islands = []
    interior_seas = []
    segments = []
    bdpolys = []
    ends = []
    inits = []
    osm_error = False
    osm_badpoints = []
    for line in coastline.geoms:
        if line.is_ring:
            if custom_source or geometry.LinearRing(line).is_ccw:
                islands.append(list(line.coords))
            else:
                interior_seas.append(list(line.coords))
        else:
            tmp = list(line.coords)
            if (
                numpy.min(
                    numpy.abs(
                        [tmp[0][0] - int(tmp[0][0]), tmp[0][1] - int(tmp[0][1])]
                    )
                )
                > 0.00001
            ):
                osm_error = True
                osm_badpoints.append((tmp[0][1] + lat, tmp[0][0] + lon))
            if (
                numpy.min(
                    numpy.abs(
                        [
                            tmp[-1][0] - int(tmp[-1][0]),
                            tmp[-1][1] - int(tmp[-1][1]),
                        ]
                    )
                )
                > 0.00001
            ):
                osm_error = True
                osm_badpoints.append((tmp[-1][1] + lat, tmp[-1][0] + lon))
            segments.append([bd_coord(tmp[0]), bd_coord(tmp[-1]), tmp])
            ends.append(bd_coord(tmp[-1]))
            inits.append(bd_coord(tmp[0]))
    if osm_error:
        UI.lvprint(
            1,
            "ERROR in OSM coastline data. Coastline abruptly stops at",
            osm_badpoints,
        )
        return geometry.MultiPolygon()
    bdcoords = sorted(ends + inits)
    UI.vprint(3, "bdcoords=", bdcoords)
    UI.vprint(3, "inits=", ends)
    UI.vprint(3, "ends=", inits)
    while bdcoords:
        UI.vprint(3, "new loop")
        new_way = []
        remove_coords = []
        first_coord = bdcoords[0]
        next_coord = encode_to_next(first_coord, new_way, remove_coords)
        count = 0
        while next_coord != first_coord:
            count += 1
            UI.vprint(3, next_coord)
            next_coord = encode_to_next(next_coord, new_way, remove_coords)
            if count == 1000:  # dead loop caused by faulty osm coastline data
                UI.lvprint(
                    1,
                    "ERROR is OSM coastline data, probably caused by a ",
                    "coastline way with wrong orientation.",
                )
                return geometry.MultiPolygon()
        bdpolys.append(new_way)
        for coord in remove_coords:
            try:
                bdcoords.remove(coord)
            except:
                (x, y) = bd_point(coord)
                UI.lvprint(
                    1,
                    "ERROR is OSM coastline data, probably caused by a ",
                    "triple junction around lat=",
                    str(y + lat),
                    " lon=",
                    str(x + lon),
                )
                return geometry.MultiPolygon()
    if not bdpolys:  # and islands:
        bdpolys.append([(0, 0), (0, 1), (1, 1), (1, 0)])
    outpol = ops.unary_union(
        [geometry.Polygon(bdpoly).buffer(0) for bdpoly in bdpolys]
    )
    inpol = ensure_MultiPolygon(
        cut_to_tile(
            ops.unary_union(
                [
                    geometry.Polygon(loop).buffer(0)
                    for loop in islands + interior_seas
                ]
            )
        )
    )
    return ensure_MultiPolygon(outpol.symmetric_difference(inpol))


################################################################################
def bd_coord(pt):
    # distance along the boundary of the unit square in cw direction starting
    # from (0,0)
    return geometry.LineString(
        [(0, 0), (0, 1), (1, 1), (1, 0), (0, 0)]
    ).project(geometry.Point(pt))


################################################################################
def bd_point(coord):
    # point a coord distance along the boundary of the unit square in
    # cw direction starting from (0,0)
    return list(
        geometry.LineString([(0, 0), (0, 1), (1, 1), (1, 0), (0, 0)])
        .interpolate(coord % 4)
        .coords
    )


################################################################################
def length_in_meters(way_or_geometry):
    if isinstance(way_or_geometry, numpy.ndarray):
        return (
            affinity.scale(
                geometry.LineString(way_or_geometry), scalx, 1
            ).length
            * GEO.lat_to_m
        )
    else:
        return affinity.scale(way_or_geometry, scalx, 1).length * GEO.lat_to_m


################################################################################
# When we buffer a collection of polygon they might become very close to each
# others or form very small inner holes. The next function will first grow them
# by a larger amount than the goal one, and then shrink the resulting set by the
# difference. This has the desired effect has small holes are note recreated
# once filled.
################################################################################
def improved_buffer(
    input_geometry,
    buffer_width,
    separation_width,
    simplify_length,
    show_progress=False,
):
    buffer_width *= GEO.m_to_lat
    separation_width *= GEO.m_to_lat
    simplify_length *= GEO.m_to_lat
    if show_progress:
        UI.progress_bar(1, 0)
    input_geometry = affinity.affine_transform(
        input_geometry, [scalx, 0, 0, 1, 0, 0]
    )
    output_geometry = input_geometry.buffer(
        buffer_width + separation_width,
        join_style=2,
        mitre_limit=1.5,
        quad_segs=1,
    )
    if show_progress:
        UI.progress_bar(1, 40)
    if UI.red_flag:
        return geometry.Polygon()
    output_geometry = output_geometry.buffer(
        -1 * separation_width, join_style=2, mitre_limit=1.5, quad_segs=1
    )
    if show_progress:
        UI.progress_bar(1, 80)
    if UI.red_flag:
        return geometry.Polygon()
    if simplify_length:
        output_geometry = output_geometry.simplify(simplify_length)
    if show_progress:
        UI.progress_bar(1, 100)
    if UI.red_flag:
        return geometry.Polygon()
    output_geometry = affinity.affine_transform(
        output_geometry, [1 / scalx, 0, 0, 1, 0, 0]
    )
    return output_geometry


################################################################################
# Computes the normal vectors along a way, obtained at each node as the mean
# between the normals to the segments departing and arriving at that node.
# The parameter scalx is inteded to account for orthogonal but non euclidean
# metrics, in the case of geographic coordinates this is just cos(lat*pi/180)
################################################################################
def weighted_normals(way, side="left"):  # normalized in the given metric
    N = len(way)
    if N < 2:
        return numpy.zeros(N)
    sign = (
        numpy.array([[-1 / scalx, 1]])
        if side == "left"
        else numpy.array([[1 / scalx, -1]])
    )
    tg = way[1:] - way[:-1]
    tg[:, 0] *= scalx
    tg = tg / (1e-6 + numpy.linalg.norm(tg, axis=1)).reshape(N - 1, 1)
    tg = numpy.vstack([tg, tg[-1]])
    if N > 2:
        scale = 1e-6 + numpy.linalg.norm(tg[1:-1] + tg[:-2], axis=1).reshape(
            N - 2, 1
        )
        tg[1:-1] = (tg[1:-1] + tg[:-2]) / (scale)
        if (way[0] == way[-1]).all():
            scale = 1e-6 + numpy.linalg.norm(tg[0] + tg[-1])
            tg[0] = tg[-1] = (tg[0] + tg[-1]) / (scale)
    return numpy.roll(tg, 1, axis=1) * sign


################################################################################
def shift_way(way, shift, side="left"):  # shift in m
    return way + shift * GEO.m_to_lat * weighted_normals(way, side)


################################################################################
def buffer_simple_way(way, width):  # width assumed in meter
    width *= GEO.m_to_lat
    way_normals = weighted_normals(way, "left")
    return numpy.concatenate(
        (
            way - 0.5 * width * way_normals,
            (way + 0.5 * width * way_normals)[::-1],
            way[:1] - 0.5 * width * way_normals[:1],
        )
    )


################################################################################
def refine_way(way, max_length):  # max_length assumed in meter
    new_way = []
    for i in range(len(way) - 1):
        new_way.append(way[i])
        ins = int(
            sqrt(
                numpy.sum(
                    (way[i] - way[i + 1]) ** 2 * numpy.array([[scalx ** 2, 1]])
                )
            )
            * GEO.lat_to_m
            // max_length
        )
        new_way.extend(
            [
                (
                    j / (ins + 1) * way[i + 1][0]
                    + (ins + 1 - j) / (ins + 1) * way[i][0],
                    j / (ins + 1) * way[i + 1][1]
                    + (ins + 1 - j) / (ins + 1) * way[i][1],
                )
                for j in range(1, ins + 1)
            ]
        )
    new_way.append(way[-1])
    return numpy.array(new_way)


################################################################################
#  THE LONGITUDINAL ROAD CLAMP
#  (owner RULINGS 2026-08-31b "ROAD PROFILE LAW" + "LEVERAGE THE CORE";
#  docs/specs/linear-transport-redesign-spec.md §2 item 1)
#
#  The law in one line: a road FOLLOWS TERRAIN, and where terrain exceeds
#  the road's grade cap it LIFTS or CUTS the MINIMUM needed to hold the
#  cap.  Everything below is that sentence, per way, on the CENTERLINE.
################################################################################

#: Station spacing of the clamp (metres).  <= 20 m on purpose: the
#: instrument that prices the clamp must OUTRESOLVE ``emit_decimate``'s
#: 60 m chords (census #112), and a profile law sampled coarser than the
#: geometry it governs cannot see the step it creates.
DEFAULT_ROAD_STATION_M = 20.0

#: How far two bridge-deck pins may contradict each other before §6
#: REFUSES the span.  One emit quantum (0.01 m) is rounding; anything
#: above it is two abutment values the road cap genuinely cannot both
#: reach.
_PIN_FEASIBILITY_TOL_M = 0.01


def _cap_cumsum(s, cap):
    """``cs`` — the cap's own arclength metric along ``s``.

    A SCALAR ``cap`` keeps today's ``cap * s`` VERBATIM (bit-identity,
    spec §2-SUPPLEMENT S.1 (4) / twin T1).  A PER-SEGMENT array (length
    ``n − 1``) becomes ``concat(0, cumsum(cap_seg · ds))``: the four
    max-plus / min-plus sweeps below are then Lipschitz in THAT metric,
    i.e. each segment holds ITS OWN cap.
    """
    s = numpy.asarray(s, dtype=numpy.float64).ravel()
    arr = numpy.asarray(cap, dtype=numpy.float64)
    if arr.ndim == 0:
        return float(arr) * s
    if len(arr) != max(len(s) - 1, 0):
        raise ValueError(
            "per-segment cap must have len(stations) - 1 entries "
            "(%d vs %d)" % (len(arr), max(len(s) - 1, 0)))
    ds = numpy.diff(s)
    return numpy.concatenate(([0.0], numpy.cumsum(arr * ds)))


def _cap_is_usable(cap):
    """A cap (scalar or per-segment) the clamp can run on."""
    arr = numpy.asarray(cap, dtype=numpy.float64)
    if arr.ndim == 0:
        return bool(numpy.isfinite(arr) and arr > 0)
    return bool(len(arr) and numpy.isfinite(arr).all() and (arr > 0).all())


def cap_lipschitz_pin_envelope(stations_s, cap, pin_idx, pin_val):
    """``(lower, upper)`` — the tightest cap-Lipschitz corridor that
    passes EXACTLY through the pins.

        upper(s) = min over pins ( p_k + cap·|s − s_k| )
        lower(s) = max over pins ( p_k − cap·|s − s_k| )

    At a pinned station ``lower == upper == p``, so a profile clipped
    into this corridor takes the pin exactly; away from the pins the
    corridor opens at the cap, which IS "the chain reaches it at
    ``SERVICE_ROAD_MAX_GRADE`` like any other pinned end" (RULINGS
    2026-08-30c §5).  ``lower > upper`` anywhere means two pins cannot
    both be reached at the cap — §6's refusal, detected here rather than
    guessed at a call site.

    Computed with the same two max-plus / min-plus sweeps the envelope
    itself uses, so pins cost O(n) and no Python loop over stations.
    """
    s = numpy.asarray(stations_s, dtype=numpy.float64).ravel()
    n = len(s)
    inf = numpy.inf
    up = numpy.full(n, inf)
    lo = numpy.full(n, -inf)
    for i, v in zip(pin_idx, pin_val):
        i = int(i)
        if 0 <= i < n:
            up[i] = min(up[i], float(v))
            lo[i] = max(lo[i], float(v))
    cs = _cap_cumsum(s, cap)
    # upper: min-plus distance transform of ``up``
    a = up - cs
    numpy.minimum.accumulate(a, out=a)
    b = (up + cs)[::-1].copy()
    numpy.minimum.accumulate(b, out=b)
    upper = numpy.minimum(a + cs, b[::-1] - cs)
    # lower: max-plus distance transform of ``lo``
    a = lo + cs
    numpy.maximum.accumulate(a, out=a)
    b = (lo - cs)[::-1].copy()
    numpy.maximum.accumulate(b, out=b)
    lower = numpy.maximum(a - cs, b[::-1] + cs)
    return lower, upper


def cap_lipschitz_profile(stations_s, values, cap, pin_idx=None,
                          pin_val=None):
    """THE CLAMP, geometry-free so a twin can state it directly.

    ``stations_s`` are ascending arclengths (metres) along ONE way,
    ``values`` its per-station terrain altitude, ``cap`` the longitudinal
    grade limit as a fraction (0.08 = 8 %) — a SCALAR (today's behaviour,
    bit-identical) or a PER-SEGMENT array of length ``n − 1``, one cap
    per segment (spec §2-SUPPLEMENT S.1 (4)).  Returns the per-station
    clamped altitude.

    THE ALGORITHM is the retired ``free_road_profile.chain_profile``'s
    ENVELOPE branch — the one clause of that pass RULINGS 31b keeps —
    with every station its own source instead of a pin set,
    which is what a core road with no pins means:

        ceil(s)  = min over stations ( z_j + cap·|s − s_j| )   (minorant)
        floor(s) = max over stations ( z_j − cap·|s − s_j| )   (majorant)
        clamped  = (floor + ceil) / 2

    ``floor`` is the smallest cap-Lipschitz function that is >= the
    terrain (the LIFT-ONLY answer, an embankment everywhere) and
    ``ceil`` the largest that is <= it (the CUT-ONLY answer, a cutting
    everywhere).  Their mid-profile is cap-Lipschitz because both are,
    and it is the MINIMUM intervention in the sup norm: for a chain,
    ``max(floor − ceil)`` is exactly the profile's worst cap violation
    ``max_{j,k}(|z_j − z_k| − cap·d_jk)``, and no cap-lawful profile can
    sit closer than half of that to the terrain.  So the clamp lifts the
    low side and cuts the high side by the same, smallest possible
    amount — "lift or cut the minimum needed to hold the cap".

    WHERE THE TERRAIN IS ALREADY CAP-LAWFUL THE RESULT IS THE TERRAIN,
    identically: terrain is then its own smallest majorant and largest
    minorant, so ``floor == ceil == z``.  That identity is the owner's
    "a road capped below 8 % into a cutting is a defect" expressed as a
    property of the code, and it is the first twin.

    Both envelopes are computed in two vectorised sweeps each (the
    max-plus/min-plus distance transform along the chain), so the pass
    is O(n) in numpy with no Python loop over stations.

    ``pin_idx`` / ``pin_val`` — THE BRIDGE-DECK PIN (redesign spec §4,
    re-expressing RULINGS 2026-08-30c §5).  A pinned station takes its
    pin EXACTLY and the profile reaches it at the cap from both sides:
    the mid-profile above is CLIPPED into
    :func:`cap_lipschitz_pin_envelope`'s corridor, which is again
    cap-Lipschitz (a min/max of cap-Lipschitz functions is
    cap-Lipschitz) and equals the pin at the pin.  Where two pins cannot
    both be reached at the cap the corridor inverts; that is §6's
    REFUSAL and this returns the UNPINNED profile — "the misplaced
    object is the bridge, and a bridge that cannot be built lawfully is
    not built" — with ``refused=True`` in the second return value.

    Returns the clamped altitudes, or ``(altitudes, report)`` when pins
    were offered, so the caller can price §6 and the approach grades.
    """
    s = numpy.asarray(stations_s, dtype=numpy.float64).ravel()
    z = numpy.asarray(values, dtype=numpy.float64).ravel()
    _pinned = pin_idx is not None and len(pin_idx) > 0
    if len(z) < 2 or not _cap_is_usable(cap):
        out = z.copy()
        return (out, {"pins": 0, "refused": False}) if _pinned else out
    cs = _cap_cumsum(s, cap)
    # Smallest cap-Lipschitz MAJORANT: max_j (z_j - cap*|s-s_j|).
    fwd = numpy.maximum.accumulate(z + cs) - cs           # over j <= i
    bwd = numpy.maximum.accumulate((z - cs)[::-1])[::-1] + cs  # over j >= i
    floor = numpy.maximum(fwd, bwd)
    # Largest cap-Lipschitz MINORANT: min_j (z_j + cap*|s-s_j|).
    fwd = numpy.minimum.accumulate(z - cs) + cs
    bwd = numpy.minimum.accumulate((z + cs)[::-1])[::-1] - cs
    ceil_ = numpy.minimum(fwd, bwd)
    mid = 0.5 * (floor + ceil_)
    if not _pinned:
        return mid
    lower, upper = cap_lipschitz_pin_envelope(s, cap, pin_idx, pin_val)
    gap = lower - upper
    worst = float(numpy.nanmax(gap[numpy.isfinite(gap)])) \
        if numpy.isfinite(gap).any() else 0.0
    report = {
        "pins": int(len(pin_idx)),
        "refused": bool(worst > _PIN_FEASIBILITY_TOL_M),
        "worst_infeasibility_m": round(max(worst, 0.0), 4),
    }
    if report["refused"]:
        return mid, report
    out = numpy.minimum(numpy.maximum(mid, lower), upper)
    report["max_pin_move_m"] = round(
        float(numpy.abs(out - mid).max()) if len(out) else 0.0, 4)
    report["max_pin_lift_m"] = round(
        float(numpy.abs(out - z).max()) if len(out) else 0.0, 4)
    return out, report


def road_neighbourhood_law():
    """``{runout_m, budget_m, cap_ceiling, class_caps}`` — THE ONE LAW
    TABLE (spec §2-SUPPLEMENT S.4 row 16: ``auto_patch_v2/law/emit.toml``
    ``[road_profile]``), read through ``O4_Cfg_Vars``' single reader so
    the core and v2 hold ONE definition, never two literals.
    """
    import O4_Cfg_Vars as CFG
    return CFG.road_neighbourhood_law()


def road_class_cap(way_class, class_caps, default_cap):
    """The per-class cap of one OSM way (S.3).  An unknown or untagged
    class takes ``default_cap`` — ``road_grade_limit``, today's
    behaviour, counted loudly by the caller."""
    if way_class:
        v = (class_caps or {}).get(str(way_class))
        if v is not None:
            return float(v)
    return float(default_cap)


def road_inside_cap(way_class, cap, cap_ceiling, public_classes,
                    terrain_cap=None):
    """The IN-BAND cap of one OSM way (owner RULINGS 2026-10-22h, #1254):
    a PUBLIC road (``way_class`` in ``public_classes``, the law table's
    ``[road_profile] public_classes``) follows the real terrain where it is
    steeper than the road cap, so its in-band segments take ``cap_ceiling``
    — the clamp is then the terrain itself wherever the terrain is a road.

    THE ROAD ON STEEP GROUND (owner RULINGS 2026-11-17, #2122: "Raise our
    road grade limit to 20%"): every other ROAD (a ``highway`` class:
    ``service``, ``track`` ...) takes ``terrain_cap`` (``tables.
    road_terrain_cap``), so it follows its terrain up to that grade and
    no further; on ground under ``cap`` the clamp is the terrain either
    way, so nothing there changes.  A railway (``railway:<value>``) or an
    untagged way keeps ``cap``, the patch's ``road_grade_limit``, as does
    every road when ``terrain_cap`` is not given.  ONE reading, called by
    the core (:func:`clamp_road_network`) and by v2
    (``auto_patch_v2/airport/road_profile.core_profiles``)."""
    if way_class and str(way_class) in (public_classes or ()):
        return max(float(cap), float(cap_ceiling))
    if terrain_cap is not None and way_class \
            and not str(way_class).startswith("railway:"):
        return max(float(cap), float(terrain_cap))
    return float(cap)


#: Bisection halvings used to find the yielded cap (spec §2-SUPPLEMENT
#: S.3).  24 over a ≤ 0.24 span resolves the cap to ~1e-8.
_YIELD_HALVINGS = 24


def _runs_of(mask):
    """``[(i0, i1)]`` — the maximal contiguous True runs of ``mask``,
    inclusive indices."""
    out = []
    n = len(mask)
    i = 0
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and mask[j + 1]:
            j += 1
        out.append((i, j))
        i = j + 1
    return out


def _arclength_distance_to_mask(s, mask):
    """Distance ALONG THE WAY from each station to the nearest station
    where ``mask`` holds (``inf`` when the mask is empty) — two sweeps."""
    n = len(s)
    inf = numpy.inf
    fwd = numpy.full(n, inf)
    best = -inf
    for i in range(n):
        if mask[i]:
            best = s[i]
        if best > -inf:
            fwd[i] = s[i] - best
    bwd = numpy.full(n, inf)
    best = inf
    for i in range(n - 1, -1, -1):
        if mask[i]:
            best = s[i]
        if best < inf:
            bwd[i] = best - s[i]
    return numpy.minimum(fwd, bwd)


def _solve_run(s_r, z_r, band_r, p_idx, p_val, cap_class, cap_inside,
               cap_ceiling, budget_m, rate=None, lead=None, tail=None,
               pin_ceiling=None, window=False):
    """ONE RUN (or one DEM-wrong window: a run with no band), solved alone:
    ``(profile, pin report or None, run record)``.

    The cap: the class cap where its profile stands within ``budget_m`` of
    the DEM at the judged stations (out of band, unpinned); else the
    smallest cap up to ``cap_ceiling`` that does (THE YIELD, S.3); else --
    OWNER RULINGS 2026-11-18e, replacing "follow the terrain at the
    ceiling" -- ``need`` is the move the ceiling itself cannot avoid and
    the cap is the gentlest whose worst move is within ``need + budget_m``
    with every pin held (``at_ceiling``, ``need_m``).  ``cap_ceiling`` is
    the way's STEEP CAP (``O4_Road_Grade.steep_limits``: 20 % a road,
    1.25 % a railway); a class cap above it takes it.  A deck or join pin
    the steep cap cannot reach takes the gentlest cap up to
    ``pin_ceiling`` that does (``pins_over_steep_cap``): the structure's
    level is fixed, the road reaches it.

    ``rate`` -- THE VERTICAL CURVE (11-18e), :func:`O4_Road_Grade.
    hold_curve`; ``curve`` = ``"held"``, or ``"infeasible"`` where no
    curved profile exists and the capped one stands.  The curve is laid
    ONLY where the grading changed the road: in a DEM-wrong ``window`` and
    on a run the steep cap YIELDED; every other run keeps the class-cap
    profile it had before the curve (lane lroads2: a curve on an ordinary
    run moved certified KEGE's roads up to 2.94 m).
    """
    n_r = len(s_r)
    pinned_mask = numpy.zeros(n_r, dtype=bool)
    for k in p_idx:
        pinned_mask[int(k)] = True
    judged = (~band_r) & (~pinned_mask)
    inside_seg = band_r[:-1] & band_r[1:]

    def _caps(c):
        return numpy.where(inside_seg, cap_inside, c)

    def _solve(c):
        if p_idx:
            return cap_lipschitz_profile(s_r, z_r, _caps(c), p_idx, p_val)
        return cap_lipschitz_profile(s_r, z_r, _caps(c)), None

    # 11-18e "with feasible pins": where some cap up to the pin ceiling
    # holds every pin, a cap that cannot is no answer -- its move reads
    # infinite.  Where none can, the run is §6's refusal at every cap and
    # reads as it always did (the unpinned profile's move).
    top_cap = max(cap_ceiling, float(pin_ceiling or cap_ceiling))
    strict = bool(p_idx) and not (_solve(top_cap)[1] or {}).get("refused")

    def _dev(c):
        prof, rep_ = _solve(c)
        if strict and rep_ is not None and rep_.get("refused"):
            return numpy.inf
        if not judged.any():
            return 0.0
        return float(numpy.abs(prof[judged] - z_r[judged]).max())

    def _gentlest(lo, hi, target):
        for _ in range(_YIELD_HALVINGS):
            mid = 0.5 * (lo + hi)
            if _dev(mid) <= target:
                hi = mid
            else:
                lo = mid
        return hi

    lo = min(cap_class, cap_ceiling)
    yielded = False
    at_ceiling = False
    over = False
    need = None
    cap_eff = lo
    if _dev(lo) > budget_m:
        yielded = True
        top = _dev(cap_ceiling)
        if not numpy.isfinite(top):
            at_ceiling = True
            cap_eff = cap_ceiling
            if top_cap > cap_ceiling:
                over = True
                cap_eff = _gentlest(cap_ceiling, top_cap,
                                    numpy.finfo(float).max)
        elif top > budget_m:
            at_ceiling = True
            need = top
            cap_eff = _gentlest(lo, cap_ceiling, need + budget_m)
        else:
            cap_eff = _gentlest(lo, cap_ceiling, budget_m)
    prof, rep = _solve(cap_eff)
    curve = None
    if rate is not None and n_r >= 2 and (window or yielded) \
            and not (rep or {}).get("refused"):
        allow = max(_max_offset(prof, z_r, judged),
                    (need if need is not None else 0.0) + budget_m)
        prof, cap_eff, curve = ROADGRADE.hold_curve(
            s_r, prof, z_r, judged, _caps, cap_eff,
            max(cap_ceiling, cap_eff), rate, p_idx, p_val, lead, tail, allow)
    record = {
        "cap_eff": round(float(cap_eff), 6),
        "yielded": bool(yielded),
        "at_ceiling": bool(at_ceiling),
        "max_offset_m": round(_max_offset(prof, z_r, judged), 4),
    }
    if need is not None:
        record["need_m"] = round(float(need), 4)
    if over:
        record["pins_over_steep_cap"] = True
    if curve is not None:
        record["curve"] = curve
    return prof, rep, record


def _window_frame(i0, i1, n, s, z, out, ours, trig):
    """A DEM-wrong window ``[i0, i1]``'s solve frame: ``(j0, j1, pins,
    lead, tail)`` -- the window grows by the adjacent run station, pinned
    at the run's value; any other extremity is pinned to the DEM unless it
    is the way's own end on a trigger segment (free)."""
    j0, j1 = i0, i1
    pins = []
    if i0 > 0 and ours[i0 - 1]:
        j0 = i0 - 1
        pins.append((0, float(out[j0])))
    elif not (i0 == 0 and trig[0]):
        pins.append((0, float(z[i0])))
    if i1 < n - 1 and ours[i1 + 1]:
        j1 = i1 + 1
        pins.append((j1 - j0, float(out[j1])))
    elif not (i1 == n - 1 and trig[-1]):
        pins.append((j1 - j0, float(z[i1])))
    lead = ((float(s[j0] - s[j0 - 1]), float(out[j0 - 1]))
            if j0 > 0 and pins and pins[0][0] == 0 else None)
    tail = ((float(s[j1 + 1] - s[j1]), float(out[j1 + 1]))
            if j1 < n - 1 and pins and pins[-1][0] == j1 - j0 else None)
    return j0, j1, pins, lead, tail


def _solve_window(i0, i1, s, z, out, ours, trig, cap_class, cap_inside,
                  cap_ceiling, budget_m, rate):
    """One DEM-wrong window solved alone: ``(slice, profile, pin report,
    record)``, or ``None`` when it spans no segment."""
    j0, j1, pins, lead, tail = _window_frame(i0, i1, len(z), s, z, out, ours,
                                             trig)
    if j1 - j0 < 1:
        return None
    sl = slice(j0, j1 + 1)
    prof, rep, record = _solve_run(
        s[sl] - s[j0], z[sl], numpy.zeros(j1 - j0 + 1, dtype=bool),
        [k for k, _v in pins], [v for _k, v in pins], cap_class, cap_inside,
        cap_ceiling, budget_m, rate, lead, tail, window=True)
    return sl, prof, rep, record


def _grown(i0, i1, s, taken, runout_m):
    """``[i0, i1]`` grown by ``runout_m`` of arclength each way over
    stations no run or window holds."""
    g0, g1 = i0, i1
    while g0 > 0 and not taken[g0 - 1] and s[i0] - s[g0 - 1] <= runout_m:
        g0 -= 1
    while g1 < len(s) - 1 and not taken[g1 + 1] \
            and s[g1 + 1] - s[i1] <= runout_m:
        g1 += 1
    return g0, g1


def neighbourhood_road_profile(stations_s, values, in_band, cap_class, *,
                               cap_inside, runout_m, budget_m, cap_ceiling,
                               pin_idx=None, pin_val=None, in_area=None,
                               grade_change_per_m=None, pin_ceiling=None):
    """THE CLAMP, SCOPED TO THE PATCH NEIGHBOURHOOD (owner RULINGS
    2026-09-18n; spec ``linear-transport-redesign-spec.md``
    §2-SUPPLEMENT S.1–S.3) AND TO THE DEM-WRONG WINDOWS (RULINGS
    2026-11-18e).

    ``in_band`` is the per-station mask of "inside the patch band"
    (``patches_area ∪ road bridge decks`` buffered by ``lane_width + 2``
    — the caller does the geometry; this function is pure numpy so v2
    and a twin call it directly).

    * A way with NO in-band station and no window is TERRAIN: the DEM is
      returned identically and the caller must not station it in the
      answering index — outside the neighbourhood the road pipeline is
      upstream's, value for value (18n: "normal engine road processing").
    * Otherwise each maximal RUN — every station within ``runout_m`` of
      ARCLENGTH along the way from an in-band station — is solved
      independently (:func:`_solve_run`) under a PER-SEGMENT cap, PINNED
      TO THE DEM at each run extremity that is outside the band, so the
      run re-meets terrain EXACTLY, by construction.
    * Segment caps: both ends in band → ``cap_inside`` (the patch's law,
      ``road_grade_limit`` — inside the patch v2 owns the earthwork);
      otherwise the way's class cap, AFTER THE YIELD, never above
      ``cap_ceiling`` — the way's STEEP CAP (11-18e: 20 % a road, 1.25 % a
      railway).  Where even the steep cap cannot hold the budget the run
      takes the gentlest cap within ``budget_m`` of the move the steep cap
      needs (``at_ceiling``; it no longer follows the terrain at 30 %).
    * ``in_area`` (11-18e, "the ones near the airport we are grading"): the
      stations in the airport area.  A segment there whose DEM grade
      exceeds ``cap_ceiling`` is a TRIGGER; the stations within
      ``runout_m`` of it outside every run form a DEM-WRONG WINDOW
      (:func:`O4_Road_Grade.steep_windows`), solved alone like a run with
      no band and recorded in ``runs`` with ``kind`` ``"dem_wrong"``.  A
      window the steep cap cannot pin keeps the DEM (``dem_kept``).
    * ``grade_change_per_m`` — THE VERTICAL CURVE (11-18e) in every
      DEM-wrong window and on every YIELDED run, never an ordinary one.
      ``pin_ceiling`` — the steepest cap a run takes to reach a deck or
      join pin the steep cap cannot (the law's ``cap_ceiling``).
    * Stations outside every run and window take ``dem`` identically.

    Returns ``(altitudes, report)`` with ``report`` =
    ``{"scope": "neighbourhood"|"dem_wrong"|"terrain", "runs": [...],
    "dem_kept": [...]}`` plus the deck-pin keys of
    :func:`cap_lipschitz_profile` when pins were offered.
    """
    s = numpy.asarray(stations_s, dtype=numpy.float64).ravel()
    z = numpy.asarray(values, dtype=numpy.float64).ravel()
    band = numpy.asarray(in_band, dtype=bool).ravel()
    out = z.copy()
    report = {"scope": "terrain", "runs": []}
    _pins = list(zip(list(pin_idx or ()), list(pin_val or ())))
    area = (numpy.asarray(in_area, dtype=bool).ravel()
            if in_area is not None else None)
    if area is not None and len(area) != len(z):
        area = None
    if len(z) < 2 or len(band) != len(z) or not (
            band.any() or (area is not None and area.any())):
        if _pins:
            report.update({"pins": 0, "refused": False})
        return out, report
    ours = (_arclength_distance_to_mask(s, band) <= float(runout_m)
            if band.any() else numpy.zeros(len(z), dtype=bool))
    if band.any():
        report["scope"] = "neighbourhood"
    cap_inside = float(cap_inside)
    cap_class = float(cap_class)
    cap_ceiling = float(cap_ceiling)
    budget_m = float(budget_m)
    rate = (float(grade_change_per_m) if grade_change_per_m is not None
            else None)
    pin_tot = 0
    refused_any = False
    worst_infeas = 0.0
    pin_move = 0.0
    n = len(z)
    for (i0, i1) in _runs_of(ours):
        if i1 - i0 < 1:
            continue
        sl = slice(i0, i1 + 1)
        s_r = s[sl] - s[i0]
        z_r = z[sl]
        band_r = band[sl]
        n_r = len(s_r)
        # THE RUN'S PINS: the DEM at each extremity that is outside the
        # band, plus every deck pin that falls inside the run (a deck is
        # in the band, so its stations always are).
        p_idx, p_val = [], []
        for k in (0, n_r - 1):
            if not band_r[k]:
                p_idx.append(k)
                p_val.append(float(z_r[k]))
        for (gi, gv) in _pins:
            gi = int(gi)
            if i0 <= gi <= i1:
                p_idx.append(gi - i0)
                p_val.append(float(gv))
                pin_tot += 1
        lead = ((float(s[i0] - s[i0 - 1]), float(z[i0 - 1]))
                if i0 > 0 and not band_r[0] else None)
        tail = ((float(s[i1 + 1] - s[i1]), float(z[i1 + 1]))
                if i1 < n - 1 and not band_r[-1] else None)
        prof, rep, record = _solve_run(
            s_r, z_r, band_r, p_idx, p_val, cap_class, cap_inside,
            cap_ceiling, budget_m, rate, lead, tail, pin_ceiling)
        if rep is not None:
            refused_any = refused_any or bool(rep.get("refused"))
            worst_infeas = max(worst_infeas,
                               float(rep.get("worst_infeasibility_m", 0.0)))
            pin_move = max(pin_move, float(rep.get("max_pin_move_m", 0.0)))
        out[sl] = prof
        report["runs"].append(dict({"i0": int(i0), "i1": int(i1)}, **record))
    if area is not None:
        wins, trig = ROADGRADE.steep_windows(s, z, area, ours, cap_ceiling,
                                             runout_m)
        kept = []
        taken = ours.copy()
        for (a, b) in wins:
            taken[a:b + 1] = True
        for (i0, i1) in wins:
            solved = _solve_window(i0, i1, s, z, out, ours, trig, cap_class,
                                   cap_inside, cap_ceiling, budget_m, rate)
            if solved is None:
                continue
            if solved[3].get("curve") == "free_ends":
                # the curve had no room to meet the ground: the window grows
                # by ``runout_m`` over free DEM stations, once
                g0, g1 = _grown(i0, i1, s, taken, runout_m)
                if (g0, g1) != (i0, i1):
                    grown = _solve_window(g0, g1, s, z, out, ours, trig,
                                          cap_class, cap_inside, cap_ceiling,
                                          budget_m, rate)
                    if grown is not None and grown[3].get("curve") in (
                            "held", None) and not (grown[2] or {}).get(
                                "refused"):
                        taken[g0:g1 + 1] = True
                        i0, i1, solved = g0, g1, grown
            sl, prof, rep, record = solved
            if (rep or {}).get("refused") or record.get("curve") == \
                    "infeasible":
                kept.append({"i0": int(i0), "i1": int(i1),
                             "reason": "pins" if (rep or {}).get("refused")
                             else "curve"})
                continue
            out[sl] = prof
            report["runs"].append(dict({"i0": int(i0), "i1": int(i1),
                                        "kind": "dem_wrong"}, **record))
        report["dem_kept"] = kept
        if report["scope"] == "terrain" and report["runs"]:
            report["scope"] = "dem_wrong"
    if _pins:
        report.update({
            "pins": int(pin_tot),
            "refused": bool(refused_any),
            "worst_infeasibility_m": round(worst_infeas, 4),
            "max_pin_move_m": round(pin_move, 4),
        })
    return out, report


def _max_offset(prof, z_r, judged):
    if not judged.any():
        return 0.0
    return float(numpy.abs(prof[judged] - z_r[judged]).max())


def way_arclengths(way):
    """Cumulative arclength (metres) along a tile-relative way.

    The SAME metric ``refine_way`` measures its own spacing with
    (``scalx``-scaled degrees × ``GEO.lat_to_m``) — one length
    convention for the clamp's stations and the sampling that made
    them, never two.
    """
    pts = numpy.asarray(way, dtype=numpy.float64)
    if len(pts) < 2:
        return numpy.zeros(len(pts))
    d = numpy.diff(pts, axis=0) * numpy.array([[scalx, 1.0]])
    seg = numpy.sqrt((d ** 2).sum(axis=1)) * GEO.lat_to_m
    return numpy.concatenate(([0.0], numpy.cumsum(seg)))


class Levelled_Roads:
    """The clamped centerline stations of a tile's banked road network.

    ONE WAY IS ONE PROFILE (census #111 option i, and the trap it names).
    The clamp runs PER WAY on the CENTERLINE — never on the merged
    buffered ring, whose vertex order walks up one side of a road and
    back down the other and then jumps to an unrelated road: a profile
    law run in that order would fuse two roads that merely share a ring,
    and would read a road's two kerbs as a 4 m-long climb.  Ways are held
    in separate profiles here and are never concatenated; the KD-tree
    below is only an ANSWERING index (nearest station), never a chain.

    ``answer`` is what ``include_roads``' ``alt_vec_shift`` calls: the
    nearest clamped station within ``radius_m`` wins, and beyond it the
    shifted DEM answers unchanged, so ground the clamp never stationed
    is never invented.
    """

    def __init__(self, cap, lane_width, station_m=DEFAULT_ROAD_STATION_M,
                 materiality_m=0.01, runout_m=None, budget_m=None,
                 cap_ceiling=None, class_caps=None):
        self.cap = float(cap)
        #: THE NEIGHBOURHOOD LAW (spec §2-SUPPLEMENT S.1–S.3), carried so
        #: the sidecar can publish the frame every run was solved under.
        self.runout_m = runout_m
        self.budget_m = budget_m
        self.cap_ceiling = cap_ceiling
        self.class_caps = dict(class_caps or {})
        self.lane_width = float(lane_width)
        self.station_m = float(station_m)
        self.materiality_m = float(materiality_m)
        self.radius_m = 2.0 * float(lane_width)
        self.ways = []
        self._tree = None
        self._alts = numpy.zeros(0)
        self._pts = numpy.zeros((0, 2))
        self._prev_p = numpy.zeros((0, 2))
        self._next_p = numpy.zeros((0, 2))
        self._prev_z = numpy.zeros(0)
        self._next_z = numpy.zeros(0)
        #: ``{way index: pin report}`` — the ROAD BRIDGE DECK pins this
        #: clamp answered (redesign spec §4) and, where the corridor
        #: inverted, §6's refusal.  Published in the sidecar so a reader
        #: can re-derive the refusal without the build log (30c §6).
        self.deck_pins = {}
        #: ``{way index: [join record]}`` — OWNER RULINGS 2026-09-27a (10):
        #: the §37 (9) joins where the PATCH released its pin and the ribbon
        #: YIELDS to the patch's level (sidecar ``road_join_yield``).  Each
        #: record names the pinned station, the level, the terrain under it
        #: and ``excess_m`` — how far past ``budget_m`` the ribbon stands
        #: there.  Reported, never silent.
        self.join_pins = {}
        #: ``{way index: [window]}`` — OWNER RULINGS 2026-11-18e: the
        #: DEM-wrong windows the steep cap could not solve, which keep the
        #: DEM (counted loudly by the caller, published in the sidecar).
        self.dem_kept = {}

    def note_deck_pins(self, way_index, report):
        self.deck_pins[int(way_index)] = dict(report)

    def deck_pin_summary(self):
        """``(n_ways_pinned, n_pins, n_refused, worst_infeasibility_m)``."""
        n_pins = sum(int(r.get("pins", 0)) for r in self.deck_pins.values())
        refused = [r for r in self.deck_pins.values() if r.get("refused")]
        worst = max((float(r.get("worst_infeasibility_m", 0.0))
                     for r in self.deck_pins.values()), default=0.0)
        return len(self.deck_pins), n_pins, len(refused), round(worst, 4)

    def add_way(self, points, dem_alt, clamped_alt, s_m, scope="neighbourhood",
                runs=(), way_class=None, layer_way_id=None, cap_class=None):
        """One way's profile.

        ``scope`` — ``"neighbourhood"`` (the way enters the patch band:
        its RUN stations answer) or ``"terrain"`` (upstream's road, the
        DEM verbatim, NO answering station: ``alt_vec_shift`` falls
        through to the shifted DEM, which is upstream's own value).
        ``runs`` are the solved runs of :func:`neighbourhood_road_profile`.
        """
        alt = numpy.asarray(clamped_alt, dtype=numpy.float64)
        answers = numpy.zeros(len(alt), dtype=bool)
        for r in runs:
            answers[int(r["i0"]):int(r["i1"]) + 1] = True
        self.ways.append({
            "points": numpy.asarray(points, dtype=numpy.float64),
            "dem": numpy.asarray(dem_alt, dtype=numpy.float64),
            "alt": alt,
            "s_m": numpy.asarray(s_m, dtype=numpy.float64),
            "scope": str(scope),
            "runs": [dict(r) for r in runs],
            "answers": answers,
            "class": way_class,
            "layer_way_id": layer_way_id,
            "cap_class": cap_class,
        })

    @property
    def station_count(self):
        return int(sum(len(w["alt"]) for w in self.ways))

    def finalize(self):
        """Build the nearest-station index (cKDTree, one per tile).

        ONLY THE ANSWERING STATIONS ENTER IT (spec §2-SUPPLEMENT S.1 (3)
        / row 3): a station outside every run — every station of a
        terrain-scope way — is NOT in the tree, so ``alt_vec_shift``
        falls through to the shifted DEM there, which is upstream's own
        value.  (TFFJ: ~600 stations indexed, not 60,594.)
        """
        from scipy.spatial import cKDTree

        pts, alts, prev_z, next_z, prev_p, next_p = [], [], [], [], [], []
        for w in self.ways:
            m = w["answers"]
            if not len(m) or not m.any():
                continue
            k = numpy.nonzero(m)[0]
            p = w["points"]
            z = w["alt"]
            pts.append(p[k])
            alts.append(z[k])
            # The two neighbours each answering station interpolates
            # towards (S.2 (c)); a run extremity repeats itself, which
            # makes the projection onto that side degenerate and never
            # chosen over the real neighbour.
            kp = numpy.maximum(k - 1, 0)
            kn = numpy.minimum(k + 1, len(z) - 1)
            prev_p.append(p[kp]); next_p.append(p[kn])
            prev_z.append(z[kp]); next_z.append(z[kn])
        if not pts:
            self._tree = None
            self._alts = numpy.zeros(0)
            return self
        self._alts = numpy.concatenate(alts)
        self._prev_z = numpy.concatenate(prev_z)
        self._next_z = numpy.concatenate(next_z)
        scale = numpy.array([[scalx, 1.0]])
        self._pts = numpy.concatenate(pts) * scale
        self._prev_p = numpy.concatenate(prev_p) * scale
        self._next_p = numpy.concatenate(next_p) * scale
        # The tree lives in the scalx-scaled degree frame, where a
        # distance is degrees of LATITUDE — the frame every metre
        # constant in this module converts into via GEO.m_to_lat.
        self._tree = cKDTree(self._pts)
        return self

    @staticmethod
    def _project(q, a, b, za, zb):
        """``(value, distance²)`` of ``q``'s projection on segment
        ``a→b`` with endpoint values ``za``/``zb`` (clamped to the
        segment).  A degenerate segment answers ``za`` at ``|q − a|``."""
        d = b - a
        L2 = (d * d).sum(axis=1)
        t = numpy.zeros(len(q))
        ok = L2 > 0
        t[ok] = numpy.clip(((q[ok] - a[ok]) * d[ok]).sum(axis=1) / L2[ok],
                           0.0, 1.0)
        foot = a + d * t[:, None]
        r = q - foot
        return za + (zb - za) * t, (r * r).sum(axis=1)

    def answer(self, query_points, dem_alt):
        """Clamped altitude at ``query_points``, DEM beyond the radius.

        THE VALUE IS INTERPOLATED AT THE PROJECTION, not snapped to the
        nearest station (spec §2-SUPPLEMENT S.2 (c)): the nearest
        station's two segments are projected onto and the closer one
        answers.  At ≤ 20 m stations a snapped value hid up to one
        station of grade — ≤ 1.6 m at the 8 % cap, ≤ 4 m at a 20 %
        class cap.
        """
        out = numpy.array(dem_alt, dtype=numpy.float64, copy=True)
        if self._tree is None or not len(out):
            return out
        q = numpy.asarray(query_points, dtype=numpy.float64)
        q = q * numpy.array([[scalx, 1.0]])
        dist, idx = self._tree.query(
            q, distance_upper_bound=self.radius_m * GEO.m_to_lat
        )
        hit = numpy.isfinite(dist)
        if not hit.any():
            return out
        j = idx[hit]
        qh = q[hit]
        cur = self._pts[j]
        zc = self._alts[j]
        za, da = self._project(qh, self._prev_p[j], cur, self._prev_z[j], zc)
        zb, db = self._project(qh, cur, self._next_p[j], zc, self._next_z[j])
        out[hit] = numpy.where(da <= db, za, zb)
        return out

    def summary(self):
        """Population + intervention counts (the measurability read)."""
        n_st = 0
        n_moved = 0
        lift = 0.0
        cut = 0.0
        for w in self.ways:
            delta = w["alt"] - w["dem"]
            n_st += len(delta)
            n_moved += int((numpy.abs(delta) > self.materiality_m).sum())
            if len(delta):
                lift = max(lift, float(delta.max()))
                cut = max(cut, float((-delta).max()))
        n_dw, n_dp, n_ref, worst = self.deck_pin_summary()
        nb = [w for w in self.ways if w.get("scope") == "neighbourhood"]
        runs = [r for w in nb for r in w.get("runs", ())]
        return {
            "ways": len(self.ways),
            "stations": n_st,
            "clamped_stations": n_moved,
            "max_lift_m": round(max(lift, 0.0), 4),
            "max_cut_m": round(max(cut, 0.0), 4),
            "neighbourhood_ways": len(nb),
            "runs": len(runs),
            "yielded_runs": sum(1 for r in runs if r.get("yielded")),
            "ceiling_runs": sum(1 for r in runs if r.get("at_ceiling")),
            "deck_pinned_ways": n_dw,
            "deck_pinned_stations": n_dp,
            "deck_pins_refused": n_ref,
            "deck_pin_worst_infeasibility_m": worst,
            "join_pinned_stations": sum(len(v) for v in self.join_pins.values()),
            **self._dem_wrong_summary(),
            "join_pin_worst_excess_m": round(max(
                (r["excess_m"] for v in self.join_pins.values() for r in v),
                default=0.0), 4),
        }

    def _dem_wrong_summary(self):
        """11-18e: the DEM-wrong windows solved (road / rail), their
        length and worst move, and the windows kept on the DEM."""
        n = {"road": 0, "rail": 0}
        km = {"road": 0.0, "rail": 0.0}
        worst = 0.0
        for w in self.ways:
            kind = "rail" if ROADGRADE.is_rail(w.get("class")) else "road"
            s = w["s_m"]
            for r in w.get("runs", ()):
                if r.get("kind") != "dem_wrong":
                    continue
                n[kind] += 1
                km[kind] += float(s[int(r["i1"])] - s[int(r["i0"])]) / 1000.0
                worst = max(worst, float(r.get("max_offset_m", 0.0)))
        kept = [r for v in self.dem_kept.values() for r in v]
        return {
            "dem_wrong_windows": n["road"],
            "dem_wrong_km": round(km["road"], 3),
            "dem_wrong_rail_windows": n["rail"],
            "dem_wrong_rail_km": round(km["rail"], 3),
            "dem_wrong_max_move_m": round(worst, 4),
            "dem_kept_windows": len(kept),
        }

    def sidecar(self, lat, lon):
        """The ``o4_levelled_roads.json`` payload (absolute lat/lon).

        Parallel arrays per way, not a dict per station: the tile-wide
        banked network runs to 10^5 stations and a station object each
        would make the instrument's own input the build's biggest file.

        PRECISION IS A LAW QUESTION HERE, NOT A FILE-SIZE ONE (Batch-2
        residual fix).  The instrument reads a GRADE — ``Δz / Δs``
        between consecutive stations — and ``refine_way`` KEEPS every
        original OSM vertex, so consecutive stations are often decimetres
        apart, not the 20 m the spacing bound suggests.  At the 3 dp this
        wrote first, a 1 mm quantum over a 1.16 m step is 0.086 % of
        manufactured grade: MEASURED on the Batch-1 LEMD sidecar, 11,267
        of 355,018 steps read OVER the 8 % cap (worst 8.103 %) purely
        from the rounding, against a clamp whose output is cap-Lipschitz
        by construction.  An instrument that reports the law broken where
        the code holds it is the blindness class this sidecar exists to
        close, so the stations, the terrain and the value carry 6 dp —
        micrometres, ~4 % more bytes, and a manufactured grade below
        1e-4 pp at every spacing this network contains.
        """
        ways = []
        for i, w in enumerate(self.ways):
            delta = w["alt"] - w["dem"]
            ways.append({
                "index": i,
                "layer_way_id": w.get("layer_way_id"),
                "class": w.get("class"),
                "scope": w.get("scope", "neighbourhood"),
                "cap_class": w.get("cap_class"),
                "runs": list(w.get("runs", ())),
                "deck_pins": self.deck_pins.get(i),
                "join_pins": self.join_pins.get(i),
                "stations": len(w["alt"]),
                "length_m": round(float(w["s_m"][-1]) if len(w["s_m"])
                                  else 0.0, 2),
                "clamped_stations": int(
                    (numpy.abs(delta) > self.materiality_m).sum()),
                "max_lift_m": round(float(delta.max()) if len(delta)
                                    else 0.0, 4),
                "max_cut_m": round(float((-delta).max()) if len(delta)
                                   else 0.0, 4),
                "lat": [round(float(lat + p[1]), 7) for p in w["points"]],
                "lon": [round(float(lon + p[0]), 7) for p in w["points"]],
                "s_m": [round(float(v), 6) for v in w["s_m"]],
                "dem_alt": [round(float(v), 6) for v in w["dem"]],
                "alt": [round(float(v), 6) for v in w["alt"]],
            })
            if i in self.dem_kept:
                ways[-1]["dem_kept"] = self.dem_kept[i]
            if "bank_run" in w:
                # THE SIDE BANKS (RULINGS 2026-11-18d, ``O4_Road_Bank``):
                # per station, [left, right] run per rise and foot distance.
                ways[-1]["bank_run"] = [[round(float(v), 3) for v in side]
                                        for side in w["bank_run"]]
                ways[-1]["bank_foot_m"] = [[round(float(v), 2) for v in side]
                                           for side in w["bank_foot_m"]]
        return {
            "version": 2,
            "producer": "O4_Vector_Map.include_roads",
            "lat": int(lat),
            "lon": int(lon),
            # ``grade_cap`` STAYS (= ``cap_inside``): every v1 reader
            # keeps reading it.  The neighbourhood frame is published
            # beside it (spec §2-SUPPLEMENT S.4 row 8).
            "grade_cap": self.cap,
            "cap_inside": self.cap,
            "runout_m": self.runout_m,
            "budget_m": self.budget_m,
            "cap_ceiling": self.cap_ceiling,
            "class_caps": dict(self.class_caps),
            "station_max_m": self.station_m,
            "lane_width_m": self.lane_width,
            "answer_radius_m": self.radius_m,
            "materiality_m": self.materiality_m,
            "summary": self.summary(),
            "ways": ways,
        }


def _stations_in(stations, gbounds, area, area_bounds, _Pt):
    """Per-station mask of ``stations`` inside the prepared ``area``
    (bbox-prefiltered; all False without one)."""
    mask = numpy.zeros(len(stations), dtype=bool)
    if area is None:
        return mask
    ax0, ay0, ax1, ay1 = area_bounds
    gx0, gy0, gx1, gy1 = gbounds
    if gx1 < ax0 or gx0 > ax1 or gy1 < ay0 or gy0 > ay1:
        return mask
    for k, (px, py) in enumerate(stations):
        if ax0 <= px <= ax1 and ay0 <= py <= ay1 \
                and area.covers(_Pt(float(px), float(py))):
            mask[k] = True
    return mask


def clamp_road_network(road_network, alt_vec, cap, lane_width,
                       station_m=DEFAULT_ROAD_STATION_M, deck_pins=None,
                       coverage=None, way_classes=None, way_ids=None,
                       runout_m=None,
                       budget_m=None, cap_ceiling=None, class_caps=None,
                       join_pins=None, public_classes=None,
                       terrain_cap=None, steep_area=None, law=None):
    """Clamp every way of a banked-road MultiLineString, INDEPENDENTLY.

    THE ONE SITE THAT DECIDES WHO IS CLAMPED (owner RULINGS 2026-09-18n;
    spec §2-SUPPLEMENT S.1, consumer census row 1).  Nothing else does.

    ``alt_vec`` is the tile DEM sampler (an ``(n, 2)`` tile-relative
    array in, ``n`` altitudes out) — the SAME surface ``alt_vec_shift``
    answers from, so a station and the ring vertex that reads it stand
    on one DEM.  Returns a finalized :class:`Levelled_Roads`.

    ``coverage`` — THE BAND: ``patches_area ∪ road bridge decks``
    buffered by ``lane_width + 2``, in the tile-relative frame.  A way
    with at least one station in it is OURS and gets the neighbourhood
    profile; every other way is TERRAIN (the DEM verbatim, no answering
    station, so the ribbon takes upstream's own shifted DEM).  An EMPTY
    band therefore clamps nothing — "no patch was built" is "pure
    upstream".  ``None`` means NO BAND WAS SUPPLIED: the legacy
    unscoped tile-wide clamp at the scalar ``cap``, which is what the
    existing twins and ``road_transition`` state; the production caller
    (``include_roads``) always supplies one.

    ``way_classes`` / ``way_ids`` — the OSM class (``highway`` value,
    else ``railway:<value>``) and the source layer's way id per geom,
    parallel to ``geoms``; ``None`` or a short list means the default cap
    for every way and no published id.

    ``deck_pins`` — ``[(polygon, level_m, way_id)]``, the ROAD BRIDGE
    DECKS auto_patch confirmed this build (redesign spec §4).  A station
    inside a deck's footprint is PINNED at that deck's level, so the
    approaches on either side reach it at the cap instead of draping to
    terrain and stepping at the abutment.  The polygons are tile-relative
    ``(lon-offset, lat-offset)``, the frame the stations are already in.

    ``public_classes`` — OWNER RULINGS 2026-10-22h: the classes whose
    in-band segments follow the terrain (:func:`road_inside_cap`); ``None``
    reads the law table.

    ``join_pins`` — ``[(x, y, level_m)]`` in the same frame: OWNER RULINGS
    2026-09-27a (10), THE RIBBON YIELDS.  Where auto_patch released a §37
    (9) coverage-edge join pin (the 5 % pavement ceiling from its apron
    could not reach the ribbon's level), the ribbon takes the PATCH's
    level: the nearest station of an in-band way within ``2 × lane_width``
    of the join is PINNED there.  A pinned station is never judged against
    ``budget_m`` (S.3), so the budget yields at the join and nowhere else;
    the excess over the budget is recorded per station
    (``Levelled_Roads.join_pins``).

    ``steep_area`` — OWNER RULINGS 2026-11-18e: the AIRPORT AREA (the
    elevation-inset boxes the airport-area roads are fetched in), in the
    same frame.  Every way of every class with a station in it is searched
    for DEM-wrong windows (:func:`neighbourhood_road_profile`'s
    ``in_area``); ``None`` searches none.  ``law`` — the law table
    (:func:`road_neighbourhood_law`) for the steep caps and vertical
    curves; read when ``None``.
    """
    if law is None:
        law = road_neighbourhood_law()
    if runout_m is None or budget_m is None or cap_ceiling is None \
            or class_caps is None or public_classes is None \
            or terrain_cap is None:
        law = road_neighbourhood_law()
        runout_m = law["runout_m"] if runout_m is None else runout_m
        budget_m = law["budget_m"] if budget_m is None else budget_m
        cap_ceiling = law["cap_ceiling"] if cap_ceiling is None \
            else cap_ceiling
        class_caps = law["class_caps"] if class_caps is None else class_caps
        public_classes = law["public_classes"] if public_classes is None \
            else public_classes
        terrain_cap = law["terrain_cap"] if terrain_cap is None \
            else terrain_cap
    out = Levelled_Roads(cap, lane_width, station_m, runout_m=runout_m,
                         budget_m=budget_m, cap_ceiling=cap_ceiling,
                         class_caps=class_caps)
    geoms = getattr(road_network, "geoms", None)
    if geoms is None:
        geoms = [road_network] if road_network is not None else []
    geoms = list(geoms)
    classes = list(way_classes or ())
    if classes and len(classes) != len(geoms):          # pragma: no cover
        classes = []
    ids = list(way_ids or ())
    if ids and len(ids) != len(geoms):                  # pragma: no cover
        ids = []
    from shapely.geometry import Point as _Pt
    from shapely.prepared import prep as _prep
    decks = list(deck_pins or ())
    prepared = []
    if decks:
        try:
            for poly, level, wid in decks:
                if poly is None or poly.is_empty or level is None:
                    continue
                prepared.append((_prep(poly), poly.bounds,
                                 float(level), wid, _Pt))
        except Exception:                               # pragma: no cover
            prepared = []
    band = None
    band_bounds = None
    if coverage is not None and not getattr(coverage, "is_empty", True):
        band = _prep(coverage)
        band_bounds = coverage.bounds
    area = None
    area_bounds = None
    if steep_area is not None and not getattr(steep_area, "is_empty", True):
        area = _prep(steep_area)
        area_bounds = steep_area.bounds
    for gi, geom in enumerate(geoms):
        try:
            coords = numpy.array(geom.coords, dtype=numpy.float64)
        except (AttributeError, ValueError):            # pragma: no cover
            continue
        if len(coords) < 2:
            continue
        stations = refine_way(coords, station_m)
        s = way_arclengths(stations)
        cls = classes[gi] if classes else None
        wid_layer = ids[gi] if ids else None
        # ── SCOPE (S.1 (2)): is any station of this way in the band? ──
        # bbox-prefiltered, so the prepared ``covers`` runs only for the
        # handful of ways that can possibly touch the patch.
        in_band = numpy.zeros(len(stations), dtype=bool)
        if band is not None:
            bx0, by0, bx1, by1 = band_bounds
            gx0, gy0, gx1, gy1 = geom.bounds
            if not (gx1 < bx0 or gx0 > bx1 or gy1 < by0 or gy0 > by1):
                for k, (px, py) in enumerate(stations):
                    if px < bx0 or px > bx1 or py < by0 or py > by1:
                        continue
                    if band.covers(_Pt(float(px), float(py))):
                        in_band[k] = True
        elif coverage is None:
            in_band[:] = True          # legacy: the whole way is "inside"
        in_area = _stations_in(stations, geom.bounds, area, area_bounds,
                               _Pt) if coverage is not None else None
        dem = numpy.asarray(alt_vec(stations), dtype=numpy.float64)
        if not in_band.any() and (in_area is None or not in_area.any()):
            # UPSTREAM'S ROAD (18n): no clamp, no answering station.
            out.add_way(stations, dem, dem, s, scope="terrain",
                        way_class=cls, layer_way_id=wid_layer)
            continue
        pin_idx, pin_val, pin_wid = [], [], []
        joins_here = []
        if join_pins and coverage is not None:
            st_m = numpy.asarray(stations, dtype=numpy.float64) * numpy.array(
                [[scalx * GEO.lat_to_m, GEO.lat_to_m]])
            for jx, jy, jlevel in join_pins:
                d = numpy.hypot(st_m[:, 0] - float(jx) * scalx * GEO.lat_to_m,
                                st_m[:, 1] - float(jy) * GEO.lat_to_m)
                k = int(numpy.argmin(d))
                if float(d[k]) <= out.radius_m and in_band[k]:
                    joins_here.append((k, float(jlevel), float(d[k])))
        for pre, (bx0, by0, bx1, by1), level, wid, _P in prepared:
            for k, (px, py) in enumerate(stations):
                if px < bx0 or px > bx1 or py < by0 or py > by1:
                    continue
                if pre.covers(_P(float(px), float(py))):
                    pin_idx.append(k)
                    pin_val.append(level)
                    pin_wid.append(wid)
        # ONE WAY, ONE CALL: the clamp never sees another way's stations.
        if coverage is None:
            # THE LEGACY PATH, bit-identical to the pre-18n clamp.
            if pin_idx:
                clamped, report = cap_lipschitz_profile(
                    s, dem, cap, pin_idx, pin_val)
                report["deck_ways"] = sorted(set(str(w) for w in pin_wid))
                out.note_deck_pins(len(out.ways), report)
            else:
                clamped = cap_lipschitz_profile(s, dem, cap)
            out.add_way(stations, dem, clamped, s, way_class=cls,
                        layer_way_id=wid_layer,
                        runs=[{"i0": 0, "i1": len(s) - 1,
                               "cap_eff": float(cap), "yielded": False,
                               "at_ceiling": False,
                               "max_offset_m": round(float(
                                   numpy.abs(clamped - dem).max()), 4)}])
            continue
        cap_class = road_class_cap(cls, class_caps, cap)
        n_deck = len(pin_idx)
        for k, jlevel, _d in joins_here:
            pin_idx.append(k)
            pin_val.append(jlevel)
        # 11-18e: the way follows its DEM up to its STEEP CAP and no
        # further (20 % a road, 1.25 % a railway), on a vertical curve
        steep_cap, rate = ROADGRADE.steep_limits(cls, law)
        # 22h: a PUBLIC road follows its terrain inside the band
        clamped, report = neighbourhood_road_profile(
            s, dem, in_band, cap_class,
            cap_inside=road_inside_cap(cls, cap, steep_cap, public_classes,
                                       terrain_cap),
            runout_m=runout_m, budget_m=budget_m, cap_ceiling=steep_cap,
            pin_idx=pin_idx or None, pin_val=pin_val or None,
            in_area=in_area, grade_change_per_m=rate,
            pin_ceiling=cap_ceiling)
        if report.get("dem_kept"):
            out.dem_kept[len(out.ways)] = list(report["dem_kept"])
        if n_deck:
            report["deck_ways"] = sorted(set(str(w) for w in pin_wid))
            out.note_deck_pins(len(out.ways), report)
        if joins_here:
            out.join_pins[len(out.ways)] = [
                {"station": int(k), "level_m": round(jl, 4),
                 "dem_m": round(float(dem[k]), 4),
                 "z_m": round(float(clamped[k]), 4),
                 "snap_m": round(jd, 3),
                 "excess_m": round(max(abs(float(clamped[k]) - float(dem[k]))
                                       - float(budget_m), 0.0), 4)}
                for k, jl, jd in joins_here]
        out.add_way(stations, dem, clamped, s, scope=report["scope"],
                    runs=report["runs"], way_class=cls,
                    layer_way_id=wid_layer, cap_class=cap_class)
    return out.finalize()


################################################################################
def least_square_fit_altitude_along_way(way, steps, dem, weights=False):
    linestring = affinity.affine_transform(
        geometry.LineString(way), [scalx, 0, 0, 1, 0, 0]
    )
    tmp = dem.alt_vec(
        numpy.array(
            geometry.LineString(
                [
                    linestring.interpolate(x, normalized=True)
                    for x in numpy.arange(steps + 1) / steps
                ]
            ).coords
            * numpy.array([1 / scalx, 1])
        )
    )
    if not weights:
        return (
            linestring,
            numpy.polyfit(numpy.arange(steps + 1) / steps, tmp, 7),
        )
    else:
        w = (
            numpy.maximum(
                numpy.arange(steps + 1), steps - numpy.arange(steps + 1)
            )
            + steps // 2
        ) ** 2
        return (
            linestring,
            numpy.polyfit(numpy.arange(steps + 1) / steps, tmp, 7, w=w),
        )


################################################################################
# def spline_fit_altitude_along_way(way, steps, dem, weights=False):
#     linestring = affinity.affine_transform(
#         geometry.LineString(way), [scalx, 0, 0, 1, 0, 0]
#     )
#     tmp = dem.alt_vec(
#         numpy.array(
#             geometry.LineString(
#                 [
#                     linestring.interpolate(x, normalized=True)
#                     for x in numpy.arange(steps + 1) / steps
#                 ]
#             )
#             * numpy.array([1 / scalx, 1])
#         )
#     )
#     if not weights:
#         return (
#             linestring,
#             scipy.interpolate.splrep(numpy.arange(steps + 1) / steps, tmp, s=0),
#         )
#     else:
#         w = (
#             numpy.maximum(
#                 numpy.arange(steps + 1), steps - numpy.arange(steps + 1)
#             )
#             + steps // 2
#         ) ** 2
#         w /= numpy.sum(w)
#         return (
#             linestring,
#             scipy.interpolate.splrep(numpy.arange(steps + 1) / steps, tmp, w=w),
#         )

################################################################################
def weighted_alt(node, alt_idx, alt_dico, dem):
    eps1 = 0.003
    eps2 = 0.0003
    alti = 0
    weights = 0
    (x, y) = (node[0] * scalx, node[1])
    pt = geometry.Point((x, y))
    for idx in alt_idx.intersection((x - eps1, y - eps1, x + eps1, y + eps1)):
        (linestring, leastsquarefit, width) = alt_dico[idx]
        dist = pt.distance(linestring) * GEO.lat_to_m
        weight = numpy.exp(-dist / (2 * width))
        alti += (
            numpy.polyval(
                leastsquarefit, linestring.project(pt, normalized=True)
            )
            * weight
        )
        # alti+=scipy.interpolate.splev(linestring.project(
        # pt,normalized=True),splinefit,der=0)*weight
        weights += weight
    if weights < 1e-6:
        return dem.alt(node)
    if x < eps2 or x > 1 - eps2 or y < eps2 or y > 1 - eps2:
        alpha = min(x / eps2, (1 - x) / eps2, y / eps2, (1 - y) / eps2)
        return alpha * alti / weights + (1 - alpha) * dem.alt(node)
    else:
        return alti / weights


################################################################################
def min_bounding_rectangle(pol):
    pol = affinity.affine_transform(pol, [scalx, 0, 0, 1, 0, 0]).convex_hull
    way = numpy.array(pol.exterior.coords)
    edges = way[1:] - way[:-1]
    min_area = 9999
    for i in range(len(edges)):
        angle = atan2(edges[i, 1], edges[i, 0])
        (xmin, ymin, xmax, ymax) = affinity.rotate(
            pol, -1 * angle, origin=tuple(way[i]), use_radians=True
        ).bounds
        test_area = (ymax - ymin) * (xmax - xmin)
        if test_area < min_area:
            min_area = test_area
            ret_val = (i, angle, xmin, ymin, xmax, ymax)
    (i, angle, xmin, ymin, xmax, ymax) = ret_val
    return affinity.affine_transform(
        affinity.rotate(
            geometry.box(xmin, ymin, xmax, ymax),
            angle,
            origin=tuple(way[i]),
            use_radians=True,
        ),
        [1 / scalx, 0, 0, 1, 0, 0],
    )


################################################################################
def dummy_alt(way):
    return numpy.zeros(way.shape[0])

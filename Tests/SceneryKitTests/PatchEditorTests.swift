import Testing
import Foundation
@testable import SceneryKit

/// The patch editor's protocol-1.12 replies (spec
/// `Ortho4XP/docs/specs/patch-editor-20261015.md` §2), the document, its
/// spatial grid and the role styling. The JSON keys in the fixture are the
/// FROZEN wire contract; a rename on either side fails here.
struct PatchEditorTests {

    private func fixture(_ command: String) throws -> O4JSON {
        let url = try #require(Bundle.module.url(
            forResource: "Fixtures/PatchEditor/patch_protocol_1_12", withExtension: "json"))
        let object = try JSONSerialization.jsonObject(with: Data(contentsOf: url))
        return try #require(O4JSON.from(object)[command])
    }

    /// Through the client's own reply path (`O4Reply` → typed result).
    private func decode<T: Decodable>(_ command: String, as: T.Type) throws -> T {
        let reply = O4Reply(ok: true, result: try fixture(command), error: nil)
        let result: Result<T, Error> = OrthoEngineClient.decodeReply(reply, command: command)
        return try result.get()
    }

    @Test func cursorElevationDecodes() throws {
        func reply(_ json: String) throws -> O4CursorElevation {
            let object = try JSONSerialization.jsonObject(with: Data(json.utf8))
            let r = O4Reply(ok: true, result: O4JSON.from(object), error: nil)
            let result: Result<O4CursorElevation, Error> =
                OrthoEngineClient.decodeReply(r, command: "cursor_elevation")
            return try result.get()
        }
        let mesh = try reply(#"{"elevation_m": 123.44, "source": "mesh", "pending": false}"#)
        #expect(mesh.readout == "123.4 m" && !mesh.pending)
        let dem = try reply(#"{"elevation_m": 61.25, "source": "dem", "pending": true}"#)
        #expect(dem.readout == "61.2 m (DEM)" && dem.pending)
        let none = try reply(#"{"elevation_m": null, "source": null, "pending": true}"#)
        #expect(none.readout == nil)
        // #2119: the base elevation the build reads, named, beside the mesh
        let base = try reply(#"{"elevation_m": 162.97, "source": "mesh", "pending": false, "mesh_m": 162.97, "base_m": 160.068, "base_label": "lidar 1 m", "base_built": true, "base_pending": false}"#)
        #expect(base.readout == "160.1 m (lidar 1 m), mesh 163.0 m" && !base.isPending)
        let unbuilt = try reply(#"{"elevation_m": 189.0, "source": "dem", "pending": false, "mesh_m": null, "base_m": 189.0, "base_label": "DEM 90 m", "base_built": false, "base_pending": true}"#)
        #expect(unbuilt.readout == "189.0 m (DEM 90 m)" && unbuilt.isPending)
    }

    /// #1314 (protocol 1.17): the replies the Python twin
    /// `tests/test_patch_insert.py` asserts on the engine side.
    @Test func insertShapeRepliesDecode() throws {
        func reply<T: Decodable>(_ json: String, _ command: String, as: T.Type) throws -> T {
            let object = try JSONSerialization.jsonObject(with: Data(json.utf8))
            let r = O4Reply(ok: true, result: O4JSON.from(object), error: nil)
            let result: Result<T, Error> = OrthoEngineClient.decodeReply(r, command: command)
            return try result.get()
        }
        let pending = try reply(#"{"pending": true}"#, "patch_insert_shape", as: O4PatchInsertShape.self)
        #expect(pending.pending && pending.corners == nil && pending.icao == nil)
        let plan = try reply(#"{"pending": false, "tile": "+30+031", "icao": "ZZZY", "path": null, "source": null, "side_m": 20.0, "corners": [[30.2, 31.35, 70.0], [30.2, 31.36, 71.0], [30.21, 31.36, 72.0], [30.21, 31.35, 73.0]]}"#,
                             "patch_insert_shape", as: O4PatchInsertShape.self)
        #expect(!plan.pending && plan.tile == "+30+031" && plan.icao == "ZZZY" && plan.path == nil)
        #expect(plan.sideM == 20 && plan.corners?.count == 4 && plan.corners?[2] == [30.21, 31.36, 72.0])
        let added = try reply(#"{"path": "/p/ZZZY_edited.patch.osm", "way_id": -1, "created": true, "message": "Started ZZZY's custom patch"}"#,
                              "patch_add_shape", as: O4PatchAddShape.self)
        #expect(added.wayID == -1 && added.created && added.message.hasPrefix("Started"))
        #expect(O4ProtocolVersion.supportsInsertShape("1.20"))
        #expect(!O4ProtocolVersion.supportsInsertShape("1.19"))
        // #1745 (protocol 1.24): the tunnel ramp's plan names its kind, tags and size.
        let ramp = try reply(#"{"pending": false, "tile": "+30+031", "icao": "ZZZZ", "path": null, "source": null, "kind": "tunnel_ramp", "tags": {"aeroway": "taxiway", "ref": "tunnel_ramp", "role": "tunnel_ramp"}, "depth_m": 7.5, "grade": 0.1, "length_m": 75.0, "width_m": 7.0, "corners": [[30.1, 31.4, 50.0], [30.1, 31.41, 51.0], [30.11, 31.41, 43.5], [30.11, 31.4, 42.5]]}"#,
                             "patch_insert_shape", as: O4PatchInsertShape.self)
        #expect(ramp.kind == "tunnel_ramp" && ramp.tags?["role"] == "tunnel_ramp" && ramp.sideM == nil)
        #expect(ramp.lengthM == 75 && ramp.widthM == 7 && ramp.depthM == 7.5 && ramp.grade == 0.1)
        #expect(O4ProtocolVersion.supportsInsertTunnelRamp("1.24"))
        #expect(!O4ProtocolVersion.supportsInsertTunnelRamp("1.23"))
    }

    @Test func terrainReliefDecodes() throws {
        func reply(_ json: String) throws -> O4TerrainRelief {
            let object = try JSONSerialization.jsonObject(with: Data(json.utf8))
            let r = O4Reply(ok: true, result: O4JSON.from(object), error: nil)
            let result: Result<O4TerrainRelief, Error> =
                OrthoEngineClient.decodeReply(r, command: "terrain_relief")
            return try result.get()
        }
        let pending = try reply(#"{"pending": true, "png_b64": null, "width": 4, "height": 2, "bbox": [45.5, -122.6, 45.504, -122.594], "source": null, "legend": null}"#)
        #expect(pending.pending && pending.png == nil && pending.legend == nil)
        #expect(pending.bbox.maxLon == -122.594)
        let done = try reply(#"{"pending": false, "png_b64": "iVBORw0K", "width": 4, "height": 2, "bbox": [45.5, -122.6, 45.504, -122.594], "source": "mesh", "legend": {"min_m": 100.4, "max_m": 109.6, "contour_m": 1.0}}"#)
        #expect(done.png == Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A]))
        #expect(done.source == "mesh" && done.width == 4 && done.height == 2)
        #expect(done.legend?.text == "1 m contours · 100–110 m")
        let flat = try reply(#"{"pending": false, "png_b64": "", "width": 1, "height": 1, "bbox": [45.5, -122.6, 45.504, -122.594], "source": null, "legend": {"min_m": null, "max_m": null, "contour_m": 0.5}}"#)
        #expect(flat.legend?.text == "0.5 m contours")
    }

    private func document() throws -> PatchDocument {
        PatchDocument(tile: "+45-123", load: try decode("patch_load", as: O4PatchLoad.self))
    }

    // MARK: - Decoding

    @Test func patchListDecodes() throws {
        let list = try decode("patch_list", as: O4PatchList.self)
        let entry = try #require(list.airports.first)
        #expect(entry.icao == "ZZZZ")
        #expect(entry.source == .auto)
        #expect(entry.nodes == 14 && entry.ways == 7)
        #expect(entry.bbox.minLat == 45.539 && entry.bbox.maxLon == -122.938)
    }

    @Test func patchListDropsAnEntryWithANullBoxAndKeepsTheOthers() throws {
        let json = #"{"airports":[{"icao":"EGLW","source":"auto","path":"/p/EGLW_auto.patch.osm","bbox":null,"nodes":0,"ways":0},{"icao":"EGLL","source":"auto","path":"/p/EGLL_auto.patch.osm","bbox":[51.4,-0.5,51.5,-0.4],"nodes":3,"ways":1}]}"#
        let list = try JSONDecoder().decode(O4PatchList.self, from: Data(json.utf8))
        #expect(list.airports.map(\.icao) == ["EGLL"])
    }

    @Test func patchLoadDecodesNodesWaysAndHeader() throws {
        let load = try decode("patch_load", as: O4PatchLoad.self)
        #expect(load.minDistinctSpacingM == 0.5)
        #expect(load.identityDp == 11)
        #expect(load.stale == false && load.staleInputs.isEmpty)
        // Header and tag KEYS keep their snake case (no key strategy).
        #expect(load.header["o4_fresh_v"] == "3")
        #expect(load.nodes.first == O4PatchNodeRow(id: -1, lat: 45.54, lon: -122.95, alt: 62.4))
        #expect(load.nodes.first { $0.id == -8 }?.alt == nil)
        #expect(load.ways.first?.refs == [-1, -2, -3, -4, -1])
        #expect(load.ways.first?.tags["ref"] == "15/33")
    }

    @Test func binaryRepliesDecodeLittleEndian() throws {
        let terrain = try decode("terrain_sample", as: O4TerrainSample.self)
        #expect(terrain.rows == 2 && terrain.cols == 3)
        #expect(terrain.elevations == [61.5, 62.0, 62.25, 63.0, -1.5, 1000.125])
        #expect(terrain.sources["base"] == .some("N45W123.hgt"))
        let mesh = try decode("mesh_crop", as: O4MeshCrop.self)
        #expect(mesh.vertices == [-122.95, 45.54, 62.4, -122.94, 45.5405, 62.7])
        #expect(mesh.triangles == [0, 1, 4_000_000_000])
        let objects = try decode("pack_objects", as: O4PackObjects.self)
        #expect(objects.models.first?.key == "7")
        #expect(objects.models.first?.vertices == [1, 2.5, -3])
        #expect(objects.placements.first?.model == "7")
        #expect(objects.facades.first?.heightM == 8.5)
        let outlines = try decode("pack_outlines", as: O4PackOutlines.self)
        #expect(outlines.pavement.first?.rings.first?.count == 3)
        #expect(outlines.pavement.last?.kind == "boundary" && outlines.pavement.last?.rings.count == 2)
    }

    @Test func refusedCommandCarriesTheEngineSentence() {
        let reply = O4Reply(ok: false, result: nil, error: "No patch for ZZZZ. Build the tile first.")
        let result: Result<O4PatchList, Error> = OrthoEngineClient.decodeReply(reply, command: "patch_list")
        #expect(throws: O4CommandError("No patch for ZZZZ. Build the tile first.")) { try result.get() }
    }

    @Test func protocolGateIsOneTwelve() {
        #expect(O4ProtocolVersion.supportsPatchEditor("1.12"))
        #expect(O4ProtocolVersion.supportsPatchEditor("2.0"))
        #expect(!O4ProtocolVersion.supportsPatchEditor("1.11"))
        #expect(!O4ProtocolVersion.supportsPatchEditor(""))
    }

    @Test func saveRowsRoundTripTheLoad() throws {
        let load = try decode("patch_load", as: O4PatchLoad.self)
        let rows = PatchDocument(tile: "+45-123", load: load).saveRows
        #expect(rows.nodes == load.nodes)
        #expect(rows.ways == load.ways)
    }

    // MARK: - Document, bbox, grid

    @Test func documentBboxIndexAndNewIDs() throws {
        let doc = try document()
        let box = try #require(doc.bbox)
        #expect(box.minLat == 45.539 && box.maxLat == 45.5425)
        #expect(box.minLon == -122.95 && box.maxLon == -122.938)
        // -4 and -3 are welded: the runway and the taxiway share that edge.
        #expect(Set(doc.waysUsing(-4).map(\.id)) == [-101, -102])
        #expect(doc.nextNewNodeID == -15)
        #expect(doc.nodesWithoutElevation == 1)
        #expect(!doc.isUserEdited)
    }

    @Test func gridFindsTheNearestNodeWithinRadius() throws {
        let doc = try document()
        let grid = PatchSpatialGrid(document: doc)
        let n1 = doc.frame.metres(lat: 45.54, lon: -122.95)
        #expect(grid.nearestNode(x: n1.x + 3, y: n1.y - 2, within: 8) == -1)
        #expect(grid.nearestNode(x: n1.x + 30, y: n1.y + 30, within: 8) == nil)
        // Box select around the building's three nodes only.
        let a = doc.frame.metres(lat: 45.54205, lon: -122.94795)
        let b = doc.frame.metres(lat: 45.54255, lon: -122.94745)
        #expect(grid.nodes(minX: a.x, minY: a.y, maxX: b.x, maxY: b.y) == [-11, -10, -9])
    }

    @Test func gridFindsEdgesAlongLongSegments() throws {
        let doc = try document()
        let grid = PatchSpatialGrid(document: doc)
        // Mid-way along the runway's south edge -1 → -2 (~780 m long),
        // 4 m north of it: far from every node, on the edge.
        let mid = doc.frame.metres(lat: 45.54, lon: -122.945)
        let hit = try #require(grid.nearestEdge(x: mid.x, y: mid.y + 4, within: 8))
        #expect(Set([hit.a, hit.b]) == [-1, -2])
        #expect(abs(hit.distance - 4) < 1e-6)
        #expect(abs(hit.t - 0.5) < 1e-6)
        #expect(grid.nearestNode(x: mid.x, y: mid.y + 4, within: 8) == nil)
        #expect(grid.nearestEdge(x: mid.x, y: mid.y + 20, within: 8) == nil)
    }

    @Test func localFrameMatchesTheEmitPlane() {
        let frame = PatchLocalFrame(originLat: 60, originLon: 10)
        #expect(abs(frame.metresPerDegreeLon - 55_660) < 1e-6)
        let p = frame.metres(lat: 60.001, lon: 10.001)
        #expect(abs(p.y - 111.32) < 1e-9)
        let back = frame.latLon(x: p.x, y: p.y)
        #expect(abs(back.lat - 60.001) < 1e-12 && abs(back.lon - 10.001) < 1e-12)
    }

    // MARK: - Role styling

    @Test func roleStylingOfTheEnginesTags() throws {
        let doc = try document()
        let styles = Dictionary(uniqueKeysWithValues: doc.ways.map { ($0.id, $0.style) })
        #expect(styles[-101] == .runway)
        #expect(styles[-102] == .taxiway)       // primary_parallel → aeroway=taxiway
        #expect(styles[-103] == .apron)
        #expect(styles[-104] == .building)      // role wins over aeroway=apron
        #expect(styles[-105] == .ground)        // graded_strip, aeroway=apron
        #expect(styles[-106] == .road)
        #expect(styles[-107] == .ground)        // untagged helper line
        #expect(doc.ways.first { $0.id == -106 }?.isClosed == false)
        #expect(PatchStyleClass(tags: ["aeroway": "taxiway", "role": "junction"]) == .taxiway)
        #expect(PatchStyleClass(tags: ["role": "groundside_pavement"]) == .groundside)   // #1099
        #expect(PatchStyleClass(tags: ["role": "parking_lot", "aeroway": "apron"]) == .groundside)
        #expect(PatchStyleClass(tags: ["aeroway": "aerodrome"]) == .ground)
        #expect(PatchStyleClass(tags: ["role": "object_pad", "aeroway": "apron"]) == .ground)   // #2475
        #expect(PatchStyleClass(tags: ["role": "tunnel_trench", "aeroway": "apron"]) == .ground)
        #expect(PatchStyleClass(tags: ["highway": "residential"]) == .road)
    }

    /// #1319: below-grade shapes are hatched, read from `role` or from the
    /// emitter's `class` (an aliased role is written under its oracle name).
    @Test func belowGradeIsReadFromRoleOrClass() {
        #expect(PatchWay(id: -1, refs: [], tags: ["role": "tunnel_ramp", "aeroway": "taxiway"]).isBelowGrade)
        #expect(PatchWay(id: -2, refs: [], tags: ["role": "tunnel_ramp", "class": "wall_corridor_ramp"]).isBelowGrade)
        #expect(PatchWay(id: -3, refs: [], tags: ["role": "tunnel_trench", "aeroway": "apron"]).isBelowGrade)
        #expect(!PatchWay(id: -4, refs: [], tags: ["role": "apron", "aeroway": "apron"]).isBelowGrade)
        #expect(!PatchWay(id: -5, refs: [], tags: ["role": "service_road", "class": "parking_lot"]).isBelowGrade)
    }
}

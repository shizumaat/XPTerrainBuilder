import Testing
import Foundation
@testable import SceneryKit

/// "Copy shape reference" (#1281) against the engine's twin fixture
/// `Ortho4XP/tests/fixtures/patch_shape_reference.json` (read in place):
/// the Swift formatter and `O4_Qt_Patch_Reference.shape_reference_text`
/// produce the same text.
struct PatchShapeReferenceTests {

    static func cases() throws -> [[String: Any]] {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Ortho4XP/tests/fixtures/patch_shape_reference.json")
        let root = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        return try #require(root["cases"] as? [[String: Any]])
    }

    @Test func everyFixtureCaseMatchesThePythonTwin() throws {
        let cases = try Self.cases()
        #expect(cases.count >= 3)
        for c in cases {
            let input = try #require(c["input"] as? [String: Any])
            let rows = try #require(input["vertices"] as? [[Any]])
            let vertices = try rows.map { row -> PatchShapeReference.Vertex in
                PatchShapeReference.Vertex(lat: try #require(row[0] as? Double), lon: try #require(row[1] as? Double),
                                           alt: row[2] as? Double)
            }
            let text = PatchShapeReference.text(
                tile: try #require(input["tile"] as? String), icao: try #require(input["icao"] as? String),
                patchFile: try #require(input["patch_file"] as? String),
                engineVersion: try #require(input["engine_version"] as? String),
                wayId: try #require((input["way_id"] as? NSNumber)?.int64Value),
                tags: try #require(input["tags"] as? [String: String]),
                closed: try #require(input["closed"] as? Bool),
                area: try #require((input["area_m2"] as? NSNumber)?.doubleValue),
                vertices: vertices, holes: (input["holes"] as? NSNumber)?.intValue ?? 0)
            #expect(text == (c["expected"] as? String), "\(c["name"] as? String ?? "")")
        }
    }

    /// #2222: a face round a gap ring and a nested face reports what is
    /// left of it; a face beside it changes nothing.
    @Test func aFaceWithHolesReportsItsNetArea() throws {
        var nodes: [Any] = [], ways: [Any] = []
        func square(_ id: Int, _ lat: Double, _ lon: Double, _ size: Double, _ tags: [String: String]) {
            let at = [(0.0, 0.0), (0.0, size), (size, size), (size, 0.0)]
            let ids = at.indices.map { id * 10 - $0 }
            for (i, p) in zip(ids, at) { nodes.append([i, lat + p.0, lon + p.1, 100.0] as [Any]) }
            ways.append(["id": id, "refs": ids + [ids[0]], "tags": tags] as [String: Any])
        }
        square(-1, 30.1, 31.4, 0.004, ["role": "service_road", "shapeID": "7"])
        square(-2, 30.101, 31.401, 0.001, ["o4_feature": "gap_interior_ring", "shapeID": "7"])
        square(-3, 30.1025, 31.4025, 0.001, ["role": "building", "shapeID": "8"])
        square(-4, 30.11, 31.41, 0.001, ["role": "building", "shapeID": "9"])
        let doc = try PatchEditOpsTests.document(["nodes": nodes, "ways": ways] as [String: Any])
        let stats = PatchShapeStats(way: doc.ways[0], in: doc)
        #expect(stats.holes == 2)
        #expect(abs(stats.area / PatchShapeStats.planArea(of: doc.ways[0], in: doc) - 14.0 / 16.0) < 1e-3)
        #expect(PatchShapeReference.text(for: doc.ways[0], in: doc, engineVersion: "").contains("Holes: 2"))
        #expect(PatchShapeStats(way: doc.ways[1], in: doc).holes == 0)
        for way in doc.ways where PatchShapeAssembly.isSurface(way) {
            let all = PatchShapeAssembly.shapes(of: doc).first { $0.wayID == way.id }
            #expect(PatchShapeAssembly.shapes(of: doc, near: way).first { $0.wayID == way.id } == all)
        }
    }

    @Test func aDocumentWayDropsTheClosingNodeAndNamesTheFile() throws {
        let doc = try PatchEditOpsTests.document([
            "nodes": [[-1, 30.1, 31.4, 100.0] as [Any], [-2, 30.1, 31.401, 101.0] as [Any],
                      [-3, 30.101, 31.401, NSNull()] as [Any]] as [Any],
            "ways": [["id": -10, "refs": [-1, -2, -3, -1], "tags": ["role": "apron"]] as [String: Any]] as [Any],
        ] as [String: Any])
        let text = PatchShapeReference.text(for: doc.ways[0], in: doc, engineVersion: "1.2.3")
        #expect(text.contains("Patch file: ZZZZ_auto.patch.osm"))
        #expect(text.contains("Tile: +30+031"))
        #expect(text.contains("Vertices: 3"))
        #expect(text.contains("Elevation: 100.00 – 101.00 m (1 from the mesh)"))
        #expect(text.hasSuffix("30.101000000, 31.401000000"))
    }
}

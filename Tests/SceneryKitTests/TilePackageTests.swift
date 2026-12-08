import Testing
import Foundation
@testable import SceneryKit

/// #2014: the package commands' results as the engine sends them
/// (`tile_bundle.install` / `.package`), and the drop's routing.
struct TilePackageTests {

    private static var plan: [String: Any] {
        let airport: [String: Any] = ["icao": "HECA", "pack": "HECA Cairo", "installed_pack": "",
                                      "match": "absent"]
        let conflict: [String: Any] = ["tile": "+30+031", "icao": "HECA", "kind": "custom",
                                       "installed": "your own patch", "choice": "keep",
                                       "backup": "/p/HECA_edited.patch.osm.disabled"]
        return ["path": "/d/XPTerrainBuilder_+30+031.xptb", "format": "xptb-2", "legacy": false,
                "key": "b0da81c1", "title": "Cairo", "creator": "Dev", "notes": "", "url": "",
                "created": "2026-11-11T15:42:02Z", "engine_version": "1.50.1901",
                "airports_only": NSNull(),
                "tiles": [["tile": "+30+031", "airports": [airport]] as [String: Any]],
                "sources": [] as [Any], "licence": "ODbL-1.0", "noncommercial": false,
                "bytes": 21_166_728, "data_bytes": 51_372_998, "files": 158,
                "counts": ["new": 158] as [String: Any], "kept_patches": [] as [Any],
                "conflicts": [conflict], "summary": ["Cairo by Dev", "Imagery is not included."],
                "installed": 158, "downloads_left": ["+30+031": [] as [String]] as [String: Any],
                "seconds": 1.1]
    }

    @Test func planDecodes() throws {
        let event = O4JSON.from(["event": "LibraryReady", "command": "package_install",
                                 "error": "", "result": Self.plan] as [String: Any])
        let got: O4PackagePlan = try OrthoEngineClient.decodeLibraryReady(event).get()
        #expect(got.tiles.first?.airports.first?.match == "absent")
        #expect(got.conflicts.first?.kind == "custom" && got.conflicts.first?.choice == "keep")
        #expect(got.installed == 158 && got.downloadsLeft?["+30+031"] == [])
        #expect(O4TilePackageCopy.installed(got).contains("downloads only imagery"))
    }

    @Test func savedDecodes() throws {
        let event = O4JSON.from(["event": "LibraryReady", "command": "package_save", "error": "",
                                 "result": ["path": "/o/x.xptb", "bytes": 21_166_728,
                                            "data_bytes": 51_372_998, "key": "k", "files": 158,
                                            "tiles": ["+30+031"], "noncommercial": false,
                                            "seconds": 12.6] as [String: Any]] as [String: Any])
        let got: O4PackageSaved = try OrthoEngineClient.decodeLibraryReady(event).get()
        #expect(got.tiles == ["+30+031"] && got.files == 158)
    }

    @Test func planCarriesKindAndStillNeeds() throws {
        var plan = Self.plan
        plan["kind"] = "patch"
        plan["still_needs"] = [["what": "data", "text": "Elevation and map data for the tile (about 237.7 MB)",
                                "bytes": 237_654_132] as [String: Any],
                               ["what": "imagery", "text": "Imagery", "bytes": NSNull()] as [String: Any]]
        plan["estimate"] = ["build_seconds": 634.3, "download_bytes": 237_654_132] as [String: Any]
        let event = O4JSON.from(["event": "LibraryReady", "command": "package_plan",
                                 "error": "", "result": plan] as [String: Any])
        let got: O4PackagePlan = try OrthoEngineClient.decodeLibraryReady(event).get()
        #expect(got.kind == "patch")
        #expect(got.stillNeeds?.map(\.what) == ["data", "imagery"])
        #expect(got.stillNeeds?.last?.bytes == nil)
        #expect(got.estimate?.downloadBytes == 237_654_132)
        // A package saved before kinds: empty kind, no rows, an empty estimate.
        var old = Self.plan
        old["kind"] = ""
        old["still_needs"] = [] as [Any]
        old["estimate"] = [:] as [String: Any]
        let before: O4PackagePlan = try OrthoEngineClient.decodeLibraryReady(O4JSON.from(
            ["event": "LibraryReady", "command": "package_plan", "error": "",
             "result": old] as [String: Any])).get()
        #expect(before.kind == "" && before.estimate == nil)
    }

    @Test func estimateAndAirportsDecode() throws {
        let row: [String: Any] = ["kind": "exact", "title": "Exact match",
                                  "explanation": "The airport with …", "available": true,
                                  "why": "", "files": 40, "data_bytes": 120_000_000,
                                  "bytes": 104_000_000, "download_bytes": 135_000_000,
                                  "build_seconds": 583.1,
                                  "still_needs": [["what": "imagery", "text": "Imagery",
                                                   "bytes": NSNull()] as [String: Any]],
                                  "figures": "about 104.0 MB · recipient downloads about 135.0 MB plus imagery · builds in about 10 min (estimate)"]
        let patch: [String: Any] = row.merging(["kind": "patch", "available": false,
                                                "why": "KLAX has no custom patch or edits on this tile."]) { $1 }
        let event = O4JSON.from(["event": "LibraryReady", "command": "package_estimate", "error": "",
                                 "result": ["airport": "KLAX", "tiles": ["+33-119"],
                                            "kinds": [row, patch]] as [String: Any]] as [String: Any])
        let got: O4PackageEstimate = try OrthoEngineClient.decodeLibraryReady(event).get()
        #expect(got.kinds.map(\.kind) == ["exact", "patch"])
        #expect(got.kinds[0].figures.hasSuffix("(estimate)") && !got.kinds[1].available)
        let airports: O4PackageAirports = try OrthoEngineClient.decodeLibraryReady(O4JSON.from(
            ["event": "LibraryReady", "command": "package_airports", "error": "",
             "result": ["tiles": ["+33-119": ["KLAX", "KSMO"], "+34-119": ["KSMO"]],
                        "custom": ["+33-119": ["KLAX"]], "default": "KLAX"] as [String: Any]]
            as [String: Any])).get()
        #expect(airports.all == ["KLAX", "KSMO"] && airports.default == "KLAX")
    }

    @Test func packagesAreRoutedBySuffix() {
        #expect(O4TilePackage.isPackage(URL(fileURLWithPath: "/a/b.XPTB")))
        #expect(O4TilePackage.isPackage(URL(fileURLWithPath: "/a/b.xptbundle")))
        #expect(!O4TilePackage.isPackage(URL(fileURLWithPath: "/a/KXXX.patch.osm")))
    }

    /// RULINGS 2026-11-11m: the pack author's choice as `package_developer`
    /// sends it, and a pack's shipped package as `PackPackage`.
    @Test func developerDecodes() throws {
        let event = O4JSON.from(["event": "LibraryReady", "command": "package_developer", "error": "",
                                 "result": ["icao": "HECA", "pack": "HECA Cairo",
                                            "pack_root": "/cs/HECA Cairo", "objects": "applied",
                                            "modified": false, "shipped": ["/cs/HECA Cairo/XPTerrainBuilder/HECA.xptb"],
                                            "restored": 0, "moved": 4] as [String: Any]] as [String: Any])
        let got: O4PackageDeveloper = try OrthoEngineClient.decodeLibraryReady(event).get()
        #expect(got.objects == "applied" && got.moved == 4 && got.packRoot == "/cs/HECA Cairo")
    }

    @Test func packPackageParses() throws {
        let object: [String: Any] = ["event": "PackPackage", "pack": "HECA Cairo", "pack_root": "/cs/HECA Cairo",
                                     "path": "/cs/HECA Cairo/XPTerrainBuilder/HECA.xptb", "icao": "HECA",
                                     "state": "conflict", "text": "HECA Cairo ships a newer patch",
                                     "lat": 30, "lon": 31]
        guard case .packPackage(let got)? = O4Event.parse(object: object) else {
            Issue.record("PackPackage did not parse")
            return
        }
        #expect(got.state == "conflict" && got.lat == 30 && got.icao == "HECA")
        #expect(O4EngineCapabilities.packPackages == "pack_packages")
    }

    /// #2407: a `PackageProgress` event as the engine sends it, and the
    /// words the progress sheet and its end show.
    @Test func packageProgressReadsTheEvent() {
        let event = O4JSON.from(["event": "PackageProgress", "request": 7, "command": "package_save",
                                 "phase": "writing", "done": 150, "total": 300,
                                 "files_done": 250, "files_total": 504] as [String: Any])
        let figures = O4PackageProgress(event)
        #expect(figures?.filesDone == 250 && figures?.total == 300)
        #expect(abs((figures?.fraction ?? 0) - 0.6) < 1e-9)
        #expect(figures?.line.hasPrefix(O4TilePackageCopy.writing + ": ") == true)
        let reading = O4PackageProgress(phase: "reading", done: 50, total: 100, filesDone: 1, filesTotal: 2)
        #expect(abs(reading.fraction - 0.1) < 1e-9)
        #expect(O4PackageProgress(O4JSON.from(["event": "PackageProgress"] as [String: Any])) == nil)
        #expect(O4TilePackageCopy.saved("XPTerrainBuilder_+52-002.xptb", bytes: 288_010_840)
            .hasPrefix("Saved XPTerrainBuilder_+52-002.xptb ("))
        #expect(O4EngineCapabilities.packageProgress == "package_progress")
    }

    /// #2407 (1.0.616): Reveal on a package a sync app moved opened the app.
    @Test func revealSelectsTheFileElseOpensItsFolder() {
        let path = "/d/X/p.xptb"
        #expect(O4TilePackage.revealTarget(path: path) { _ in true }
            == .select(URL(fileURLWithPath: path)))
        #expect(O4TilePackage.revealTarget(path: path) { $0 == "/d/X" }
            == .open(URL(fileURLWithPath: "/d/X", isDirectory: true)))
        #expect(O4TilePackage.revealTarget(path: path) { _ in false } == nil)
        #expect(O4TilePackage.revealTarget(path: "") { _ in true } == nil)
    }
}

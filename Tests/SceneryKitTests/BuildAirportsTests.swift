import Testing
import Foundation
@testable import SceneryKit

/// The Build pane's Airports card (protocol 1.17, #818).
///
/// The wire names here are STRING LITERALS matched against
/// `Ortho4XP/src/o4_engine/events.py` (`class BuildAirportsReady`) and its
/// field names; they never appear in Python source, so these tests are the
/// drift alarm.
struct BuildAirportsTests {

    @Test func decodesTheCard() throws {
        let event = O4JSON.from([
            "event": "BuildAirportsReady",
            "request": 4,
            "airports": [
                ["icao": "KSEA", "name": "Seattle-Tacoma Intl", "ruleset": "FAA",
                 "tiles": [[47, -123], [47, -122]], "graded": true, "default": true,
                 "estimate_s": [120.0, 300.0]],
                ["icao": "CYVR", "name": "", "ruleset": "ICAO",
                 "tiles": [[49, -124]], "graded": false, "default": true,
                 "estimate_s": [60, 90]],
            ],
            "packs": [
                ["name": "KSEA Demo", "path": "/CS/KSEA Demo",
                 "airports": ["KSEA"], "objects": 1204],
            ],
            "total_s": [180.0, 390.0],
            "error": "",
        ] as [String: Any])
        let card = try O4BuildAirports.decode(event).get()
        #expect(card.airports.map(\.icao) == ["KSEA", "CYVR"])
        #expect(card.airports[0].ruleset == "FAA")
        #expect(card.airports[0].tiles == [O4TileRef(lat: 47, lon: -123), O4TileRef(lat: 47, lon: -122)])
        #expect(card.gradedCodes == ["KSEA"] && card.airports[1].isDefault)
        #expect(card.largestCodes == ["KSEA", "CYVR"])
        #expect(card.airports[1].estimateSeconds == 60...90)
        #expect(card.packs.first?.objects == 1204)
        #expect(card.totalSeconds == 180...390)
    }

    /// The checkboxes write what the Qt card writes (the shared cases).
    @Test func theCheckboxesMakeTheEnginesValues() throws {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Ortho4XP/tests/fixtures/airport_choice_cases.json")
        let cases = try #require(try JSONSerialization.jsonObject(
            with: Data(contentsOf: url)) as? [String: Any])
        for item in try #require(cases["tile_choice"] as? [[String: Any]]) {
            let rows = try #require(item["rows"] as? [[Any]]).map { row in
                ["icao": row[0], "tiles": row[1], "graded": row[2], "default": row[3]]
            }
            let card = try O4BuildAirports.decode(O4JSON.from(
                ["event": "BuildAirportsReady", "airports": rows] as [String: Any])).get()
            let tile = try #require(item["tile"] as? [Int])
            #expect(card.choice(for: O4TileRef(lat: tile[0], lon: tile[1]),
                                keep: item["keep"] as? Bool ?? false)
                    == item["value"] as? String, "\(item["name"] ?? "")")
        }
        for item in try #require(cases["proposed"] as? [[String: Any]]) {
            #expect(O4BuildAirports.proposedChoice(
                codes: item["codes"] as? [String] ?? [], built: item["built"] as? Bool ?? false)
                    == item["value"] as? String, "\(item["name"] ?? "")")
        }
        #expect(O4EngineCapabilities.airportChoice == "airport_choice")
    }

    /// RULINGS 2026-11-18l (#2172): the custom patches, the fit default
    /// and the engine's question; an older engine's card has none.
    @Test func decodesTheCustomPatchQuestion() throws {
        let event = O4JSON.from([
            "event": "BuildAirportsReady", "airports": [], "packs": [],
            "total_s": [0, 0], "custom_patches": ["KASE"],
            "fit_buildings": false,
            "fit_confirm": "Custom patches are installed for KASE. Continue?",
        ] as [String: Any])
        let card = try O4BuildAirports.decode(event).get()
        #expect(card.customPatches == ["KASE"])
        #expect(card.fitBuildings == false)
        #expect(card.fitConfirm.hasPrefix("Custom patches are installed for KASE"))
        let old = try O4BuildAirports.decode(O4JSON.from(
            ["event": "BuildAirportsReady"] as [String: Any])).get()
        #expect(old.fitBuildings == nil && old.fitConfirm.isEmpty)
    }

    /// #2182: the Fit switch per airport (capability `airport_fit`); an
    /// older engine's card has none.
    @Test func decodesTheSwitchPerAirport() throws {
        let event = O4JSON.from([
            "event": "BuildAirportsReady", "airports": [], "packs": [],
            "total_s": [0, 0], "fit_buildings": true,
            "fit_airports": [
                ["icao": "KASE", "tile": [39, -107], "fit": false,
                 "custom_patch": true,
                 "confirm": "Custom patches are installed for KASE. Continue?"],
                ["icao": "KEGE", "tile": [39, -107], "fit": true,
                 "custom_patch": false, "confirm": ""],
            ],
        ] as [String: Any])
        let card = try O4BuildAirports.decode(event).get()
        #expect(card.fitAirports.map(\.icao) == ["KASE", "KEGE"])
        #expect(card.fitAirports[0].tile == O4TileRef(lat: 39, lon: -107))
        #expect(!card.fitAirports[0].fit && card.fitAirports[0].customPatch)
        #expect(card.fitAirports[0].confirm.hasPrefix("Custom patches are installed for KASE"))
        #expect(card.fitAirports[1].fit && card.fitAirports[1].confirm.isEmpty)
        #expect(card.fitAirports[0].id != card.fitAirports[1].id)
        let old = try O4BuildAirports.decode(O4JSON.from(
            ["event": "BuildAirportsReady"] as [String: Any])).get()
        #expect(old.fitAirports.isEmpty)
        #expect(O4EngineCapabilities.airportFit == "airport_fit")
    }

    /// #2179: the custom-patch picker rows (capability `custom_patch_use`);
    /// an older engine's card has none.
    @Test func decodesTheCustomPatchPickers() throws {
        let event = O4JSON.from([
            "event": "BuildAirportsReady", "airports": [], "packs": [],
            "total_s": [0, 0],
            "custom_patch_use": [
                ["icao": "KASE", "tile": [39, -107], "files": ["KASE.patch.osm"],
                 "use": "as_made", "chosen": false,
                 "warning": "Higher-resolution elevation is available for this airport, but it requires our auto patch."],
                ["icao": "KEGE", "tile": [39, -107], "files": ["KEGE.patch.osm"],
                 "use": "auto_patch", "chosen": true, "warning": ""],
            ],
        ] as [String: Any])
        let card = try O4BuildAirports.decode(event).get()
        #expect(card.customPatchUse.map(\.icao) == ["KASE", "KEGE"])
        #expect(card.customPatchUse[0].use == O4CustomPatchUse.asMade && !card.customPatchUse[0].chosen)
        #expect(card.customPatchUse[0].warning == O4CustomPatchText.asMadeWarning)
        #expect(card.customPatchUse[1].use == O4CustomPatchUse.autoPatch && card.customPatchUse[1].warning.isEmpty)
        #expect(card.customPatchUse[0].tile == O4TileRef(lat: 39, lon: -107))
        let old = try O4BuildAirports.decode(O4JSON.from(
            ["event": "BuildAirportsReady"] as [String: Any])).get()
        #expect(old.customPatchUse.isEmpty)
        #expect(O4EngineCapabilities.customPatchUse == "custom_patch_use")
    }

    @Test func anErrorIsAFailure() {
        let event = O4JSON.from(["event": "BuildAirportsReady", "error": "no CIFP"] as [String: Any])
        guard case .failure(let error) = O4BuildAirports.decode(event) else {
            Issue.record("expected a failure")
            return
        }
        #expect((error as? O4CommandError)?.message == "no CIFP")
    }

    @Test func protocolGate() {
        #expect(O4ProtocolVersion.supportsBuildAirports("1.18"))
        #expect(!O4ProtocolVersion.supportsBuildAirports("1.17"))
    }
}

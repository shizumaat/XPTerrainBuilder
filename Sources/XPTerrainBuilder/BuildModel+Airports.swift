import Foundation
import os
import SceneryKit

private let airportsLog = Logger(subsystem: "com.novemberlima.XPTerrainBuilder", category: "build")

/// The Build pane's Airports card (#818): the per-build "Grade airports"
/// and "Fit custom airport buildings" switches, and the engine's answer
/// to what they will do for the selected tiles (`build_airports`). The Qt
/// window's twin is `O4_Qt_Build_Airports.py`.
extension BuildModel {
    /// Settings' `auto_patch` default: on unless its mode is "None".
    var gradeAirportsByDefault: Bool {
        guard let value = configValue(for: "auto_patch") else { return true }
        if let flag = value.boolValue { return flag }
        let literal = value.cfgLiteral
        return (O4LegacyModes.mappedLiteral(literal, forKey: "auto_patch") ?? literal) != "None"
    }

    /// What the next press grades: this build's switch, else Settings'.
    var gradeAirports: Bool { gradeAirportsThisBuild ?? gradeAirportsByDefault }

    /// What the next press fits: this build's switch, else Settings'.
    var fitBuildings: Bool { fitBuildingsThisBuild ?? fitBuildingsByDefault }

    /// Settings' value, or the engine's reading of the selected tiles:
    /// off on a tile a custom patch is new to (RULINGS 2026-11-18l).
    var fitBuildingsByDefault: Bool { airportsCard?.fitBuildings ?? modifyCustomAirports }

    /// A switch back at its Settings value is no override at all.
    func setGradeAirports(_ enabled: Bool) {
        gradeAirportsThisBuild = enabled == gradeAirportsByDefault ? nil : enabled
    }

    func setFitBuildings(_ enabled: Bool) {
        fitBuildingsThisBuild = enabled == fitBuildingsByDefault ? nil : enabled
    }

    /// The press's `overrides` (engine keys), and the switches reset to
    /// Settings: they change one build, never the next.
    func takeBuildOverrides() -> [String: Bool] {
        var overrides: [String: Bool] = [:]
        if let grade = gradeAirportsThisBuild { overrides["auto_patch"] = grade }
        if let fit = fitBuildingsThisBuild { overrides["modify_custom_airports"] = fit }
        gradeAirportsThisBuild = nil
        fitBuildingsThisBuild = nil
        return overrides
    }

    /// Whether the engine keeps "Fit custom airport buildings" per
    /// airport (#2182).
    var supportsAirportFit: Bool {
        engineCapabilities.supports(O4EngineCapabilities.airportFit)
    }

    /// One airport's own Fit switch (#2182), kept for its later builds;
    /// the card is asked again once the engine wrote it.
    func setAirportFit(_ row: O4BuildAirports.FitAirport, to fit: Bool) {
        guard supportsAirportFit, let client = buildAirportsClient() else { return }
        Task { @MainActor [weak self] in
            do {
                try await client.setAirportFit(tile: row.tile.key, icao: row.icao, fit: fit)
                self?.airportFitGeneration += 1
            } catch {
                airportsLog.notice("\(row.icao): Fit custom airport buildings not saved: \(error)")
            }
        }
    }

    /// Whether the card's airports are checkboxes (owner 2026-12-22).
    var supportsAirportChoice: Bool {
        engineCapabilities.supports(O4EngineCapabilities.airportChoice)
    }

    /// The airports proposed for a tile a search picked: only the searched
    /// ones, unless it was built before (`o4_engine/detail_airports.py`).
    func proposedAirports(_ coord: TileCoord) -> String? {
        guard supportsAirportChoice else { return nil }
        return O4BuildAirports.proposedChoice(
            codes: searchTags.codes[AirportTile(lat: coord.lat, lon: coord.lon)] ?? [],
            built: built[coord] != nil)
    }

    /// Those proposals as `build_airports` and `plan_estimate` take them.
    func wireChoices(_ tiles: [TileCoord]) -> [String: String] {
        Dictionary(uniqueKeysWithValues: tiles.compactMap { coord in
            proposedAirports(coord).map { (coord.key, $0) }
        })
    }

    /// What the card's airports depend on beside the tiles: their searches,
    /// their saved settings and Settings' own scope.
    var airportChoiceKey: String {
        let proposed = wireChoices(selected.sorted()).sorted { $0.key < $1.key }
            .map { "\($0.key)=\($0.value)" }.joined(separator: ";")
        return "\(proposed)|\(tileConfigGeneration)|\(configValue(for: "auto_patch")?.cfgLiteral ?? "")"
    }

    /// Check the airports `graded` names: saved at once for each tile it
    /// changes; the pane then asks the engine for the new time.
    func chooseAirports(_ graded: (O4BuildAirports.Airport) -> Bool) {
        guard let card = airportsCard else { return }
        let chosen = card.choosing(graded)
        let moved = zip(card.airports, chosen.airports)
            .filter { $0.graded != $1.graded }.flatMap { $0.0.tiles }
        guard !moved.isEmpty, !chosen.gradedCodes.isEmpty else {
            airportsCard = card     // the last one stays checked
            return
        }
        airportsCard = chosen
        var values: [TileCoord: O4Value] = [:]
        for tile in moved {
            let coord = TileCoord(lat: tile.lat, lon: tile.lon)
            values[coord] = .string(chosen.choice(for: tile, keep: proposedAirports(coord) != nil))
        }
        writeTileOverrides(AirportDetail.listKey, values)
    }

    /// The build starts: what the card proposed becomes the tiles' own
    /// choice, kept for their later builds; one already saved stands.
    func saveProposedAirports(_ tiles: [TileCoord]) {
        var values: [TileCoord: O4Value] = [:]
        for coord in tiles {
            guard let value = proposedAirports(coord),
                  (tileOverride(coord, AirportDetail.listKey)?.cfgLiteral ?? "").isEmpty
            else { continue }
            values[coord] = .string(value)
        }
        writeTileOverrides(AirportDetail.listKey, values)
    }

    /// The engine's card for `tiles`; nil when the engine predates it.
    func buildAirportsCard(for tiles: [TileCoord]) async -> Result<O4BuildAirports, Error>? {
        guard !tiles.isEmpty, let client = buildAirportsClient() else { return nil }
        let refs = tiles.sorted().map { O4TileRef(lat: $0.lat, lon: $0.lon) }
        let folder = ""     // the engine's own home (RULINGS 2026-11-12g)
        do {
            return .success(try await client.buildAirports(tiles: refs, customBuildDir: folder,
                                                       choices: wireChoices(tiles)))
        } catch {
            return .failure(error)
        }
    }

    /// "about 2–5 min": whole minutes, at least one, never one number
    /// pretending to precision.
    nonisolated static func minutesText(_ seconds: ClosedRange<Double>) -> String {
        let low = max(1, Int((seconds.lowerBound / 60).rounded()))
        let high = max(low, Int((seconds.upperBound / 60).rounded()))
        return low == high ? "about \(low) min" : "about \(low)–\(high) min"
    }
}

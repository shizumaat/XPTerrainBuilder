import Foundation
import SceneryKit

extension BuildModel {
    /// Whether Detail offers "Only these" (#2397): tiles are selected (it
    /// names their airports) and the engine answers `detail_airports`.
    var offersDetailAirports: Bool {
        !selected.isEmpty && engineCapabilities.supports(O4EngineCapabilities.detailAirports)
    }

    /// The selected tiles' airports for "Only these" under `value`, the
    /// codes a map search picked them by preselected; nil when the engine
    /// predates it or cannot answer.
    func detailAirports(value: String) async -> O4DetailAirports? {
        guard let client = patchEditorClient(),     // connects if needed
              engineCapabilities.supports(O4EngineCapabilities.detailAirports)
        else { return nil }
        let coords = selected.sorted()
        let searched = coords.flatMap {
            searchTags.codes[AirportTile(lat: $0.lat, lon: $0.lon)] ?? []
        }
        return try? await client.detailAirports(
            tiles: coords.map { ($0.lat, $0.lon) }, value: value, searched: searched)
    }

    /// Choose "Only these": the airports already listed, else the
    /// engine's preselection.
    func chooseOnlyTheseAirports(_ choice: AirportDetailChoice) async {
        let listed = detailAirportsValue()
        let codes = listed.isEmpty
            ? (await detailAirports(value: ""))?.preselect ?? []
            : listed.split(separator: ",").map(String.init)
        applyAirportDetail(choice, codes: codes)
    }

    /// One airport checked or unchecked in the "Only these" list.
    func setDetailAirports(_ value: String) {
        editSelection { [weak self] in
            self?.writeThroughToSelectedTiles(AirportDetail.listKey, .string(value))
        }
    }
}

import Foundation
import SceneryKit

extension BuildModel {
    /// Settings' "Inset providers" picker (#2395): the engine's list of the
    /// airport inset providers covering the selected tiles (every enabled
    /// one with no selection) under `value`; nil when the engine predates
    /// it or cannot answer (the row falls back to the text field).
    func insetProviders(value: String) async -> O4InsetProviders? {
        guard let client = patchEditorClient(),     // connects if needed
              engineCapabilities.supports(O4EngineCapabilities.insetProviders)
        else { return nil }
        let tiles = selected.sorted().map { ($0.lat, $0.lon) }
        return try? await client.insetProviders(tiles: tiles, value: value)
    }
}

import Foundation
import SceneryKit

extension BuildModel {
    /// Re-check the tile's imagery (#1666) when the tile, its folder, a
    /// scan or a build changes, and when its update starts or ends (#2512).
    func imageryFreshnessKey(for coord: TileCoord?) -> String {
        guard let coord else { return "freshness|" }
        return "freshness|\(coord.key)|\(built[coord]?.buildDir ?? "")|\(built.count)|\(isBuilding)"
            + "|\(updatingImagery.contains(coord))"
    }

    /// "Update Imagery" (#2511): rebuild the tile with its imagery
    /// downloaded again, in the running build when there is one. A tile
    /// already in it keeps its row; the engine starts only its imagery
    /// over. The old imagery goes when that step starts, never here. The
    /// sentence why not, or nil.
    func updateImagery(_ coord: TileCoord) async -> String? {
        guard engineCapabilities.supports(O4EngineCapabilities.freshImagery) else {
            return "This engine cannot update a tile's imagery."
        }
        if rebuildDecision(for: coord) == .alreadyInRun {
            guard await updateImageryInRun(coord) else { return O4ImageryFreshnessText.updateLater }
            updatingImagery.insert(coord)
            return nil
        }
        if let refusal = rebuildRefusal(coord) { return refusal }
        startRebuild(coord, freshImagery: true)
        return nil
    }
}

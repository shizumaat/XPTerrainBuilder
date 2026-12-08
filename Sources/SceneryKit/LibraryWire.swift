import Foundation

// MARK: - Library (#824)

/// The engine's `library_scan` result (`Ortho4XP/src/o4_engine/library.py`):
/// every built tile of the tiles folder, their total, and the download
/// caches. Snake-case wire keys are spelled out in each CodingKeys.
public struct O4LibraryScan: Decodable, Equatable, Sendable {
    public let tiles: [O4LibraryTile]
    public let tilesBytes: Int64
    public let caches: [O4LibraryCache]

    private enum CodingKeys: String, CodingKey {
        case tiles, caches, tilesBytes = "tiles_bytes"
    }
}

/// One custom pack a tile's build modified (restorable with
/// `reanchor_restore`).
public struct O4LibraryPack: Decodable, Equatable, Hashable, Sendable {
    public let packName: String
    public let packPath: String
    public let objects: Int

    private enum CodingKeys: String, CodingKey {
        case objects, packName = "pack_name", packPath = "pack_path"
    }
}

/// One built tile, as the Library lists it.
public struct O4LibraryTile: Decodable, Equatable, Identifiable, Sendable {
    public let tile: String
    public let lat: Int
    public let lon: Int
    public let buildDir: String
    public let sizeBytes: Int64
    public let zl: Int?
    public let provider: String
    /// Unix time of the newest mesh or texture file; nil when unknown.
    public let built: Double?
    public let airports: [String]
    public let packsModified: [O4LibraryPack]
    public let linkStatus: String
    /// Kept current from the map's installed set between scans (#2006).
    public var inXPlane: Bool
    /// "XPTerrainBuilder", or "other" for a tile another tool built.
    public let builtBy: String
    /// Built by another tool: never rebuilt or deleted by the Library.
    public let readOnly: Bool
    /// Imagery on demand (#1992): built low-res, and pinned sharp; nil
    /// from an engine that predates the fields.
    public let onDemand: Bool?
    public let pinned: Bool?
    /// What the World pack draws on the tile (#2024); nil when it holds
    /// nothing there, or from an engine before `scan_world`.
    public private(set) var world: O4WorldTile?
    /// A row made from the map's scan before `library_scan` answered: its
    /// size, airports and packs are not read yet (#2006).
    public private(set) var detailsPending = false

    public var id: String { tile }
    /// Can the tile be a Favorite (any tile this app built, #2033)?
    public var pinApplies: Bool { !readOnly }

    private enum CodingKeys: String, CodingKey {
        case tile, lat, lon, zl, provider, built, airports, pinned, world
        case onDemand = "on_demand"
        case buildDir = "build_dir", sizeBytes = "size_bytes"
        case packsModified = "packs_modified", linkStatus = "link_status"
        case inXPlane = "in_xplane", builtBy = "built_by", readOnly = "read_only"
    }

    /// The row the map's scan already knows (#2006: the Library shows the
    /// tiles at once, `library_scan` fills in sizes, airports and packs).
    /// Read-only until then unless the scan says this app built it.
    public init(mapTile info: O4TileInfo, inXPlane: Bool, world: O4WorldTile? = nil) {
        tile = TileMath.key(lat: info.lat, lon: info.lon)
        lat = info.lat
        lon = info.lon
        buildDir = info.buildDir
        sizeBytes = Int64(info.sizeBytes ?? 0)
        zl = info.zl ?? info.detectedZL
        provider = info.provider.isEmpty ? (info.detectedProvider ?? "") : info.provider
        built = [info.meshDate, info.imageryDate].compactMap { $0 }.max()
        airports = []
        packsModified = []
        linkStatus = ""
        self.inXPlane = inXPlane
        readOnly = info.origin != "xptb"
        builtBy = readOnly ? "other" : "XPTerrainBuilder"
        onDemand = info.onDemand
        pinned = info.pinned
        self.world = world
        detailsPending = true
    }

    /// Sort keys for the Library table (a `Table` column sorts by a
    /// `Comparable` key path; optionals and arrays are not).
    public var zlSortKey: Int { zl ?? 0 }
    public var builtSortKey: Double { built ?? 0 }
    public var airportsText: String { airports.joined(separator: ", ") }
    public var packsText: String { packsModified.map(\.packName).joined(separator: ", ") }
    public var builtByText: String { readOnly ? "Other tool (read-only)" : "XPTerrainBuilder" }
    public var inXPlaneSortKey: Int { inXPlane ? 1 : 0 }
    /// The World column (`O4WorldStateText.cellText`).
    public var worldText: String { O4WorldStateText.cellText(world) }

    /// Whether `query` (already lower-cased) appears in any listed field.
    public func matches(_ query: String) -> Bool {
        guard !query.isEmpty else { return true }
        return [tile, provider, airportsText, packsText, builtByText, worldText,
                zl.map(String.init) ?? ""]
            .contains { $0.lowercased().contains(query) }
    }
}

/// One download cache: its folder, size and what freeing it costs later.
public struct O4LibraryCache: Decodable, Equatable, Identifiable, Sendable {
    public let kind: String
    public let label: String
    public let path: String
    public let bytes: Int64
    public let redownload: String

    public var id: String { kind }
}

/// `free_cache` / `library_delete` results.
public struct O4LibraryFreed: Decodable, Equatable, Sendable {
    public let freedBytes: Int64

    private enum CodingKeys: String, CodingKey {
        case freedBytes = "freed_bytes"
    }
}

/// `library_export_bundle` result (#1699 phase 1, `tile_bundle.export`):
/// the bundle written, its size and its match key.
public struct O4LibraryBundleExport: Decodable, Equatable, Sendable {
    public let path: String
    public let bytes: Int64
    public let key: String
    public let files: Int
    public let seconds: Double
    /// The engine's personal, non-commercial use warning (owner
    /// 2026-11-12), as `O4PackageSaved.warning`.
    public let warning: String?
}

/// `library_import_bundle` result (#1699 phase 1, `tile_bundle.importer`):
/// the tile imported and the steps its next build reuses.
public struct O4LibraryBundleImport: Decodable, Equatable, Sendable {
    public let tile: String
    public let key: String
    public let airports: [String]
    public let bytes: Int64
    public let reused: [String]
    public let seconds: Double
}

/// `world_tile_remove` result: the tile, and its package (`package_first`:
/// `action` "kept" / "packaged" / "refused", `why` when refused).
public struct O4WorldTileRemoved: Decodable, Equatable, Sendable {
    public struct Package: Decodable, Equatable, Sendable {
        public let action: String
        public let path: String
        public let why: String
    }
    public let tile: String
    public let package: Package?

    /// The pane's note after the removal (Qt: the same words).
    public var note: String {
        if let package, !package.path.isEmpty {
            return O4WorldStateText.removed.replacingOccurrences(of: "{tile}", with: tile)
                .replacingOccurrences(of: "{package}", with: package.path)
        }
        return O4WorldStateText.removedNoPackage.replacingOccurrences(of: "{tile}", with: tile)
            .replacingOccurrences(of: "{why}", with: package?.why ?? "")
    }
}

extension OrthoEngineClient {
    /// Every Library command replies `{"status": "started"}` and the
    /// `LibraryReady` event naming its id carries the result or the error
    /// (`class LibraryReady` in Ortho4XP/src/o4_engine/events.py). An
    /// engine without the commands answers "unknown command".
    ///
    /// `progress` receives the command's `PackageProgress` events and
    /// `started` its id, which `libraryCancel(request:)` names (#2407).
    func libraryRequest<T: Decodable & Sendable>(
        _ command: String, _ arguments: [String: Any],
        progress: (@Sendable (O4PackageProgress) -> Void)? = nil,
        started: (@Sendable (Int) -> Void)? = nil) async throws -> T {
        let once = O4ResumeOnce<T>()
        return try await withCheckedThrowingContinuation { continuation in
            once.set(continuation)
            let id = send(command: command,
                          arguments: arguments,
                          completion: { reply in
                              if !reply.ok {
                                  once.resume(.failure(O4CommandError(
                                      reply.error ?? "The engine refused \(command).")))
                              }
                          },
                          completionEvent: { event in once.resume(Self.decodeLibraryReady(event)) },
                          progress: progress.map { report in
                              { event in if let figures = O4PackageProgress(event) { report(figures) } }
                          })
            started?(id)
        }
    }

    /// Stops the package save whose command id is `request` (#2407,
    /// capability `package_progress`): it ends with the engine's
    /// "Export cancelled" sentence and leaves no `.tmp`.
    public func libraryCancel(request: Int) {
        send(command: "library_cancel", arguments: ["request": request])
    }

    /// One `LibraryReady` event → the typed result or its error.
    static func decodeLibraryReady<T: Decodable>(_ event: O4JSON?) -> Result<T, Error> {
        guard let event else { return .failure(O4CommandError("The engine exited before it answered.")) }
        if case .string(let text)? = event["error"], !text.isEmpty {
            return .failure(O4CommandError(text))
        }
        guard let result = event["result"], result != .null else {
            return .failure(O4CommandError("The engine sent no result."))
        }
        return Result { try result.decode(T.self) }
    }

    /// `caches` false leaves the download caches' walk out (`caches: []`).
    public func libraryScan(workingDir: String, sceneryDir: String,
                            caches: Bool = true) async throws -> O4LibraryScan {
        try await libraryRequest("library_scan", ["working_dir": workingDir, "scenery_dir": sceneryDir,
                                                  "caches": caches])
    }

    /// Empties one cache; the app confirms with the user first.
    public func freeCache(kind: String) async throws -> O4LibraryFreed {
        try await libraryRequest("free_cache", ["kind": kind, "confirm": true])
    }

    /// Deletes built tiles (never one another tool built: the engine
    /// refuses the whole call); the app confirms with the user first.
    public func libraryDelete(tiles: [(lat: Int, lon: Int)], workingDir: String,
                              sceneryDir: String) async throws -> O4LibraryFreed {
        try await libraryRequest("library_delete", [
            "tiles": tiles.map { [$0.lat, $0.lon] }, "working_dir": workingDir,
            "scenery_dir": sceneryDir, "confirm": true,
        ])
    }

    /// The tile pane's "Remove from World Pack…": the tile's package
    /// written first, then the placeholder over it (`world_tile_remove`);
    /// the app confirms with the user first.
    public func worldTileRemove(lat: Int, lon: Int, sceneryDir: String) async throws -> O4WorldTileRemoved {
        try await libraryRequest("world_tile_remove", [
            "lat": lat, "lon": lon, "scenery_dir": sceneryDir, "confirm": true,
        ])
    }

    /// Writes one built tile's tile bundle into `outDir` (#1699). The engine
    /// refuses a tile another tool built, one not current with its last
    /// build, or one built with other than the default mesh settings.
    public func libraryExportBundle(lat: Int, lon: Int, workingDir: String,
                                    outDir: String) async throws -> O4LibraryBundleExport {
        try await libraryRequest("library_export_bundle", [
            "lat": lat, "lon": lon, "working_dir": workingDir, "out_dir": outDir,
        ])
    }

    /// Imports a tile bundle into the tiles folder (#1699). Nothing is
    /// downloaded; the engine refuses a bundle that does not match this
    /// installation. The tile's next build finishes it with the user's imagery.
    public func libraryImportBundle(path: String, workingDir: String) async throws -> O4LibraryBundleImport {
        try await libraryRequest("library_import_bundle", ["path": path, "working_dir": workingDir])
    }
}

import Foundation

// MARK: - Inset providers picker (#2395)

/// The engine's `inset_providers` reply (`o4_engine/inset_providers.py`,
/// capability `inset_providers`): the airport inset providers covering
/// the selected tiles, in the ladder's order, each checked or not under
/// the setting's current value. Settings shows "Auto (best available)"
/// plus one checkbox per provider; the Qt window reads the same module.
public struct O4InsetProviders: Decodable, Equatable, Sendable {
    public let providers: [O4InsetProvider]
    /// The current value is `auto` (every provider checked).
    public let auto: Bool

    public init(providers: [O4InsetProvider], auto: Bool) {
        self.providers = providers
        self.auto = auto
    }

    /// The value the picker writes (the engine's `providers_value`):
    /// `auto` when every listed provider is checked, or none is; else the
    /// checked codes in the listed order.
    public static func value(checked: Set<String>, listed: [String]) -> String {
        let codes = listed.filter { checked.contains($0) }
        return codes.isEmpty || codes.count == listed.count
            ? "auto" : codes.joined(separator: ",")
    }

    /// How many providers the value keeps.
    public var checkedCount: Int { providers.filter(\.checked).count }

    /// The value after one provider is toggled.
    public func value(toggling code: String) -> String {
        var checked = Set(providers.filter(\.checked).map(\.code))
        if checked.contains(code) { checked.remove(code) } else { checked.insert(code) }
        return Self.value(checked: checked, listed: providers.map(\.code))
    }

    /// The picker's closed title: "Auto (best available)" or the checked
    /// providers' labels.
    public var summary: String {
        auto ? O4InsetProviders.autoTitle
             : providers.filter(\.checked).map(\.label).joined(separator: ", ")
    }

    public static let autoTitle = "Auto (best available)"
}

/// One provider row: `label` is its display name and resolution
/// ("England lidar · 1 m").
public struct O4InsetProvider: Decodable, Equatable, Sendable, Identifiable {
    public var id: String { code }
    public let code: String
    public let label: String
    public let resolutionM: Double?
    public let checked: Bool

    public init(code: String, label: String, resolutionM: Double? = nil, checked: Bool) {
        self.code = code
        self.label = label
        self.resolutionM = resolutionM
        self.checked = checked
    }

    private enum CodingKeys: String, CodingKey {
        case code, label, checked
        case resolutionM = "resolution_m"
    }
}

extension OrthoEngineClient {
    /// The picker's rows for `tiles` (`(lat, lon)`; empty = every enabled
    /// provider, the global default's picker) under `value`.
    public func insetProviders(tiles: [(Int, Int)], value: String) async throws -> O4InsetProviders {
        try await request("inset_providers", [
            "tiles": tiles.map { [$0.0, $0.1] },
            "value": value,
        ])
    }
}

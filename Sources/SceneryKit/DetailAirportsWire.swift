import Foundation

// MARK: - The Detail choice "Only these" (#2397)

/// The engine's `detail_airports` reply (`o4_engine/detail_airports.py`,
/// capability `detail_airports`): the selected tiles' airports, largest
/// first, each checked or not under the tiles' `detail_airports` value,
/// and the airports choosing "Only these" starts with. The Qt window
/// reads the same module.
public struct O4DetailAirports: Decodable, Equatable, Sendable {
    public let airports: [O4DetailAirport]
    /// The searched airports among the tiles', else each tile's largest.
    public let preselect: [String]

    public init(airports: [O4DetailAirport], preselect: [String]) {
        self.airports = airports
        self.preselect = preselect
    }

    /// The value a checklist writes (the engine's `detail_value`): the
    /// checked codes, upper-cased, sorted, comma-separated.
    public static func value(checked: some Sequence<String>) -> String {
        Set(checked.map { $0.trimmingCharacters(in: .whitespaces).uppercased() }
            .filter { !$0.isEmpty }).sorted().joined(separator: ",")
    }

    public var checkedCodes: [String] { airports.filter(\.checked).map(\.code) }

    /// The value after one airport is toggled.
    public func value(toggling code: String) -> String {
        var checked = Set(checkedCodes)
        if checked.contains(code) { checked.remove(code) } else { checked.insert(code) }
        return Self.value(checked: checked)
    }

    /// The closed button's title: the checked codes.
    public var summary: String { checkedCodes.joined(separator: ", ") }
}

/// One airport row: `size` is its class ("major" … "minor", empty when
/// the index does not hold the code).
public struct O4DetailAirport: Decodable, Equatable, Sendable, Identifiable {
    public var id: String { code }
    public let code: String
    public let name: String
    public let size: String
    public let category: String
    public let checked: Bool

    public init(code: String, name: String = "", size: String = "",
                category: String = "", checked: Bool) {
        self.code = code
        self.name = name
        self.size = size
        self.category = category
        self.checked = checked
    }

    /// "EGBB — Birmingham (major)".
    public var label: String {
        var text = code
        if !name.isEmpty { text += " — \(name)" }
        if !size.isEmpty { text += " (\(size))" }
        return text
    }
}

extension OrthoEngineClient {
    /// The checklist for `tiles` (`(lat, lon)`) under `value`; `searched`
    /// are the codes a map search picked the tiles by.
    public func detailAirports(tiles: [(Int, Int)], value: String,
                               searched: [String] = []) async throws -> O4DetailAirports {
        try await request("detail_airports", [
            "tiles": tiles.map { [$0.0, $0.1] },
            "value": value,
            "searched": searched,
        ])
    }
}

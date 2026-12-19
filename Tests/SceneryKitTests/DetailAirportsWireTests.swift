import Testing
import Foundation
@testable import SceneryKit

/// #2397: the engine's `detail_airports` reply and the value a checklist
/// writes (twin of `o4_engine.detail_airports.detail_value`, tested in
/// `Ortho4XP/tests/test_detail_airports.py`).
@Suite struct DetailAirportsWireTests {
    @Test func decodesTheReplyAndToggles() throws {
        let json = """
        {"airports": [
          {"code": "EGBB", "name": "Birmingham", "size": "major", "category": "icao_airport", "checked": true},
          {"code": "EGNX", "name": "East Midlands", "size": "large", "category": "icao_airport", "checked": false}],
         "preselect": ["EGBB"]}
        """
        let list = try JSONDecoder().decode(O4DetailAirports.self, from: Data(json.utf8))
        #expect(list.preselect == ["EGBB"])
        #expect(list.checkedCodes == ["EGBB"])
        #expect(list.airports[0].label == "EGBB — Birmingham (major)")
        #expect(list.value(toggling: "EGNX") == "EGBB,EGNX")
        #expect(list.value(toggling: "EGBB") == "")
        #expect(O4DetailAirports.value(checked: ["egnx", " EGBB ", "", "EGNX"]) == "EGBB,EGNX")
    }
}

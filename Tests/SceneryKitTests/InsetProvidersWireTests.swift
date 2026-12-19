import Foundation
import Testing
@testable import SceneryKit

/// Settings' "Inset providers" picker (#2395): the engine's
/// `inset_providers` reply (`Ortho4XP/src/o4_engine/inset_providers.py`)
/// and the value the picker writes (the engine's `providers_value`).
struct InsetProvidersWireTests {
    private func reply(_ json: String) throws -> O4InsetProviders {
        let object = try JSONSerialization.jsonObject(with: Data(json.utf8))
        let r = O4Reply(ok: true, result: O4JSON.from(object), error: nil)
        let result: Result<O4InsetProviders, Error> =
            OrthoEngineClient.decodeReply(r, command: "inset_providers")
        return try result.get()
    }

    private let egbb = #"""
        {"auto": true, "providers": [
         {"code": "ENGLAND1M", "label": "England lidar · 1 m", "resolution_m": 1.0, "checked": true},
         {"code": "FABDEM", "label": "FABDEM · 30 m", "resolution_m": 30.0, "checked": true},
         {"code": "COPERNICUSGLO30", "label": "Copernicus GLO-30 · 30 m", "resolution_m": null, "checked": true}]}
        """#

    @Test func decodesAndUnchecksToAnExplicitList() throws {
        let list = try reply(egbb)
        #expect(list.auto && list.summary == O4InsetProviders.autoTitle)
        #expect(list.providers.map(\.code) == ["ENGLAND1M", "FABDEM", "COPERNICUSGLO30"])
        #expect(list.providers[0].resolutionM == 1.0 && list.providers[2].resolutionM == nil)
        #expect(list.value(toggling: "ENGLAND1M") == "FABDEM,COPERNICUSGLO30")
    }

    @Test func allCheckedOrNoneIsAuto() {
        let listed = ["A", "B", "C"]
        #expect(O4InsetProviders.value(checked: ["A", "B", "C"], listed: listed) == "auto")
        #expect(O4InsetProviders.value(checked: [], listed: listed) == "auto")
        #expect(O4InsetProviders.value(checked: ["C", "A"], listed: listed) == "A,C")
        let partial = O4InsetProviders(providers: [
            O4InsetProvider(code: "A", label: "a", checked: false),
            O4InsetProvider(code: "B", label: "b", checked: true),
        ], auto: false)
        #expect(partial.value(toggling: "A") == "auto")
        #expect(partial.summary == "b")
    }
}

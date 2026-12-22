import SwiftUI
import SceneryKit

/// The Build box's headline (#818): what airport grading and custom
/// airport object fitting do, what they cost, and a switch for each that
/// changes THIS build only (Settings keeps the defaults). The list comes
/// from the engine's `build_airports` answer; the Qt window's twin is
/// `O4_Qt_Build_Airports.AirportsCard`, held to the same order by
/// `Ortho4XP/tests/test_qt_layout_parity.py`.
struct BuildAirportsCard: View {
    @EnvironmentObject var buildModel: BuildModel
    /// The engine's answer for the selected tiles; nil while asking, or
    /// when the engine predates it.
    let card: O4BuildAirports?
    let isLoading: Bool
    let error: String?
    /// The app's own pack probe, shown when there is no engine answer.
    let fallbackPacks: [String]
    /// The patch library's entries for these airports (#1699 phase 2).
    var libraryMatches: O4PatchLibraryMatches? = nil
    /// Open: the checkboxes are how airports are chosen (owner 2026-12-22).
    @State private var showingAirports = true
    /// The explanations sit behind a small "i" (owner 2026-10-27): the
    /// card shows the switches and the list, and the "i" the why.
    @State private var showingGradeInfo = false
    @State private var showingFitInfo = false
    /// The engine's custom-patch question, while it waits (#2172).
    @State private var fitQuestion: String?
    /// The airport whose own switch asks it, while it waits (#2182).
    @State private var airportQuestion: O4BuildAirports.FitAirport?

    /// The confirmation's yes (Cancel is the default; RULINGS 2026-11-18l).
    static let continueButton = "Continue"

    static let gradeSentence = "Runways, taxiways and aprons are reshaped to meet FAA (USA) or ICAO slope and smoothness rules, so you don't get bumpy runways or cliffs at the apron edge. Without this, airports drape over the raw elevation data."
    static let fitSentence = "Moves the 3-D buildings, jetways and roads of these custom airports onto the reshaped ground so nothing floats or sinks."
    static let backupNote = "Originals are backed up. Restore a pack from Modified airports in the Selection box."
    /// The per-airport switches (#2182): their tooltip, and the tag after
    /// an airport whose custom patch is installed.
    static let fitAirportTip = "Kept for this airport's later builds."
    static let customPatchTag = "custom patch"
    /// The airport checkboxes (owner 2026-12-22): the tile's
    /// `detail_airports`, the setting Detail's "Only these" shows.
    static let choiceNote = "Only checked airports are graded and get sharper imagery, elevation and sea depth. Kept for this tile's later builds."
    static let lastAirportTip = "To grade no airport, turn off the switch above."
    static let largestButton = "Largest only"
    static let defaultButton = "Same as Settings"
    /// Rows shown before the list scrolls.
    static let listRows = 8

    var body: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 4) {
                    Toggle(O4Glossary.term("grade_airports"), isOn: Binding(
                        get: { buildModel.gradeAirports },
                        set: { buildModel.setGradeAirports($0) }))
                        .help("For this build only. The default is in Settings.")
                    infoButton($showingGradeInfo)
                }
                if showingGradeInfo { caption(Self.gradeSentence) }
                airportList
                customPatchUseList
                LibraryMatchList(matches: libraryMatches)
                Divider()
                HStack(spacing: 4) {
                    Toggle(O4Glossary.term("fit_buildings"), isOn: Binding(
                        get: { buildModel.fitBuildings },
                        set: { enable in
                            if enable, let question = card?.fitConfirm, !question.isEmpty {
                                fitQuestion = question
                            } else {
                                buildModel.setFitBuildings(enable)
                            }
                        }))
                        .disabled(fitDisabledReason != nil)
                        .help(fitDisabledReason ?? "For this build only. The default is in Settings.")
                    infoButton($showingFitInfo)
                }
                if let reason = fitDisabledReason {
                    caption(reason)
                } else if showingFitInfo {
                    caption(Self.fitSentence)
                }
                packList
                fitAirportList
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(2)
            .alert(O4Glossary.term("fit_buildings"),
                   isPresented: Binding(get: { airportQuestion != nil },
                                        set: { if !$0 { airportQuestion = nil } })) {
                Button(Self.continueButton) {
                    if let row = airportQuestion { buildModel.setAirportFit(row, to: true) }
                }
                Button("Cancel", role: .cancel) {}
                    .keyboardShortcut(.defaultAction)
            } message: {
                Text(airportQuestion?.confirm ?? "")
            }
            .alert(O4Glossary.term("fit_buildings"),
                   isPresented: Binding(get: { fitQuestion != nil },
                                        set: { if !$0 { fitQuestion = nil } })) {
                Button(Self.continueButton) { buildModel.setFitBuildings(true) }
                Button("Cancel", role: .cancel) {}
                    .keyboardShortcut(.defaultAction)
            } message: {
                Text(fitQuestion ?? "")
            }
        } label: {
            Label("Airports", systemImage: "airplane")
                .scaledFont(.callout, weight: .semibold)
        }
    }

    private func infoButton(_ shown: Binding<Bool>) -> some View {
        Button {
            shown.wrappedValue.toggle()
        } label: {
            Image(systemName: shown.wrappedValue ? "info.circle.fill" : "info.circle")
        }
        .buttonStyle(.borderless)
        .help(shown.wrappedValue ? "Hide the explanation" : "What does this do?")
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .scaledFont(.caption)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.leading, 18)
    }

    @ViewBuilder private var airportList: some View {
        if isLoading && card == nil {
            caption("Reading the airports in the selected tiles…")
        } else if let error {
            caption("The airport list could not be read: \(error)")
        } else if let card {
            if card.airports.isEmpty {
                caption("No airport in the selected tiles can be graded.")
            } else {
                DisclosureGroup(isExpanded: $showingAirports) {
                    airportRows(card)
                } label: {
                    Text(totalLine(card))
                        .scaledFont(.caption)
                }
                .padding(.leading, 18)
            }
        }
    }

    @ViewBuilder private func airportRows(_ card: O4BuildAirports) -> some View {
        let last = card.gradedCodes.count == 1
        let rows = VStack(alignment: .leading, spacing: 3) {
            ForEach(card.airports) { airport in
                airportRow(airport, isLast: last && airport.graded)
            }
        }
        .disabled(!buildModel.gradeAirports)
        if card.airports.count > Self.listRows {
            ScrollView { rows }.frame(height: CGFloat(Self.listRows) * 20)
        } else {
            rows
        }
        if buildModel.supportsAirportChoice {
            HStack {
                Button(Self.largestButton) {
                    let largest = card.largestCodes
                    buildModel.chooseAirports { largest.contains($0.icao) }
                }
                Button(Self.defaultButton) { buildModel.chooseAirports(\.isDefault) }
            }
            .controlSize(.small)
            .disabled(!buildModel.gradeAirports)
            Text(Self.choiceNote)
                .scaledFont(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func airportRow(_ airport: O4BuildAirports.Airport, isLast: Bool) -> some View {
        Toggle(isOn: Binding(
            get: { airport.graded },
            set: { checked in
                buildModel.chooseAirports { $0.icao == airport.icao ? checked : $0.graded }
            })) {
            HStack(spacing: 6) {
                Text(airport.icao).scaledFont(.caption, weight: .semibold)
                Text(airport.name)
                    .scaledFont(.caption)
                    .lineLimit(1)
                    .truncationMode(.tail)
                Spacer(minLength: 4)
                Text(airport.ruleset).scaledFont(.caption).foregroundStyle(.secondary)
                Text(BuildModel.minutesText(airport.estimateSeconds))
                    .scaledFont(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .toggleStyle(.checkbox)
        .disabled(isLast || !buildModel.supportsAirportChoice)
        .help(isLast ? Self.lastAirportTip : airport.name)
    }

    /// "KATL, KPDK · 2 of 17 airports · adds about 27–43 min to this build"
    /// (the codes while there are at most three).
    private func totalLine(_ card: O4BuildAirports) -> String {
        let codes = card.gradedCodes
        let count = card.airports.count
        let airports = "\(codes.count) of \(count) airport\(count == 1 ? "" : "s")"
        guard buildModel.gradeAirports else { return "\(airports) · not graded in this build" }
        guard !codes.isEmpty else { return "\(airports) graded" }
        let named = codes.count <= 3 ? codes.joined(separator: ", ") + " · " : ""
        return "\(named)\(airports) · adds \(BuildModel.minutesText(card.totalSeconds)) to this build"
    }

    @ViewBuilder private var packList: some View {
        if let card, !card.packs.isEmpty {
            ForEach(card.packs) { pack in
                caption("\(pack.name) · \(pack.objects.formatted()) object\(pack.objects == 1 ? "" : "s")")
            }
            caption(Self.backupNote)
        } else if card == nil, !fallbackPacks.isEmpty {
            caption(fallbackPacks.joined(separator: ", "))
            caption(Self.backupNote)
        }
    }

    /// How each airport with a custom patch uses it (#2179, RULINGS
    /// 2026-11-23d/f): "As made" (the default, with its warning) or "Our
    /// auto patch", kept for that airport's later builds.
    @ViewBuilder private var customPatchUseList: some View {
        if let card, !card.customPatchUse.isEmpty, buildModel.supportsCustomPatchUse {
            VStack(alignment: .leading, spacing: 2) {
                ForEach(card.customPatchUse) { row in
                    CustomPatchUsePicker(buildModel: buildModel,
                                         activity: buildModel.activity,
                                         row: row)
                }
            }
            .padding(.leading, 18)
        }
    }

    /// One switch per airport whose pack may be fitted (#2182): kept for
    /// that airport's later builds; turning on an airport with a custom
    /// patch asks first (RULINGS 2026-11-18l).
    @ViewBuilder private var fitAirportList: some View {
        if let card, !card.fitAirports.isEmpty, buildModel.supportsAirportFit {
            VStack(alignment: .leading, spacing: 1) {
                ForEach(card.fitAirports) { row in
                    Toggle(row.customPatch ? "\(row.icao) · \(Self.customPatchTag)" : row.icao,
                           isOn: Binding(
                            get: { row.fit },
                            set: { enable in
                                if enable, !row.confirm.isEmpty {
                                    airportQuestion = row
                                } else {
                                    buildModel.setAirportFit(row, to: enable)
                                }
                            }))
                        .scaledFont(.caption)
                        .help(Self.fitAirportTip)
                }
            }
            .padding(.leading, 18)
            .disabled(fitDisabledReason != nil)
        }
    }

    /// Why fitting has no effect for this build, or nil when it can run.
    private var fitDisabledReason: String? {
        if !buildModel.gradeAirports { return "Needs airport grading on." }
        let packs = card.map { !$0.packs.isEmpty } ?? !fallbackPacks.isEmpty
        return packs ? nil : "No custom airport with its own 3-D objects in these tiles."
    }
}

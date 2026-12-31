// The dashboard's four views. Order and size follow what matters most: calories, protein and fat first
// and larger, then carbs and fiber.
import SwiftUI

struct DashboardScreen: View {
    @State private var model: DashboardModel
    @Environment(\.scenePhase) private var phase

    init(api: AgentAPI) { _model = State(initialValue: DashboardModel(api: api)) }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    header
                    if let problem = model.problem {
                        Label { Text(problem) } icon: { Image(systemName: "wifi.exclamationmark").foregroundStyle(.orange) }
                            .font(.footnote)
                            .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 4)
                        if model.answer == nil { Button("Try again") { Task { await model.load() } }.buttonStyle(.borderedProminent) }
                    }
                    switch model.answer {
                    case .day(let day): DayPage(day: day)
                    case .period(let period): PeriodPage(period: period)
                    case .scans(let scans): ScansPage(records: scans)
                    case nil: if model.problem == nil { ProgressView().padding(.top, 80) }
                    }
                }
                .padding(.horizontal, 16).padding(.top, 8).padding(.bottom, 24)
                .frame(maxWidth: 760)
                .frame(maxWidth: .infinity)
            }
            .background(Color(.systemGroupedBackground))
            // In a task of its own: redrawing during the pull would cancel the read.
            .refreshable { await Task { await model.load() }.value }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    Picker("View", selection: $model.page) {
                        ForEach(DashboardModel.Page.allCases, id: \.self) { Text($0.rawValue) }
                    }
                    .pickerStyle(.segmented).frame(minWidth: 300)
                }
            }
        }
        // Read on opening a view, and on coming back to this tab or to the app.
        .task(id: Watching(request: model.request, active: phase == .active)) {
            if phase == .active { await model.load() }
        }
    }

    private struct Watching: Equatable {
        let request: DashboardModel.Request
        let active: Bool
    }

    @ViewBuilder private var header: some View {
        switch model.page {
        case .day:
            HStack {
                step("Previous day", "chevron.left", -1)
                Spacer()
                let back = model.day == model.today ? "Today" : model.day == model.today.adding(-1) ? "Yesterday" : nil
                Heading(title: back ?? model.day.text(), detail: back == nil ? nil : model.day.text())
                Spacer()
                step("Next day", "chevron.right", 1).disabled(model.day == model.today)
            }
        case .week, .month:
            let days = model.page == .week ? 7 : 30
            Heading(title: "Last \(days) days", detail: "\(model.today.adding(1 - days).text()) – \(model.today.text())")
        case .scans: Heading(title: "Body scans", detail: nil)
        }
    }

    private func step(_ name: String, _ symbol: String, _ days: Int) -> some View {
        Button { model.move(days) } label: {
            Image(systemName: symbol).font(.body.weight(.semibold)).frame(width: 44, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(name)
    }
}

private struct Heading: View {
    let title: String
    let detail: String?

    var body: some View {
        VStack(spacing: 2) {
            Text(title).font(.title3.bold())
            if let detail { Text(detail).font(.subheadline).foregroundStyle(.secondary) }
        }
        .frame(minHeight: 48)
        .accessibilityElement(children: .combine).accessibilityAddTraits(.isHeader)
    }
}

// MARK: views

private struct DayPage: View {
    let day: DayRecords

    var body: some View {
        if !day.hasRecords, let targets { TargetCard(rows: targets) }
        if day.isEmpty { NoRecords() } else {
            if day.hasRecords { figures } else { NoFoodOrExercise() }
            if let weight = day.weight { WeightCard(day: day, weight: weight).id(day.date) }
            if !day.food.isEmpty {
                Card(title: "Food") {
                    Rows(items: day.food) { item in
                        RecordRow(name: item.name, kcal: figure(item.kcal, "kcal"), detail:
                            [("Protein", item.proteinG), ("Fat", item.fatG), ("Carbs", item.carbsG), ("Fiber", item.fiberG)]
                                .map { "\($0) \(figure($1, "g"))".replacingOccurrences(of: " ", with: "\u{A0}") })
                    }
                }
            }
            if !day.exercise.isEmpty {
                Card(title: "Exercise") {
                    Rows(items: day.exercise) { item in
                        RecordRow(name: item.name, kcal: figure(item.kcal, "kcal"), detail: [])
                    }
                }
            }
            if let summary = day.summary {
                Card(title: "Day summary") {
                    MarkdownView(source: summary.text)
                    if let date = Date(server: summary.confirmedAt) {
                        Text("Confirmed \(date.formatted(date: .abbreviated, time: .shortened))").font(.footnote).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }

    private var targets: [TargetRow]? { day.targets.flatMap { $0.isEmpty ? nil : $0 } }

    @ViewBuilder private var figures: some View {
        let totals = day.totals
        Calories(caption: "Calories eaten", eaten: figure(totals.kcalEaten),
                 others: [("Burned", figure(totals.kcalBurned, "kcal")), ("Net", figure(totals.kcalNet, "kcal"))])
        Nutrients(protein: totals.proteinG, fat: totals.fatG, carbs: totals.carbsG, fiber: totals.fiberG)
        if let targets { TargetCard(rows: targets) } else if let split = day.split { SplitCard(split: split) }
    }
}

/// Its lists run newest first; the chart runs left to right in time.
private struct PeriodPage: View {
    let period: PeriodRecords

    var body: some View {
        if period.isEmpty { NoRecords() } else {
            if let averages = period.averages {
                Text("Average per day over \(period.daysWithRecords) \(period.daysWithRecords == 1 ? "day" : "days") with records")
                    .font(.subheadline).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 4)
                Calories(caption: "Calories eaten", eaten: figure(averages.kcalEaten),
                         others: [("Burned", figure(averages.kcalBurned, "kcal"))])
                Nutrients(protein: averages.proteinG, fat: averages.fatG, carbs: averages.carbsG, fiber: averages.fiberG)
            } else { NoFoodOrExercise() }
            if !period.weight.points.isEmpty { weight }
            if period.averages != nil {
                Card(title: "Each day", detail: "Calories in kcal, the rest in g") {
                    Rows(items: period.perDay.reversed().map(Item.init)) { DayRow(entry: $0.entry) }
                }
            }
        }
    }

    private struct Item: Identifiable {
        let entry: PeriodRecords.Entry
        var id: Day { entry.date }
    }

    private var weight: some View {
        let trend = period.weight, unit = trend.unit ?? ""
        return Card(title: "Weight", detail: trend.change.map { "Change \(figure($0, unit))" }) {
            LineChart(points: trend.points, unit: unit)
            VStack(spacing: 6) {
                ForEach(trend.points.reversed(), id: \.date) { Row(name: $0.date.text(), value: figure($0.value, unit)) }
            }
            .font(.subheadline)
        }
    }
}

private struct ScansPage: View {
    let records: ScanRecords

    var body: some View {
        if records.scans.isEmpty { NoRecords() } else {
            trend("Body fat", \.bodyFatPct, "%")
            trend("Fat mass", \.fatMass, records.unit ?? "")
            trend("Lean mass", \.leanMass, records.unit ?? "")
            if let change = records.change {
                Card(title: "Change", detail: "\(change.from.text(year: true)) to \(change.to.text(year: true))") {
                    measures(change.measures.list(records.unit, percent: "points"))
                }
            }
            ForEach(records.scans) { scan in
                Card(title: scan.date.text(year: true), detail: scan.method) {
                    measures(scan.measures.list(records.unit))
                    if let note = scan.note { Text(note).font(.footnote).foregroundStyle(.secondary) }
                }
            }
        }
    }

    @ViewBuilder private func trend(_ name: String, _ measure: KeyPath<ScanRecords.Measures, Double?>, _ unit: String) -> some View {
        let points = records.points(measure)
        if let last = points.last {
            Card(title: name, value: figure(last.value, unit)) { LineChart(points: points, unit: unit) }
        }
    }

    private func measures(_ list: [(name: String, text: String)]) -> some View {
        VStack(spacing: 8) { ForEach(list, id: \.name) { Row(name: $0.name, value: $0.text) } }.font(.subheadline)
    }
}

// MARK: parts

private struct Card<Content: View>: View {
    var title: String?
    var detail: String?
    var value: String?
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let title {
                HStack(alignment: .firstTextBaseline) {
                    Text(title).font(.headline).accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 12)
                    if let detail { Text(detail).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.trailing) }
                    if let value { Text(value).font(.system(.title2, design: .rounded).weight(.semibold)) }
                }
            }
            content
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20))
    }
}

private struct Rows<Item: Identifiable, Content: View>: View {
    let items: [Item]
    @ViewBuilder let content: (Item) -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(items) { item in
                if item.id != items.first?.id { Divider() }
                content(item)
            }
        }
    }
}

private struct Row: View {
    let name: String
    let value: String

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(name).foregroundStyle(.secondary)
            Spacer(minLength: 12)
            Text(value).monospacedDigit()
        }
        .accessibilityElement(children: .combine)
    }
}

/// A figure with its name above it.
private struct Tile: View {
    let name: String
    let value: String
    let font: Font

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(name).font(.subheadline).foregroundStyle(.secondary)
            Text(value).font(font).lineLimit(1).minimumScaleFactor(0.5)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

private struct Calories: View {
    let caption: String
    let eaten: String
    let others: [(name: String, value: String)]
    @ScaledMetric(relativeTo: .largeTitle) private var size = 52

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 0) {
                Text(caption).font(.subheadline).foregroundStyle(.secondary)
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(eaten).font(.system(size: size, weight: .bold, design: .rounded)).lineLimit(1).minimumScaleFactor(0.5)
                    Text("kcal").font(.title3.weight(.medium)).foregroundStyle(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            Divider()
            HStack(alignment: .top, spacing: 12) {
                ForEach(others, id: \.name) { Tile(name: $0.name, value: $0.value, font: .system(.title2, design: .rounded).weight(.semibold)) }
            }
        }
    }
}

private struct Nutrients: View {
    let protein, fat, carbs, fiber: Double

    var body: some View {
        HStack(spacing: 14) {
            large("Protein", protein)
            large("Fat", fat)
        }
        Card {
            HStack(spacing: 12) {
                small("Carbs", carbs)
                small("Fiber", fiber)
            }
        }
    }

    private func large(_ name: String, _ value: Double) -> some View {
        Card { Tile(name: name, value: figure(value, "g"), font: .system(.title, design: .rounded).weight(.bold)) }
    }

    private func small(_ name: String, _ value: Double) -> some View {
        Tile(name: name, value: figure(value, "g"), font: .system(.body, design: .rounded).weight(.medium))
    }
}

/// The day against its targets. It looks the same under and over them.
private struct TargetCard: View {
    let rows: [TargetRow]
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        Card(title: "Daily target") {
            VStack(alignment: .leading, spacing: large ? 36 : 20) {
                ForEach(rows) { row in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(row.title).fontWeight(.medium)
                            if !large { Spacer(minLength: 12); rest(row) }
                        }
                        LineOrStack {
                            HStack(alignment: .firstTextBaseline, spacing: 5) {
                                Text(figure(row.eaten)).font(.system(.title2, design: .rounded).weight(.bold))
                                Text(row.ofTarget).foregroundStyle(.secondary)
                            }
                            .lineLimit(1).minimumScaleFactor(0.5)
                        } value: {
                            Text(figure(row.pct, "%")).font(.system(.title2, design: .rounded).weight(.bold))
                        }
                        if large { rest(row) }
                        TargetBar(row: row, size: large ? 1.5 : 1)
                        if let exercise = row.exercise {
                            HStack(alignment: .firstTextBaseline, spacing: 6) {
                                ExercisePiece().frame(width: 18, height: 11)
                                Text(exercise.replacingOccurrences(of: " kcal", with: "\u{A0}kcal")).font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                    }
                    .contentShape(.accessibility, Rectangle())
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(row.spoken)
                }
            }
        }
    }

    private func rest(_ row: TargetRow) -> some View {
        Text(row.rest).font(.subheadline).foregroundStyle(.secondary)
    }
}

/// The target in gray, what exercise adds to it hatched, what was eaten as a thinner line over
/// both, and a mark where the target ends.
private struct TargetBar: View {
    let row: TargetRow
    let size: CGFloat

    var body: some View {
        GeometryReader { box in
            let width = box.size.width, target = width * row.target / row.scale
            ZStack(alignment: .leading) {
                ZStack(alignment: .leading) {
                    Rectangle().fill(Color.target).frame(width: target)
                    if row.extra > 0 { ExercisePiece().frame(width: width * row.budget / row.scale - target).offset(x: target) }
                }
                .frame(width: width, height: 20 * size, alignment: .leading).clipShape(RoundedRectangle(cornerRadius: 4))
                RoundedRectangle(cornerRadius: 2).fill(Color.accent).frame(width: width * row.eaten / row.scale, height: 9 * size)
                Rectangle().fill(Color.primary).frame(width: 3 * size).offset(x: min(max(target - 1.5 * size, 0), width - 3 * size))
            }
        }
        .frame(height: 28 * size)
    }
}

private struct ExercisePiece: View {
    var body: some View {
        Hatch().stroke(Color(.systemGray), lineWidth: 1.5).clipped()
            .overlay(Rectangle().strokeBorder(Color(.systemGray), lineWidth: 1))
    }

    private struct Hatch: Shape {
        func path(in rect: CGRect) -> Path {
            Path { path in
                for x in stride(from: rect.minX - rect.height, to: rect.maxX, by: 6) {
                    path.move(to: CGPoint(x: x, y: rect.maxY))
                    path.addLine(to: CGPoint(x: x + rect.height, y: rect.minY))
                }
            }
        }
    }
}

/// How much of the calories comes from each nutrient.
private struct SplitCard: View {
    let split: DayRecords.Split
    @ScaledMetric private var shareWidth = 44

    var body: some View {
        let parts = [("Protein", split.proteinPct, split.proteinKcal, Color.protein), ("Fat", split.fatPct, split.fatKcal, Color.fat),
                     ("Carbs", split.carbsPct, split.carbsKcal, Color.carbs)]
        Card(title: "Calories by nutrient") {
            GeometryReader { box in
                let shown = parts.filter { $0.1 > 0 }
                let width = box.size.width - 2 * CGFloat(shown.count - 1), whole = shown.map(\.1).reduce(0, +)
                HStack(spacing: 2) {
                    ForEach(shown, id: \.0) { Rectangle().fill($0.3).frame(width: width * $0.1 / whole) }
                }
            }
            .frame(height: 14).clipShape(RoundedRectangle(cornerRadius: 4)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 8) {
                ForEach(parts, id: \.0) { name, share, kcal, color in
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Circle().fill(color).frame(width: 9, height: 9).accessibilityHidden(true)
                        LineOrStack {
                            Text(name).foregroundStyle(.secondary)
                        } value: {
                            HStack(alignment: .firstTextBaseline, spacing: 8) {
                                if let kcal { Text(figure(kcal, "kcal")).fontWeight(.semibold) }
                                Text(figure(share, "%")).fontWeight(kcal == nil ? .semibold : .regular)
                                    .frame(minWidth: shareWidth, alignment: .trailing)
                            }
                            .monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }
}

/// A name with its value at the end of the line, or below it when the text is very large.
private struct LineOrStack<Name: View, Value: View>: View {
    @ViewBuilder let name: Name
    @ViewBuilder let value: Value
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        if textSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 2) { name; value }
        } else {
            HStack(alignment: .firstTextBaseline) { name; Spacer(minLength: 12); value.layoutPriority(1) }
        }
    }
}

/// The weight and, beside it, how it changed; a tap shows since when.
private struct WeightCard: View {
    let day: DayRecords
    let weight: DayRecords.Weight
    @State private var showsSince = false

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 4) {
                Text("Weight").font(.subheadline).foregroundStyle(.secondary)
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: 14) { figures }
                    VStack(alignment: .leading, spacing: 8) { figures }
                }
                if showsSince, let since = day.weightSince { Text(since).font(.footnote).foregroundStyle(.secondary) }
            }
        }
        .contentShape(Rectangle())
        .onTapGesture { showsSince.toggle() }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(day.weightSpoken ?? "")
    }

    @ViewBuilder private var figures: some View {
        Text(figure(weight.value, weight.unit)).font(.system(.title, design: .rounded).weight(.bold)).lineLimit(1)
        if let change = day.weightChange {
            HStack(alignment: .firstTextBaseline, spacing: 5) {
                Image(systemName: change.symbol)
                Text(figure(abs(change.value), weight.unit)).lineLimit(1)
            }
            .font(.system(.title2, design: .rounded).weight(.bold))
            .padding(.horizontal, 12).padding(.vertical, 5)
            .background(Color(.tertiarySystemFill), in: Capsule())
        }
    }
}

private struct RecordRow: View {
    let name: String
    let kcal: String
    let detail: [String]

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            LineOrStack { Text(name) } value: { Text(kcal).fontWeight(.semibold).monospacedDigit() }
            if !detail.isEmpty { Text(detail.joined(separator: " · ")).font(.footnote).foregroundStyle(.secondary) }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct DayRow: View {
    let entry: PeriodRecords.Entry

    var body: some View {
        if entry.hasRecords {
            let totals = entry.totals
            VStack(alignment: .leading, spacing: 6) {
                Text(entry.date.text()).font(.subheadline.weight(.semibold))
                HStack(alignment: .top, spacing: 6) {
                    cell("Eaten", totals.kcalEaten)
                    cell("Burned", totals.kcalBurned)
                    cell("Net", totals.kcalNet)
                    cell("Protein", totals.proteinG)
                    cell("Fat", totals.fatG)
                }
                Text("Carbs \(figure(totals.carbsG)) · Fiber \(figure(totals.fiberG))")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
        } else {
            HStack {
                Text(entry.date.text())
                Spacer()
                Text("–").accessibilityLabel("No food or exercise records")  // the day may still have a weight
            }
            .font(.subheadline).foregroundStyle(.secondary)
            .accessibilityElement(children: .combine)
        }
    }

    private func cell(_ name: String, _ value: Double) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(figure(value)).font(.system(.callout, design: .rounded).weight(.semibold))
            Text(name).font(.caption2).foregroundStyle(.secondary)
        }
        .lineLimit(1).minimumScaleFactor(0.6)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A small line over time, between the lowest and highest value. Its first and last points are named;
/// every value also stands as text beside it.
private struct LineChart: View {
    let points: [Point]
    let unit: String

    var body: some View {
        VStack(spacing: 4) {
            if let first = points.first, let last = points.last, points.count > 1 {
                HStack {
                    Text(figure(first.value, unit))
                    Spacer()
                    Text(figure(last.value, unit))
                }
            }
            GeometryReader { box in
                let places = places(in: box.size)
                Path { $0.addLines(places) }.stroke(Color.trend, style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
                ForEach(places.indices, id: \.self) { at in
                    Circle().fill(Color.trend).frame(width: 8, height: 8)
                        .padding(2).background(Color(.secondarySystemGroupedBackground), in: Circle())
                        .position(places[at])
                }
            }
            .frame(height: 64)
            if let first = points.first, let last = points.last {
                HStack {
                    Text(first.date.text(year: true))
                    Spacer()
                    if points.count > 1 { Text(last.date.text(year: true)) }
                }
            }
        }
        .font(.caption).foregroundStyle(.secondary)
        .accessibilityElement(children: .combine)
    }

    private func places(in size: CGSize) -> [CGPoint] {
        guard let first = points.first?.date.noon, let last = points.last?.date.noon,
              let low = points.map(\.value).min(), let high = points.map(\.value).max() else { return [] }
        let edge = 6.0, span = last.timeIntervalSince(first)
        return points.map { point in
            CGPoint(x: edge + (span > 0 ? point.date.noon.timeIntervalSince(first) / span * (size.width - 2 * edge) : 0),
                    y: high > low ? edge + (high - point.value) / (high - low) * (size.height - 2 * edge) : size.height / 2)
        }
    }
}

private struct NoRecords: View {
    var body: some View {
        ContentUnavailableView("No records", systemImage: "fork.knife", description: Text("What you log in a chat appears here."))
            .padding(.top, 60)
    }
}

private struct NoFoodOrExercise: View {
    var body: some View {
        Card { Text("No food or exercise records").foregroundStyle(.secondary) }
    }
}

private extension Color {
    static func pair(_ light: Int, _ dark: Int) -> Color {
        Color(UIColor {
            let hex = $0.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(hex >> 16) / 255, green: CGFloat(hex >> 8 & 0xFF) / 255, blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
        })
    }
    // Told apart also with the common color vision deficiencies, on a card in either appearance.
    static let protein = pair(0x257DE0, 0x338CED)
    static let fat = pair(0xF47230, 0xE76624)
    static let carbs = pair(0x00B894, 0x00A888)
    static let trend = protein
    static let target = pair(0xC7C7CC, 0x636366)
}

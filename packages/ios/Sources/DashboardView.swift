// The dashboard: its four views, of which Week is in WeekView.swift. Order and size follow what matters most: on a day the
// calories, the weight and the targets, over a period calories, protein and fat, then carbs and fiber.
import SwiftUI

struct DashboardScreen: View {
    @State private var model: DashboardModel
    @State private var selected: String?  // a slice of the day's calories, a step of the day or its weight, until anything else is tapped
    @Environment(\.scenePhase) private var phase
    @Environment(\.verticalSizeClass) private var height
    @Environment(AppModel.self) private var app

    init(api: AgentAPI) { _model = State(initialValue: DashboardModel(api: api)) }

    var body: some View {
        NavigationStack {
            ScrollViewReader { page in
                ScrollView {
                    VStack(spacing: 14) {
                        if isLow { bar }
                        if let problem = model.problem {
                            Label { Text(problem.message) } icon: {
                                Image(systemName: problem.recordsRefused ? "exclamationmark.triangle" : "wifi.exclamationmark").foregroundStyle(.orange)
                            }
                                .font(.footnote)
                                .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 4)
                            if model.answer == nil { Button("Try again") { Task { await model.load() } }.buttonStyle(.borderedProminent) }
                        }
                        switch model.answer {
                        case .day(let day): DayPage(day: day, selected: $selected)
                        case .week(let week): WeekPage(week: week, selected: $selected, open: model.open)
                        case .period(let period): PeriodPage(period: period)
                        case .scans(let scans): ScansPage(records: scans)
                        case nil: if model.problem == nil { ProgressView().padding(.top, 80) }
                        }
                    }
                    .padding(.horizontal, 16).padding(.top, 12).padding(.bottom, 24)
                    .frame(maxWidth: 760)
                    .frame(maxWidth: .infinity)
                    .id("top")
                }
                .id(model.request)  // each view, and each period in it, opens at its top
                // The system's own way to the top does nothing after the page was scrolled to the head of a card.
                .onChange(of: app.pressesForTop) { withAnimation { page.scrollTo("top", anchor: .top) } }
                .environment(model).environment(\.page, page)
                .safeAreaInset(edge: .top, spacing: 0) { if !isLow { pinned } }
            }
            .background(Color(.systemGroupedBackground))
            // What a slice, its name or a button does not take, also beside and below the cards. The shape goes on beyond the safe
            // area, as the page does: nothing outside it takes a tap, such as a switch at the height of the floating tab bar.
            .contentShape(Rectangle().inset(by: -200))
            .onTapGesture { selected = nil }
            // In a task of its own: redrawing during the pull would cancel the read.
            .refreshable { await Task { await model.load() }.value }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    Picker("View", selection: $model.page) {
                        ForEach(DashboardModel.Page.allCases, id: \.self) { Text($0.rawValue) }
                    }
                    .pickerStyle(.segmented)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("New chat", systemImage: "square.and.pencil") { app.startChat() }
                }
            }
        }
        // On coming back from the chats, but not when the app returns to the front.
        .onAppear { model.moveToToday() }
        .onDisappear { selected = nil; model.leaveUnitProblem() }
        .onChange(of: model.request) { selected = nil; model.leaveUnitProblem() }
        .onChange(of: model.answer) { selected = nil }  // read again, a place in the order may be another one's
        // Read on opening a view, and on coming back to this tab or to the app.
        .task(id: Watching(request: model.request, active: phase == .active)) {
            if phase == .active { await model.load() }
        }
    }

    private struct Watching: Equatable {
        let request: DashboardModel.Request
        let active: Bool
    }

    private var isLow: Bool { height == .compact }  // an iPhone on its side

    /// The days that are shown and the ways to others. They stay in place over the page, but on a low screen, of which they
    /// would take half, they scroll away with it.
    @ViewBuilder private var pinned: some View {
        if model.page != .scans || model.profileName != nil {
            bar.padding(.horizontal, 16).padding(.top, 4).padding(.bottom, 10)
                .frame(maxWidth: 760).frame(maxWidth: .infinity)
                .background(Color(.systemGroupedBackground), ignoresSafeAreaEdges: .top)
                .overlay(alignment: .bottom) { Divider() }
        }
    }

    /// Like the system's bars it grows less than the page with the largest text, of which it would take half the screen.
    private var bar: some View {
        VStack(spacing: 2) {
            if let name = model.profileName { Text(name).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            header
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
    }

    @ViewBuilder private var header: some View {
        switch model.page {
        case .day:
            HStack {
                step("Previous day", "chevron.left") { model.move(-1) }
                Spacer()
                if let title = model.day == model.today ? "Today" : model.day == model.today.adding(-1) ? "Yesterday" : nil {
                    Heading(title: title, detail: model.day.full)
                } else {
                    WayBack(dates: model.day.full) { model.moveToToday() }
                }
                Spacer()
                step("Next day", "chevron.right") { model.move(1) }
            }
        case .week: week
        case .month: Heading(title: "Last 30 days", detail: "\(model.today.adding(-29).text()) – \(model.today.text())")
        case .scans: EmptyView()  // its name comes with the switch of the weight unit
        }
    }

    /// Between the arrows the server's name for the range over its dates, or its dates over the way back.
    private var week: some View {
        let week = model.weekShown, kind = model.weekKind
        let dates = week.map { $0.start.text(to: $0.end, seen: model.today) }
        return VStack(spacing: 3) {
            HStack {
                step("Previous \(kind.step)", "chevron.left") { model.move(weeks: -1) }
                Spacer()
                if let title = week.map(\.title) ?? (model.isCurrentWeek ? kind.current : nil) {
                    Heading(title: title, detail: dates ?? " ")
                } else {
                    WayBack(dates: dates ?? " ") { model.moveToToday() }
                }
                Spacer()
                step("Next \(kind.step)", "chevron.right") { model.move(weeks: 1) }.disabled(model.isCurrentWeek)
            }
            SmallSwitch(name: "Days of the week", options: WeekKind.allCases.map { ($0, $0.name) }, chosen: kind) { model.choose($0) }
        }
    }

    private func step(_ name: String, _ symbol: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.body.weight(.semibold)).frame(width: 44, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(name)
    }
}

extension EnvironmentValues {
    /// Scrolls the page.
    @Entry var page: ScrollViewProxy?
}

/// A switch as small as its words, which takes a tap within 44 points: a little above it, and the gap below it.
private struct SmallSwitch<Value: Hashable>: View {
    let name: String
    let options: [(value: Value, text: String)]
    let chosen: Value
    let choose: (Value) -> Void
    private let above = 5.0, below = 15.0

    var body: some View {
        HStack(spacing: 0) {
            ForEach(options, id: \.value) { option in
                Button { choose(option.value) } label: {
                    ZStack {
                        ForEach(options, id: \.value) { Text($0.text).fontWeight(.semibold).hidden() }  // all as wide as the widest
                        Text(option.text).fontWeight(option.value == chosen ? .semibold : .medium)
                            .foregroundStyle(option.value == chosen ? .primary : .secondary)
                    }
                    .font(.footnote).lineLimit(1).minimumScaleFactor(0.7).padding(.horizontal, 12).padding(.vertical, 2)
                    .background(option.value == chosen ? Color.chosen : .clear, in: RoundedRectangle(cornerRadius: 6))
                    .padding(2).padding(.top, above).padding(.bottom, below).contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityAddTraits(option.value == chosen ? .isSelected : [])
            }
        }
        .background { RoundedRectangle(cornerRadius: 8).fill(Color(.tertiarySystemFill)).padding(.top, above).padding(.bottom, below) }
        .padding(.top, -above).padding(.bottom, -below)
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
        .accessibilityElement(children: .contain).accessibilityLabel(name)
    }
}

/// The dates of another day or week over the way back to the one with today.
private struct WayBack: View {
    let dates: String
    let back: () -> Void

    var body: some View {
        VStack(spacing: 2) {
            Text(dates).font(.headline).multilineTextAlignment(.center)
                .accessibilityAddTraits(.isHeader).accessibilitySortPriority(1)  // the way back reaches higher
            Button(action: back) {
                // 44 points high, over the dates and not over what is below.
                Text("Today").padding(.top, 24).padding(.bottom, 2).padding(.horizontal, 20).contentShape(Rectangle())
            }
            .font(.subheadline).padding(.top, -24).padding(.bottom, -2).padding(.horizontal, -20)
        }
        .frame(minHeight: 48).accessibilityElement(children: .contain)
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
        .multilineTextAlignment(.center)
        .frame(minHeight: 48)
        .accessibilityElement(children: .combine).accessibilityAddTraits(.isHeader)
    }
}

// MARK: views

private struct DayPage: View {
    let day: DayRecords
    @Binding var selected: String?

    var body: some View {
        if day.isEmpty && day.targets.isEmpty {
            WeightCard(day: day, selected: $selected, alone: true)  // for its switch
            NoRecords()
        } else {
            TopRow {
                CaloriesCard(day: day, selected: $selected)
                WeightCard(day: day, selected: $selected)
            }
            .zIndex(1)  // what a tap says may reach over the next card
            rest
        }
    }

    /// For the cards that also do something of their own with a tap; the page has the same for all else.
    private var deselect: some Gesture { TapGesture().onEnded { selected = nil } }

    @ViewBuilder private var rest: some View {
        if !day.nutrientTargets.isEmpty { TargetsCard(rows: day.nutrientTargets).simultaneousGesture(deselect) }
        if day.hasRecords { EnergyCard(day: day, selected: $selected) }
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

/// Its lists run newest first; the chart runs left to right in time.
private struct PeriodPage: View {
    let period: PeriodRecords

    var body: some View {
        if period.isEmpty {
            weight  // for its switch
            NoRecords()
        } else {
            if let averages = period.averages {
                Text("Average per day over \(period.daysWithRecords) \(period.daysWithRecords == 1 ? "day" : "days") with records")
                    .font(.subheadline).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 4)
                Calories(caption: "Calories eaten", eaten: figure(averages.kcalEaten),
                         exercise: figure(averages.kcalBurned, "kcal"))
                Nutrients(protein: averages.proteinG, fat: averages.fatG, carbs: averages.carbsG, fiber: averages.fiberG)
            } else { NoFoodOrExercise() }
            weight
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
        return Card {
            UnitHead { Text("Weight").font(.headline).accessibilityAddTraits(.isHeader) }
            if let change = trend.change { Text("Change \(figure(change, unit))").font(.footnote).foregroundStyle(.secondary) }
            if trend.points.isEmpty { Text("No weigh-in").font(.subheadline).foregroundStyle(.secondary) } else {
                LineChart(points: trend.points, unit: unit)
                VStack(spacing: 6) {
                    ForEach(trend.points.reversed(), id: \.date) { Row(name: $0.date.text(), value: figure($0.value, unit)) }
                }
                .font(.subheadline)
            }
        }
    }
}

private struct ScansPage: View {
    let records: ScanRecords

    var body: some View {
        UnitHead { Text("Body scans").font(.title3.bold()).accessibilityAddTraits(.isHeader) }.padding(.horizontal, 4).padding(.vertical, 8)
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

struct Card<Content: View>: View {
    var title: String?
    var detail: String?
    var value: String?
    var fills = false  // as high as offered
    var side = 16.0
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let title {
                let name = Text(title).font(.headline).accessibilityAddTraits(.isHeader)
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) { name; Spacer(minLength: 12); figures }
                    VStack(alignment: .leading, spacing: 2) { name; figures }
                }
            }
            content
        }
        .padding(.horizontal, side).padding(.vertical, 16)
        .frame(maxWidth: .infinity, maxHeight: fills ? .infinity : nil, alignment: .topLeading)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20))
    }

    @ViewBuilder private var figures: some View {
        if let detail { Text(detail).font(.footnote).foregroundStyle(.secondary) }
        if let value { Text(value).font(.system(.title2, design: .rounded).weight(.semibold)) }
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
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let line = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2)) : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: 12))
        line {
            Text(name).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading)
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
    let exercise: String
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
            Tile(name: "Exercise", value: exercise, font: .system(.title2, design: .rounded).weight(.semibold))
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

/// The calories, wider, above all on an iPad, and the weight side by side and equally high; below each other when the text is very large.
private struct TopRow<Content: View>: View {
    @ViewBuilder let content: Content
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let row = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 14)) : AnyLayout(SideBySide())
        row { content }
    }

    private struct SideBySide: Layout {
        private let gap = 12.0

        private func widths(_ whole: CGFloat) -> [CGFloat] {
            let first = whole < 480 ? 11.0 / 21 : 0.6
            return [(whole - gap) * first, (whole - gap) * (1 - first)]
        }

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let whole = proposal.replacingUnspecifiedDimensions().width
            let heights = zip(subviews, widths(whole)).map { $0.sizeThatFits(.init(width: $1, height: nil)).height }
            return CGSize(width: whole, height: heights.max() ?? 0)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            var x = bounds.minX
            for (view, width) in zip(subviews, widths(bounds.width)) {
                view.place(at: CGPoint(x: x, y: bounds.minY), proposal: .init(width: width, height: bounds.height))
                x += width + gap
            }
        }
    }
}

private let ringSize = 164.0

/// What the calories eaten are made of and, with a budget, what is left of it. A tapped slice shows its figures in the middle.
private struct CaloriesCard: View {
    let day: DayRecords
    @Binding var selected: String?
    @State private var showsSum = false
    @Environment(\.dynamicTypeSize) private var textSize
    @ScaledMetric(relativeTo: .largeTitle) private var dot = 8

    var body: some View {
        let large = textSize.isAccessibilitySize
        Card(fills: true, side: large ? 16 : 12) {
            VStack(alignment: .leading, spacing: 10) {
                Text(day.budget?.title ?? "Calories eaten").font(.headline).lineLimit(1).minimumScaleFactor(0.7).accessibilityHidden(true)
                    .frame(minHeight: textSize > .large ? 0 : 28)  // on one line with the weight's, which has the switch beside it
                Donut(parts: day.calories, selected: $selected, thickness: large ? 34 : 22) { middle }
                    .frame(maxWidth: large ? 280 : ringSize).frame(maxWidth: .infinity)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(day.budget?.spoken ?? "Calories eaten, \(figure(day.totals.kcalEaten, "kcal"))")
                if let budget = day.budget { status(budget).accessibilityHidden(true) }
                if !day.calories.slices.isEmpty { legend }
            }
        }
    }

    @ViewBuilder private var middle: some View {
        let slice = day.calories.slices.first { $0.name == selected }, large = textSize.isAccessibilitySize
        VStack(spacing: 0) {
            if let slice {
                Text(slice.title).font(.footnote.weight(.medium)).foregroundStyle(.secondary)
                Text(figure(slice.kcal, "kcal")).font(.system(.title3, design: .rounded).weight(.bold))
                Text(day.calories.share(slice).replacingOccurrences(of: "of calories", with: "of\ncalories"))
                    .font(.caption).foregroundStyle(.secondary).lineLimit(2)
                    .padding(.horizontal, day.calories.whole == "eaten" ? 10 : 0)  // two lines reach where the ring is narrower
            } else {
                Text(figure(day.totals.kcalEaten)).font(.system(.title, design: .rounded).weight(.bold))
                Text("kcal").font(.caption).foregroundStyle(.secondary).padding(.horizontal, 4)
            }
        }
        .lineLimit(1).minimumScaleFactor(0.4).multilineTextAlignment(.center)
        // What the ring has room for.
        .dynamicTypeSize(...(slice == nil ? .accessibility3 : large ? .accessibility1 : .xLarge))
    }

    /// Both lines begin behind the dot.
    private func status(_ budget: TargetRow) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Circle().fill(Color.level(budget.level)).frame(width: dot + 1, height: dot + 1).alignmentGuide(.firstTextBaseline) { $0[.bottom] }
            VStack(alignment: .leading, spacing: 2) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: 4) { share(budget); whole(budget) }
                    VStack(alignment: .leading, spacing: 2) { share(budget); whole(budget) }
                }
                quiet(budget.rest).font(.footnote).minimumScaleFactor(0.5)
            }
        }
        .lineLimit(1)
    }

    private func share(_ budget: TargetRow) -> some View {
        Text(figure(budget.pct, "%")).font(.system(.title3, design: .rounded).weight(.bold))
    }

    /// The budget; if exercise added to it, dots below it say that a tap shows how much.
    private func whole(_ budget: TargetRow) -> some View {
        Text("of \(Text(figure(budget.budget, budget.unit)).underline(budget.sum != nil, pattern: .dot))")
            .font(.footnote).foregroundStyle(.secondary).minimumScaleFactor(0.5)
            .overlay {
                if let sum = budget.sum {
                    Color.clear.contentShape(Rectangle().inset(by: -12))
                        .onTapGesture { selected = nil; showsSum = true }
                        .popover(isPresented: $showsSum) { Bubble(text: sum) }
                }
            }
    }

    /// In two columns, the first under the dot above.
    private var legend: some View {
        let slices = day.calories.slices
        return Grid(alignment: .leading, horizontalSpacing: 0, verticalSpacing: 0) {
            ForEach(Array(stride(from: 0, to: slices.count, by: 2)), id: \.self) { first in
                GridRow { ForEach(slices[first..<min(first + 2, slices.count)]) { key($0).frame(maxWidth: .infinity, alignment: .leading) } }
            }
        }
        .padding(.vertical, -6)
    }

    private func key(_ slice: CalorieParts.Slice) -> some View {
        Button { selected = selected == slice.name ? nil : slice.name } label: {
            HStack(spacing: 6) {
                Circle().fill(Color.part(slice.name)).frame(width: dot + 1, height: dot + 1)
                Text(slice.title).font(.footnote).lineLimit(1).minimumScaleFactor(0.7).fontWeight(selected == slice.name ? .semibold : .regular)
            }
            .padding(.vertical, 9).padding(.trailing, 6).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(day.calories.spoken(slice))
        .accessibilityAddTraits(selected == slice.name ? .isSelected : [])
    }
}

/// A ring of slices from the top on, gray when there are none, with something in its middle.
private struct Donut<Middle: View>: View {
    let parts: CalorieParts
    @Binding var selected: String?
    let thickness: CGFloat
    @ViewBuilder let middle: Middle

    private let growth = RingPiece.growth

    var body: some View {
        let ends = parts.ends, selected = parts.slices.contains { $0.name == selected } ? selected : nil
        ZStack {
            if parts.slices.count < 2 {
                Circle().inset(by: growth).strokeBorder(Color.part(parts.slices.first?.name ?? "left"), lineWidth: thickness)
            } else {
                ForEach(Array(parts.slices.enumerated()), id: \.element.id) { at, slice in
                    let shape = RingPiece(start: at > 0 ? ends[at - 1] : 0, end: ends[at], thickness: thickness,
                                      inset: selected == slice.name ? 0 : growth)
                    // The stroke rounds the corners.
                    ZStack { shape.fill(); shape.stroke(style: StrokeStyle(lineWidth: 2 * RingPiece.corner, lineJoin: .round)) }
                        .foregroundStyle(Color.part(slice.name))
                        .compositingGroup().opacity(selected == nil || selected == slice.name ? 1 : 0.35)
                }
            }
            middle.padding(thickness + growth + 6)
        }
        .aspectRatio(1, contentMode: .fit)
        .overlay {
            GeometryReader { box in
                Color.clear.contentShape(Rectangle()).gesture(SpatialTapGesture().onEnded { tap in
                    let x = tap.location.x - box.size.width / 2, y = tap.location.y - box.size.height / 2
                    let from = hypot(x, y), edge = box.size.width / 2
                    let place = (atan2(x, -y) / (2 * .pi) + 1).truncatingRemainder(dividingBy: 1)
                    let hit = from <= edge && from >= edge - growth - thickness - 8 ? parts.slice(at: place)?.name : nil
                    self.selected = hit == self.selected ? nil : hit
                })
            }
        }
        .animation(.snappy(duration: 0.2), value: selected)
    }
}

/// A slice with an even gap to its neighbours.
private struct RingPiece: Shape {
    let start, end: Double
    let thickness: CGFloat
    var inset: CGFloat
    static let corner = 2.5, gap = 2.0, growth = 4.0  // how far a selected slice stands out

    var animatableData: CGFloat { get { inset } set { inset = newValue } }

    func path(in rect: CGRect) -> Path {
        let center = CGPoint(x: rect.midX, y: rect.midY)
        let outer = min(rect.width, rect.height) / 2 - inset - Self.corner
        let inner = min(rect.width, rect.height) / 2 - Self.growth - thickness + Self.corner
        func angles(_ radius: CGFloat) -> (Angle, Angle) {
            let from = start * 2 * .pi, to = end * 2 * .pi
            let off = min((Self.corner + Self.gap / 2) / radius, (to - from) / 2 - 0.001)
            return (.radians(from + off - .pi / 2), .radians(to - off - .pi / 2))
        }
        return Path { path in
            let (a, b) = angles(outer), (c, d) = angles(inner)
            path.addArc(center: center, radius: outer, startAngle: a, endAngle: b, clockwise: false)
            path.addArc(center: center, radius: inner, startAngle: d, endAngle: c, clockwise: true)
            path.closeSubpath()
        }
    }
}

/// The targets for nutrients, each with its share, what it is a share of, and a bar.
private struct TargetsCard: View {
    let rows: [TargetRow]
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        Card(title: "Daily targets") {
            if rows.count == 1, !textSize.isAccessibilitySize {
                HStack(spacing: 8) {
                    name(rows[0])
                    share(rows[0], beside: true)
                    TargetBar(row: rows[0], height: 8).padding(.leading, 6)
                }
                .accessibilityElement(children: .ignore).accessibilityLabel(rows[0].spokenShare)
            } else {
                grid(columns: textSize > .xLarge ? 2 : 4)
            }
        }
    }

    private func grid(columns: Int) -> some View {
        Grid(horizontalSpacing: 14, verticalSpacing: 14) {
            ForEach(Array(stride(from: 0, to: rows.count, by: columns)), id: \.self) { first in
                GridRow {
                    ForEach(rows[first..<min(first + columns, rows.count)]) { row in
                        VStack(alignment: .leading, spacing: 3) {
                            name(row)
                            share(row, beside: min(columns, rows.count) == 2 && !textSize.isAccessibilitySize)
                            TargetBar(row: row, height: textSize.isAccessibilitySize ? 12 : 8).padding(.top, 3)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityElement(children: .ignore).accessibilityLabel(row.spokenShare)
                    }
                }
            }
        }
    }

    private func name(_ row: TargetRow) -> some View {
        Text(row.title).font(.footnote).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.7)
    }

    /// "50% of 130 g", beside each other as one text, which shrinks evenly.
    @ViewBuilder private func share(_ row: TargetRow, beside: Bool) -> some View {
        let percentage = Text(figure(row.pct, "%")).font(.system(.body, design: .rounded).weight(.bold))
        let target = Text(row.ofBudget).font(.caption).foregroundStyle(.secondary)
        Group {
            if beside { Text("\(percentage) \(target)") } else { VStack(alignment: .leading, spacing: 0) { percentage; target } }
        }
        .lineLimit(1).minimumScaleFactor(0.5)
    }
}

/// How much was eaten of the target; the whole fill has the color of that share.
private struct TargetBar: View {
    let row: TargetRow
    let height: CGFloat

    var body: some View {
        Capsule().fill(Color.track).frame(height: height).overlay(alignment: .leading) {
            GeometryReader { box in
                if row.eaten > 0 {
                    Capsule().fill(Color.level(row.level)).frame(width: max(box.size.width * row.fraction, height))
                }
            }
        }
    }
}

/// What was eaten and burned: always the chart, and when unfolded the records behind it.
private struct EnergyCard: View {
    let day: DayRecords
    @Binding var selected: String?
    @AppStorage("showRecords") private var open = false
    @ScaledMetric(relativeTo: .subheadline) private var unit = 14.0

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 10) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: 0) { title; Spacer(minLength: 12); net }
                    VStack(alignment: .leading, spacing: 2) { title; net }
                }
                .opacity(day.flow.flatMap { FlowChart.shown(selected, in: $0) } == nil ? 1 : 0)  // what a tap says stands in its place
                if let flow = day.flow, !flow.steps.isEmpty {
                    FlowChart(flow: flow, selected: $selected).id(day.date)  // each day from its start
                }
            }
            Button { withAnimation(.snappy(duration: 0.25)) { open.toggle() } } label: {
                HStack {
                    Text(day.counts).font(.subheadline)
                    Spacer(minLength: 12)
                    Image(systemName: "chevron.down").font(.footnote.weight(.semibold)).rotationEffect(.degrees(open ? 180 : 0))
                }
                .foregroundStyle(.secondary).padding(.vertical, 12).contentShape(Rectangle())
            }
            .buttonStyle(.plain).padding(.vertical, -8).simultaneousGesture(deselect)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(day.counts).accessibilityValue(open ? "Expanded" : "Collapsed")
            .accessibilityAddTraits(.isButton)
            if open { records }
        }
    }

    private var deselect: some Gesture { TapGesture().onEnded { selected = nil } }

    private var title: some View { Text("Eaten and burned").font(.headline).accessibilityAddTraits(.isHeader) }

    @ViewBuilder private var net: some View {
        if let net = day.flow?.net?.kcal {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(signed(net)).font(.system(.title3, design: .rounded).weight(.semibold)).monospacedDigit()
                Text("kcal net").font(.system(size: unit)).foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .ignore).accessibilityLabel("Net \(signed(net, "kcal"))")
        }
    }

    @ViewBuilder private var records: some View {
        if !day.otherNutrients.isEmpty { NutrientLine(parts: day.otherNutrients) }
        VStack(spacing: 8) {
            if !day.food.isEmpty { EntryPanel(kind: "food", title: "Food", kcal: day.totals.kcalEaten, items: day.food) }
            if !day.exercise.isEmpty { EntryPanel(kind: "exercise", title: "Exercise", kcal: -day.energy.exercise, items: day.exercise) }
        }
        .padding(.horizontal, -8).padding(.bottom, -8)  // some of the card's own edge, for the names
    }
}

/// The day step by step. Where it does not fit, it scrolls sideways; a tap on a column shows what it was.
private struct FlowChart: View {
    let flow: Flow
    @Binding var selected: String?
    @State private var offset = 0.0
    @State private var opened: Double?  // where it stood with the detail open
    @Environment(\.dynamicTypeSize) private var textSize

    /// How much larger than usual the values' font is. A scaled 1 would be rounded to thirds.
    private var scale: Double {
        UIFont.preferredFont(forTextStyle: .caption1, compatibleWith: UITraitCollection(preferredContentSizeCategory: UIContentSizeCategory(textSize))).pointSize / 12
    }

    private var shown: Int? { Self.shown(selected, in: flow) }
    static func shown(_ selected: String?, in flow: Flow) -> Int? { flow.columns.indices.first { id($0) == selected } }
    private static func id(_ at: Int) -> String { "step \(at)" }

    var body: some View {
        HighEnough(above: FlowLayout.above * scale + FlowLayout.below) {
            GeometryReader { box in
                // Without the figure where the same one over the chart is near.
                let word = [flow.net?.title, FlowLayout.isWide(box.size.width) ? flow.net.map { signed($0.kcal) } : nil].compactMap { $0 }.joined(separator: " ")
                let layout = FlowLayout(flow, width: box.size.width, word: width(of: word), scale: scale)
                ScrollViewReader { chart in
                    ScrollView(.horizontal, showsIndicators: false) {
                        ZStack(alignment: .topLeading) {
                            drawing(layout, word).accessibilityHidden(true)
                            HStack(alignment: .top, spacing: 0) {
                                ForEach(flow.columns.indices, id: \.self) { at in
                                    column(at, layout) { show(at, chart, layout.cut(at, in: box.size.width, scrolled: offset)) }
                                        // With room for a faded edge, which the column is then clear of, or for the mark after it.
                                        .background { Color.clear.id(Self.id(at)).padding(.leading, -FlowLayout.fade).padding(.trailing, -after(at, layout)) }
                                }
                                if let net = flow.net {
                                    Color.clear.frame(width: layout.end - layout.column(flow.columns.count), height: layout.above + layout.plot)
                                        .accessibilityElement().accessibilityLabel(net.spoken)
                                }
                            }
                            .padding(.leading, layout.column(0))
                        }
                        .onGeometryChange(for: Double.self) { -$0.frame(in: .scrollView(axis: .horizontal)).minX } action: { moved(to: $0) }
                    }
                    .scrollBounceBehavior(.basedOnSize, axes: .horizontal)
                }
                .mask {
                    HStack(spacing: 0) {
                        edge(faded: layout.scrolls && offset > 1, .leading)
                        Color.black
                        edge(faded: layout.scrolls && offset + box.size.width < layout.end - 1, .trailing)
                    }
                }
                .overlay {
                    if let shown {
                        Over(middle: layout.column(shown) + layout.share / 2 - offset) {
                            Said(text: tied(flow.columns[shown].detail)).id("detail \(shown)")
                        }
                        .allowsHitTesting(false).accessibilityHidden(true)
                    }
                }
                .onChange(of: box.size) { if shown != nil { selected = nil } }  // turned, or another text size
            }
            type(nil, "A").hidden()  // as high as every type
        }
    }

    private func after(_ at: Int, _ layout: FlowLayout) -> Double {
        at + 1 < flow.columns.count ? FlowLayout.fade : layout.end - layout.column(at + 1)
    }

    /// Brings a column into view first, because scrolling closes its detail.
    private func show(_ at: Int, _ chart: ScrollViewProxy, _ cut: FlowLayout.Side?) {
        opened = nil
        if shown == at { selected = nil } else {
            if let cut { chart.scrollTo(Self.id(at), anchor: cut == .before ? .leading : .trailing) }
            selected = Self.id(at)
        }
    }

    private func moved(to place: Double) {
        offset = place
        guard shown != nil else { return }
        if let opened, abs(place - opened) > 1 { selected = nil } else if opened == nil { opened = place }
    }

    /// Of the word beside the mark, in its font.
    private func width(of word: String) -> Double {
        (word as NSString).size(withAttributes: [.font: UIFont.monospacedDigitSystemFont(ofSize: 12 * scale, weight: .semibold)]).width
    }

    private func edge(faded: Bool, _ side: UnitPoint) -> some View {
        LinearGradient(colors: [.black.opacity(faded ? 0 : 1), .black], startPoint: side, endPoint: side == .leading ? .trailing : .leading)
            .frame(width: FlowLayout.fade)
    }

    private func drawing(_ layout: FlowLayout, _ word: String) -> some View {
        func line(_ level: Double, from: Double, to: Double) -> Path {
            Path { $0.move(to: CGPoint(x: from, y: layout.y(level))); $0.addLine(to: CGPoint(x: to, y: layout.y(level))) }
        }
        let steps = flow.columns, end = layout.end + layout.column(0)
        return ZStack {
            // One see-through color over all lines, which does not get darker where two lie on each other.
            Color.secondary.mask {
                ZStack {
                    line(0, from: 0, to: end).stroke(lineWidth: 1).opacity(0.5)
                    ForEach(steps.indices, id: \.self) { at in
                        if at + 1 < steps.count || flow.net != nil {
                            // On through a column without a bar.
                            line(steps[at].to, from: layout.edge(at) + (steps[at].kcal == 0 ? 0 : layout.bar), to: at + 1 < steps.count ? layout.edge(at + 1) : layout.markStart)
                                .stroke(style: StrokeStyle(lineWidth: 1, dash: [2, 2]))
                        }
                    }
                }
            }
            ForEach(steps.indices, id: \.self) { at in
                if let (top, bottom) = layout.ends(steps[at]) {
                    Path(roundedRect: CGRect(x: layout.edge(at), y: top, width: layout.bar, height: bottom - top), cornerRadius: FlowLayout.corner)
                        .fill(Color.flow(steps[at].kind))
                        .opacity(shown == nil || shown == at ? 1 : 0.35)
                }
            }
            if let net = flow.net {
                RoundedRectangle(cornerRadius: FlowLayout.markRound).frame(width: layout.mark, height: FlowLayout.markHeight)
                    .position(x: layout.markStart + layout.mark / 2, y: layout.y(net.to))
                Text(word).font(.caption.weight(.semibold)).monospacedDigit().fixedSize()
                    .position(x: layout.markStart + layout.mark + FlowLayout.markGap + width(of: word) / 2, y: layout.word(net.to))
            }
        }
        .frame(width: end)
        .animation(.easeOut(duration: 0.12), value: shown)
    }

    private func column(_ at: Int, _ layout: FlowLayout, action: @escaping () -> Void) -> some View {
        let step = flow.columns[at]
        return Button(action: action) {
            VStack(spacing: FlowLayout.below) {
                Text(signed(step.kcal)).font(.caption.weight(.medium)).monospacedDigit()
                    .lineLimit(1).fixedSize()
                    // No line runs through it, and nothing of the bar is covered: digits end at the baseline.
                    .background(alignment: .centerLastTextBaseline) { Color(.secondarySystemGroupedBackground) }
                    .alignmentGuide(.bottom) { $0[.lastTextBaseline] }
                    .frame(height: layout.foot(step), alignment: .bottom)
                    .frame(height: layout.above + layout.plot, alignment: .top)
                type(step.icon, step.title).foregroundStyle(.secondary)
            }
            .frame(width: layout.share).contentShape(Rectangle())
        }
        .buttonStyle(.plain).allowsHitTesting(!step.detail.isEmpty)  // else it is a tap beside the columns
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(step.spoken).accessibilityAddTraits(step.detail.isEmpty ? [] : .isButton)
    }

    /// As high without an icon, so that all words stand on one line.
    private func type(_ icon: String?, _ word: String) -> some View {
        VStack(spacing: FlowLayout.wordGap) {
            TypeIcon(name: icon).frame(width: FlowLayout.icon * scale, height: FlowLayout.icon * scale)
            Text(word).font(.caption2).lineLimit(1).fixedSize()
        }
    }

    /// Over the chart, in place of the card's title, as near the middle of its column as the card allows: all of the chart stays in
    /// view, and nothing is covered that takes a tap.
    private struct Over: Layout {
        let middle: CGFloat

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize { proposal.replacingUnspecifiedDimensions() }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let size = subviews[0].sizeThatFits(.init(width: bounds.width, height: nil))
            let aside = FlowLayout.boxAside  // into the margin of the card
            let left = max(-aside, min(middle - size.width / 2, bounds.width + aside - size.width))
            subviews[0].place(at: CGPoint(x: bounds.minX + left, y: bounds.minY - FlowLayout.boxGap), anchor: .bottomLeading, proposal: .init(size))
        }
    }

    /// The first view as high as the plot at this width, the room above and below it, and the second view.
    private struct HighEnough: Layout {
        let above: CGFloat

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let width = proposal.replacingUnspecifiedDimensions().width
            return CGSize(width: width, height: above + FlowLayout.plot(width) + subviews[1].sizeThatFits(.unspecified).height)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            for view in subviews { view.place(at: bounds.origin, proposal: .init(bounds.size)) }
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

/// What a tap on a part of a card says, over the page, which scrolls as far as it has to for it to be seen.
struct Said: View {
    let text: String
    @Environment(\.page) private var page
    @Namespace private var place

    var body: some View {
        Text(text).font(.footnote).padding(.horizontal, 10).padding(.vertical, 6)
            .foregroundStyle(Color(.systemBackground))
            .background(Color(.label), in: RoundedRectangle(cornerRadius: 8))
            .padding(.vertical, 2).id(place)
            .onAppear { Task { withAnimation { page?.scrollTo(place) } } }
    }
}

/// The weight and how it changed under the unit's switch: in one row, and with larger text on two lines where it has no room. A
/// tap says since when.
private struct WeightCard: View {
    let day: DayRecords
    @Binding var selected: String?
    var alone = false  // without the ring beside it
    @Environment(\.dynamicTypeSize) private var textSize
    private var large: Bool { alone || textSize.isAccessibilitySize }
    private let since = "weight change"

    var body: some View {
        Card(fills: true, side: large ? 16 : 12) {
            VStack(spacing: 10) {
                UnitHead { Text("Weight").font(.headline).accessibilityHidden(true) }
                figures
                    .frame(maxWidth: .infinity, alignment: large ? .leading : .center)
                    // Under the row, which stays where it is.
                    .overlay(alignment: .bottom) {
                        if selected == since, let words = day.weightChangeWords {
                            Color.clear.frame(height: 0).overlay(alignment: large ? .topLeading : .top) {
                                Said(text: words.prefix(1).uppercased() + words.dropFirst()).multilineTextAlignment(large ? .leading : .center)
                                    .fixedSize(horizontal: false, vertical: true).padding(.top, 2)
                            }
                        }
                    }
                    .frame(maxHeight: large ? nil : .infinity)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(day.weightSpoken)
            }
        }
        .contentShape(Rectangle())
        .onTapGesture { selected = selected == since || day.weightChange == nil ? nil : since }
    }

    @ViewBuilder private var figures: some View {
        if let weight = day.weight {
            let value = quiet(figure(weight.value, weight.unit), unit: large ? .subheadline : .footnote).font(.system(large ? .title : .title3, design: .rounded).weight(.bold))
            if let change = day.weightChange {
                let change = Text("\(Image(systemName: Way(change.value).symbol))\u{a0}\(quiet(figure(abs(change.value), weight.unit), unit: large ? .footnote : .caption))")
                    .font(.system(large ? .body : .callout, design: .rounded).weight(.bold))
                let row = Text("\(value)\u{a0} \(change)").lineLimit(1)
                if textSize <= .large { row.minimumScaleFactor(0.5) } else {
                    ViewThatFits(in: .horizontal) {
                        row
                        VStack(alignment: large ? .leading : .center, spacing: 6) { value; change }.lineLimit(1).minimumScaleFactor(0.5)
                    }
                }
            } else { value.lineLimit(1).minimumScaleFactor(0.5) }
        } else { Text("No weigh-in").font(.subheadline).foregroundStyle(.secondary) }
    }
}

/// The drawing of a type in the color of text, or nothing for a name without one.
struct TypeIcon: View {
    let name: String?

    var body: some View { Shaped(drawing: name.flatMap { Drawing.all[$0] }) }

    private struct Shaped: Shape {
        let drawing: Drawing?

        func path(in rect: CGRect) -> Path {
            guard let drawing else { return Path() }
            let scale = min(rect.width / drawing.box.width, rect.height / drawing.box.height)
            return Path(drawing.path).applying(.init(translationX: -drawing.box.midX, y: -drawing.box.midY)
                .concatenating(.init(scaleX: scale, y: scale)).concatenating(.init(translationX: rect.midX, y: rect.midY)))
        }
    }
}

/// The food or the exercise of a day on its own ground: how many, how much in all, then each.
private struct EntryPanel: View {
    let kind: String  // as in `Color.flow`
    let title: String
    let kcal: Double
    let items: [DayRecords.Entry]

    var body: some View {
        let count = "\(items.count) \(items.count == 1 ? "item" : "items")"
        VStack(alignment: .leading, spacing: 7) {
            LineOrStack {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(title).font(.headline)
                    Text(count).font(.footnote).foregroundStyle(Color.quiet)
                }
            } value: { Text(signed(kcal)).font(.headline).monospacedDigit() + Text(" kcal").font(.footnote).foregroundStyle(Color.quiet) }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(title), \(count), \(signed(kcal, "kcal"))").accessibilityAddTraits(.isHeader)
            ForEach(items) {
                Color.rule(kind).frame(height: 1)
                EntryRow(item: $0, kind: kind)
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Color.ground(kind), in: RoundedRectangle(cornerRadius: 10))
    }
}

/// The type with its icon and the calories, below them the server's words on the whole width, and a food's nutrients
/// in columns that line up down the list. Very large text stacks all of it.
private struct EntryRow: View {
    let item: DayRecords.Entry
    let kind: String
    @ScaledMetric(relativeTo: .subheadline) private var scaled = 36.0
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let circle = min(scaled, 56), stacked = textSize.isAccessibilitySize
        let icon = TypeIcon(name: item.icon).foregroundStyle(Color.ink(kind)).frame(width: circle * 0.61, height: circle * 0.61)
            .frame(width: circle, height: circle).background(Color.disc(kind), in: Circle())
        let type = Text(item.title).font(.footnote).foregroundStyle(Color.quiet)
        let name = Text(tied(item.detail.isEmpty ? item.title : item.detail)).fontWeight(.medium)
        let kcal = Text(figure(item.kcal)).fontWeight(.semibold).monospacedDigit() + Text(" kcal").foregroundStyle(Color.quiet)
        Group {
            if stacked {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 10) { icon; if item.detail.isEmpty { name } else { type } }
                    if !item.detail.isEmpty { name }
                    nutrients(columns: 2)
                    kcal.frame(maxWidth: .infinity, alignment: .trailing)
                }
            } else {
                HStack(alignment: .top, spacing: 10) {
                    icon
                    VStack(alignment: .leading, spacing: 0) {
                        if item.detail.isEmpty {  // the type is all there is to say
                            line(name, kcal).frame(minHeight: circle)
                        } else {
                            line(type, kcal)
                            name
                        }
                        nutrients(columns: 4).padding(.top, 4)
                    }
                }
            }
        }
        .font(.subheadline)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.spoken)
    }

    private func line(_ text: Text, _ value: some View) -> some View {
        HStack(alignment: .firstTextBaseline) { text; Spacer(minLength: 12); value.layoutPriority(1) }
    }

    @ViewBuilder private func nutrients(columns: Int) -> some View {
        let cells = item.nutrients
        if !cells.isEmpty {
            Grid(alignment: .leading, horizontalSpacing: 6, verticalSpacing: 4) {
                ForEach(Array(stride(from: 0, to: cells.count, by: columns)), id: \.self) { start in
                    GridRow {
                        ForEach(cells[start..<min(start + columns, cells.count)], id: \.name) { cell in
                            VStack(alignment: .leading, spacing: 0) {
                                Text(cell.name).font(.caption).foregroundStyle(Color.quiet)
                                (Text(figure(cell.grams)) + Text(" g").foregroundStyle(Color.quiet)).font(.footnote).monospacedDigit()
                            }
                            .lineLimit(1).minimumScaleFactor(0.7)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
            }
            .frame(maxWidth: 400)
        }
    }
}

/// "Protein 12 g · Fat 8 g", broken only between the nutrients.
private struct NutrientLine: View {
    let parts: [String]

    var body: some View {
        Text(parts.map { $0.replacingOccurrences(of: " ", with: "\u{A0}") }.joined(separator: " · "))
            .font(.caption).foregroundStyle(.secondary)
    }
}

/// As wide as its text up to a width, then higher: a popover takes the size that is asked of it without a limit.
private struct AtMost: Layout {
    let width: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        subviews[0].sizeThatFits(.init(width: min(proposal.width ?? width, width), height: nil))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews[0].place(at: bounds.origin, proposal: .init(bounds.size))
    }
}

/// A short detail over the page, which stays as it is; a tap anywhere closes it.
private struct Bubble: View {
    let text: String

    var body: some View {
        AtMost(width: 300) { Text(text).font(.subheadline) }
            .padding(.horizontal, 16).padding(.vertical, 12)
            .dynamicTypeSize(...(.accessibility2))
            .presentationCompactAdaptation(.popover)
    }
}

private struct DayRow: View {
    let entry: PeriodRecords.Entry
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        if entry.hasRecords {
            let totals = entry.totals
            VStack(alignment: .leading, spacing: 6) {
                Text(entry.date.text()).font(.subheadline.weight(.semibold))
                let row = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 6)) : AnyLayout(HStackLayout(alignment: .top, spacing: 6))
                row {
                    cell("Eaten", figure(totals.kcalEaten))
                    cell("Exercise", figure(entry.energy.exercise))
                    cell("Net", entry.energy.net.map { signed($0) })
                    cell("Protein", figure(totals.proteinG))
                    cell("Fat", figure(totals.fatG))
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

    /// A value above its name, or at the end of the name's line when the text is very large.
    private func cell(_ name: String, _ value: String?) -> some View {
        let value = Text(value ?? "–").font(.system(.callout, design: .rounded).weight(.semibold)).accessibilityLabel(value ?? "No")
        let name = Text(name).font(.caption2).foregroundStyle(.secondary)
        return Group {
            if textSize.isAccessibilitySize {
                HStack(alignment: .firstTextBaseline) { name; Spacer(minLength: 12); value }
            } else {
                VStack(alignment: .leading, spacing: 0) { value; name }
            }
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
                let places = points.isEmpty ? [] : places(points, from: points[0].date, to: points.last!.date, in: box.size, edge: 6)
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
}

/// A figure in the server's words with its unit small and gray: "433 kcal left".
func quiet(_ figure: String, unit: Font? = nil) -> Text {
    let parts = figure.split(separator: " ", maxSplits: 2)
    guard parts.count > 1 else { return Text(figure) }
    let name = (unit.map { Text(parts[1]).font($0) } ?? Text(parts[1])).fontWeight(.regular).foregroundStyle(.secondary)
    return Text("\(parts[0])\u{a0}\(name)\(parts.count > 2 ? " \(parts[2])" : "")")
}

struct NoRecords: View {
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

extension Color {
    static func pair(_ light: Int, _ dark: Int) -> Color {
        Color(UIColor {
            let hex = $0.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(hex >> 16) / 255, green: CGFloat(hex >> 8 & 0xFF) / 255, blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
        })
    }
    // The parts of the calories are told apart also with the common color vision deficiencies.
    static func part(_ name: String) -> Color { parts[name] ?? .gray }
    private static let parts = ["protein": pair(0x2955D3, 0x4270E2), "fat": pair(0xB8418C, 0xC54D92), "carbs": pair(0x42ABD8, 0x42ABD8),
                                "other": pair(0x454853, 0xD3D5DD), "left": pair(0xDCDEE4, 0x3F414B)]
    /// Of the steps of a day; none of a part's or of a target's.
    static func flow(_ kind: String) -> Color {
        switch kind {
        case "food": pair(0x27989A, 0x28A09E)
        default: pair(0xEA9891, 0xE8A3A0)
        }
    }
    /// The list of a kind: behind it, between its items, behind an icon, and the icon. The web page has the same; change both.
    static func ground(_ kind: String) -> Color { kind == "food" ? pair(0xE9F4F4, 0x1B2E30) : pair(0xFDEFED, 0x35262A) }
    static func rule(_ kind: String) -> Color { kind == "food" ? pair(0xC5DCDC, 0x31494B) : pair(0xEFD0CC, 0x52393C) }
    static func disc(_ kind: String) -> Color { kind == "food" ? pair(0xBFE0E0, 0x1F5555) : pair(0xF7CDC8, 0x6B3C39) }
    static func ink(_ kind: String) -> Color { kind == "food" ? pair(0x0D5C5E, 0xA3E3E0) : pair(0x8F3229, 0xF8C9C4) }
    static let quiet = Color.primary.opacity(0.62)  // the system's secondary text is too faint on these
    static let track = pair(0xE4E6EB, 0x363842)
    static let trend = pair(0x257DE0, 0x338CED)

    static let aimless = pair(0xA9ACB7, 0x6D707C)  // before anything was eaten
    /// The server's `level` of a day against its budget or a target.
    static func level(_ level: Double?) -> Color {
        guard let level else { return aimless }
        return Color(UIColor {
            let tone = Tone.level(level, dark: $0.userInterfaceStyle == .dark)
            return UIColor(red: tone.red, green: tone.green, blue: tone.blue, alpha: 1)
        })
    }
}

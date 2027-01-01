// The dashboard's week: what it came to, then day by day, then what it was made of.
import SwiftUI

struct WeekPage: View {
    let week: WeekRecords
    @Binding var selected: String?
    let open: (Day) -> Void

    var body: some View {
        if week.empty { NoRecords() } else {
            if let partial = week.partial {
                Text(partial).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            SummaryCard(week: week, selected: $selected)
            WeightCard(week: week, selected: $selected)
            if let calories = week.calories { CaloriesCard(calories: calories, days: week.days, selected: $selected, open: open) }
            if !week.trackers.isEmpty { Trackers(week: week, selected: $selected) }
            if !week.foodTypes.rows.isEmpty {
                Shares(title: "Food", count: nil, kind: "food", total: figure(week.foodTypes.kcal, "kcal"), rows: week.foodTypes.rows)
            }
            if !week.exercise.rows.isEmpty {
                Shares(title: "Exercise", count: week.exercise.count, kind: "exercise", total: figure(week.exercise.kcal, "kcal"), rows: week.exercise.rows)
            }
        }
    }
}

// MARK: the summary

/// Two sums with Day's arrow and number, which judge nothing. A tap on the weight says since when it changed.
private struct SummaryCard: View {
    let week: WeekRecords
    @Binding var selected: String?
    private let since = "weight change"

    var body: some View {
        Card {
            HStack(alignment: .top, spacing: 12) {
                half("Net calories", note: week.net.note) {
                    if let net = week.net.value { Change(value: net, unit: week.net.unit) }
                }
                .accessibilityLabel((["Net calories"] + (week.net.value.map { [signed($0, week.net.unit)] } ?? []) + [week.net.note]).joined(separator: ", "))
                Divider()
                half("Weight", note: selected == since ? week.weightSince ?? week.weight.note : week.weight.note) {
                    if let change = week.weight.change { Change(value: change.value, unit: week.weight.unit ?? "") }
                    else if let value = week.weight.value { Number(value: value, unit: week.weight.unit ?? "") }
                }
                .contentShape(Rectangle())
                .onTapGesture { selected = selected == since || week.weight.change == nil ? nil : since }
                .accessibilityLabel(week.weightSpoken)
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func half(_ name: String, note: String, @ViewBuilder _ figure: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(name).font(.headline).lineLimit(2).minimumScaleFactor(0.6)
            figure()
            Text(note).font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
    }

    private struct Change: View {
        let value: Double
        let unit: String

        var body: some View {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Image(systemName: value < 0 ? "arrow.down" : value > 0 ? "arrow.up" : "equal")
                Number(value: abs(value), unit: unit)
            }
            .font(.system(.body, design: .rounded).weight(.bold))
            .padding(.horizontal, 10).padding(.vertical, 4)
            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 16))
        }
    }

    /// At the largest text sizes the unit is under the number, so that the halves stay beside each other.
    private struct Number: View {
        let value: Double
        let unit: String
        @Environment(\.dynamicTypeSize) private var textSize

        var body: some View {
            Group {
                if textSize.isAccessibilitySize {
                    VStack(alignment: .leading, spacing: 0) { Text(figure(value)); Text(unit).font(.footnote) }
                } else { Text(figure(value, unit)) }
            }
            .font(.system(.body, design: .rounded).weight(.bold)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.4)
        }
    }
}

// MARK: day by day

/// The width of the margin, which grows with the text in it.
private struct Margin: DynamicProperty {
    @ScaledMetric(relativeTo: .caption2) private var scaled = 34.0
    var width: Double { min(scaled, 56) }
}

/// Of the names and figures in a chart: a seventh of a narrow screen has no room for larger ones.
private let largest = DynamicTypeSize.accessibility3

/// What the cards of the seven days share, so that a day stands at the same place in all: a margin for the scale, then
/// seven equal columns.
private struct Columns {
    let margin: CGFloat
    let width: CGFloat  // of the whole card's content

    var each: CGFloat { (width - margin) / 7 }
    func middle(_ day: Int) -> CGFloat { margin + (CGFloat(day) + 0.5) * each }
}

/// A plot over the seven days with the names of the days under it.
private struct WeekPlot<Content: View>: View {
    let days: [WeekRecords.Entry]
    let height: CGFloat
    @ViewBuilder let content: (Columns) -> Content
    private let margin = Margin()
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(spacing: 4) {
            GeometryReader { box in content(Columns(margin: margin.width, width: box.size.width)) }.frame(height: height)
            HStack(spacing: 0) {
                ForEach(days, id: \.date) { day in
                    Text(day.date.weekday(textSize.isAccessibilitySize ? .narrow : .abbreviated))
                        .fontWeight(day.isToday ? .semibold : .regular).foregroundStyle(day.isToday ? .primary : .secondary)
                        .lineLimit(1).minimumScaleFactor(0.6).frame(minWidth: 0, maxWidth: .infinity)
                }
            }
            .font(.caption2).padding(.leading, margin.width).accessibilityHidden(true)
        }
        .dynamicTypeSize(...largest)
    }
}

/// A card's name with its figure; what a tapped day says stands in the figure's place, above that day, so that it covers
/// no day and no name. Where the longest has no room beside the name, the figure's place is a line of its own from the
/// start, so that a tap moves nothing.
private struct CardHead<Figure: View>: View {
    let title: String
    let details: [String]  // all that a tap in this card can say
    let detail: (text: String, day: Int)?
    let selected: String?  // tells two with the same text apart
    @ViewBuilder let figure: Figure  // one view, if only an empty text
    private let margin = Margin()
    @Environment(\.page) private var page

    var body: some View {
        Places(margin: margin.width, day: detail?.day) {
            Text(title).font(.headline)
            figure.opacity(detail == nil ? 1 : 0)
            box(details.max { $0.count < $1.count } ?? "").hidden()
            if let detail { box(detail.text) }
        }
        .id("head of \(title)")
        // The box is seen also when only the lower part of the card was.
        .onChange(of: detail == nil ? nil : selected) { _, chosen in if chosen != nil { withAnimation { page?.scrollTo("head of \(title)") } } }
    }

    private func box(_ text: String) -> some View {
        Text(text).font(.footnote.weight(.medium)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
            .padding(.horizontal, 9).padding(.vertical, 3)
            .foregroundStyle(Color(.systemBackground))
            .background(Color(.label), in: RoundedRectangle(cornerRadius: 7))
            .accessibilityHidden(true)
    }

    private struct Places: Layout {
        let margin: CGFloat
        let day: Int?
        private let gap = 8.0

        private func stacked(_ width: CGFloat, _ views: Subviews) -> Bool {
            views[0].sizeThatFits(.unspecified).width + gap + views[1...2].map { $0.sizeThatFits(.unspecified).width }.max()! > width
        }

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let width = proposal.replacingUnspecifiedDimensions().width
            let heights = subviews.prefix(3).map { $0.sizeThatFits(.init(width: width, height: nil)).height }
            return CGSize(width: width, height: stacked(width, subviews) ? heights[0] + max(heights[1], heights[2]) : heights[0...1].max()!)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let stacked = stacked(bounds.width, subviews), title = subviews[0].sizeThatFits(.init(width: bounds.width, height: nil))
            let middle = stacked ? (bounds.minY + title.height + bounds.maxY) / 2 : bounds.midY
            subviews[0].place(at: bounds.origin, proposal: .init(width: bounds.width, height: nil))
            subviews[1].place(at: CGPoint(x: stacked ? bounds.minX : bounds.maxX, y: middle), anchor: stacked ? .leading : .trailing,
                              proposal: .init(width: bounds.width, height: nil))
            subviews[2].place(at: bounds.origin, proposal: .zero)  // only for its size
            guard subviews.count > 3, let day else { return }
            let left = bounds.minX + (stacked ? 0 : title.width + gap), room = bounds.maxX - left
            let box = subviews[3].sizeThatFits(.init(width: room, height: nil))
            let x = bounds.minX + Columns(margin: margin, width: bounds.width).middle(day)
            subviews[3].place(at: CGPoint(x: min(max(x - box.width / 2, left), bounds.maxX - box.width), y: middle), anchor: .leading,
                              proposal: .init(box))
        }
    }
}

/// The places of the seven days to tap, each as high and wide as the plot allows.
private struct DayTaps: View {
    let columns: Columns
    let labels: [(day: Int, text: String)]  // of the days that say something
    let id: (Int) -> String
    @Binding var selected: String?

    var body: some View {
        ForEach(labels, id: \.day) { day, text in
            Button { selected = selected == id(day) ? nil : id(day) } label: {
                Color.clear.contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(text)
            .frame(width: columns.each).offset(x: columns.middle(day) - columns.each / 2)
        }
    }
}

/// The weigh-ins on the days of the week, in the color of quiet text, which judges nothing.
private struct WeightCard: View {
    let week: WeekRecords
    @Binding var selected: String?
    private let height = 70.0  // 56 between the ends of the scale

    var body: some View {
        Card {
            if let line = week.weightLine {
                let open = line.points.indices.first { selected == id($0) && line.points[$0] != nil }
                VStack(alignment: .leading, spacing: 4) {
                    CardHead(title: "Weigh-ins", details: line.points.compactMap { $0?.label }, detail: open.map { (line.points[$0]!.label, $0) }, selected: selected) { Text("") }
                        .accessibilityElement(children: .ignore).accessibilityLabel("Weigh-ins").accessibilityAddTraits(.isHeader)
                    WeekPlot(days: week.days, height: height) { columns in plot(line, columns, open) }
                }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Weigh-ins").font(.headline).accessibilityAddTraits(.isHeader)
                    Text("No weigh-ins").font(.subheadline).foregroundStyle(.secondary)
                }
            }
        }
    }

    private func id(_ day: Int) -> String { "weight \(day)" }

    private func plot(_ line: WeekRecords.WeightLine, _ columns: Columns, _ open: Int?) -> some View {
        let edge = 7.0  // half of a scale number, and more than a point
        func y(_ value: Double) -> CGFloat { edge + (line.high - value) / (line.high - line.low) * (height - 2 * edge) }
        let places = line.points.enumerated().compactMap { day, point in point.map { (day: day, at: CGPoint(x: columns.middle(day), y: y($0.value))) } }
        return ZStack(alignment: .topLeading) {
            ForEach(line.ticks, id: \.value) { tick in
                Path { $0.move(to: CGPoint(x: columns.margin, y: y(tick.value))); $0.addLine(to: CGPoint(x: columns.width, y: y(tick.value))) }
                    .stroke(Color.track, lineWidth: 1)
                Text(tick.label).font(.caption2).foregroundStyle(.secondary).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
                    .frame(width: columns.margin - 6, height: 14, alignment: .leading).offset(y: y(tick.value) - 7)
            }
            .accessibilityHidden(true)
            Path { $0.addLines(places.map(\.at)) }.stroke(.secondary, style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
            ForEach(places, id: \.day) { place in
                Circle().fill(.primary).frame(width: 10, height: 10)
                    .padding(1.5).background(Color.card, in: Circle())
                    .padding(3).background(place.day == open ? Color.aimless : .clear, in: Circle())
                    .position(place.at)
            }
            DayTaps(columns: columns, labels: places.map { ($0.day, "\(week.days[$0.day].date.weekday(.wide)), \(line.points[$0.day]!.label)") }, id: id, selected: $selected)
        }
    }
}

// MARK: calories

/// Two bars for each day: what was burned, the base burn with the exercise on it, and what was eaten, by type, with that
/// day's budget as a line across. The day's net stands above, and below its name, which opens it, how it met the budget.
private struct CaloriesCard: View {
    let calories: WeekRecords.Calories
    let days: [WeekRecords.Entry]
    @Binding var selected: String?
    let open: (Day) -> Void
    private let margin = Margin()
    private let height = 150.0
    @Environment(\.dynamicTypeSize) private var textSize

    private struct Place { let id: String, day: Int, kind: String, part: WeekRecords.Calories.Part, frame: CGRect }

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 6) {
                CardHead(title: "Calories", details: calories.days.flatMap(\.details), detail: detail, selected: selected) {
                    Text(calories.headline?.note ?? "").font(.headline).lineLimit(1).minimumScaleFactor(0.6)
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel((["Calories"] + (calories.headline.map { [$0.note] } ?? [])).joined(separator: ", ")).accessibilityAddTraits(.isHeader)
                Group {
                    if calories.days.contains(where: { $0.net != nil }) {
                        row(.bottom) { day in
                            if let net = calories.days[day].net {
                                upright { Text(signed(net)).fontWeight(.semibold).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5) }
                            }
                        }
                        .overlay(alignment: .bottomLeading) {
                            Text("Net").foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.5).frame(width: margin.width - 4, alignment: .leading)
                        }
                        .accessibilityHidden(true)
                    }
                    GeometryReader { box in plot(Columns(margin: margin.width, width: box.size.width)) }.frame(height: height)
                    row { day in below(day) }
                    legend
                }
                .dynamicTypeSize(...largest)
            }
            .font(.caption2)
        }
    }

    private var detail: (text: String, day: Int)? {
        for (day, entry) in calories.days.enumerated() {
            for (kind, bar) in [("exercise", entry.burned), ("food", entry.eaten)] {
                for (index, part) in (bar?.parts ?? []).enumerated() where selected == id(day, kind, index) { return (part.detail, day) }
            }
            if selected == mark(day), let goal = entry.goal { return (goal.detail, day) }
        }
        return nil
    }

    private func id(_ day: Int, _ kind: String, _ part: Int) -> String { "calories \(day) \(kind) \(part)" }

    private func mark(_ day: Int) -> String { "calories \(day) goal" }

    /// One cell for each day, also where it is empty.
    private func row(_ alignment: VerticalAlignment = .top, @ViewBuilder _ cell: @escaping (Int) -> some View) -> some View {
        HStack(alignment: alignment, spacing: 0) { ForEach(days.indices, id: \.self) { day in ZStack { cell(day) }.frame(minWidth: 0, maxWidth: .infinity) } }.padding(.leading, margin.width)
    }

    /// Text that no column is wide enough for at the largest sizes stands on its end there.
    private func upright(@ViewBuilder _ text: () -> some View) -> some View {
        let layout = textSize.isAccessibilitySize ? AnyLayout(Turned()) : AnyLayout(ZStackLayout())
        return layout { text().rotationEffect(.degrees(textSize.isAccessibilitySize ? -90 : 0)) }
    }

    private struct Turned: Layout {
        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let size = subviews.first?.sizeThatFits(.unspecified) ?? .zero
            return CGSize(width: size.height, height: size.width)
        }
        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            subviews.first?.place(at: CGPoint(x: bounds.midX, y: bounds.midY), anchor: .center, proposal: .unspecified)
        }
    }

    private func width(_ columns: Columns) -> CGFloat { min(columns.each * 0.39, 32) }

    /// Of both bars of every day; the left one is what was burned.
    private func places(_ columns: Columns) -> [Place] {
        let width = width(columns)
        return calories.days.enumerated().flatMap { day, entry in
            [("exercise", entry.burned, columns.middle(day) - 0.5 - width), ("food", entry.eaten, columns.middle(day) + 0.5)].flatMap { kind, bar, x in
                (bar?.places(high: calories.high, height: height) ?? []).map { place in
                    Place(id: id(day, kind, place.part), day: day, kind: kind, part: bar!.parts[place.part],
                          frame: CGRect(x: x, y: height - place.bottom - place.height, width: width, height: place.height))
                }
            }
        }
    }

    private func plot(_ columns: Columns) -> some View {
        let places = places(columns), width = width(columns), chosen = places.contains { $0.id == selected }
        return ZStack(alignment: .topLeading) {
            Path { $0.move(to: CGPoint(x: columns.margin, y: height)); $0.addLine(to: CGPoint(x: columns.width, y: height)) }.stroke(Color.aimless, lineWidth: 1)
            ForEach(places, id: \.id) { place in
                let tall = max(place.frame.height - 1, 1), icon = min(12, width - 2)
                let line = place.kind == "food" ? calories.days[place.day].budget.map { height - $0 / calories.high * height } : nil
                let crossed = line.map { abs($0 - place.frame.midY) < icon / 2 + 1 } ?? false  // the icon would not be readable
                RoundedRectangle(cornerRadius: min(2, tall / 2)).fill(place.part.type == "base" ? Color.base : .flow(place.kind))
                    .overlay {
                        if tall >= 15, !crossed {
                            TypeIcon(name: place.part.icon).frame(width: icon, height: icon)
                                .foregroundStyle(place.kind == "food" ? Color.onFood : place.part.type == "base" ? .ink(place.kind) : .onExercise)
                        }
                    }
                    .frame(width: width, height: tall).position(x: place.frame.midX, y: place.frame.minY + 1 + tall / 2)
                    .opacity((days[place.day].isToday ? 0.5 : 1) * (!chosen || place.id == selected ? 1 : 0.45))
            }
            ForEach(calories.days.indices, id: \.self) { day in
                let middle = columns.middle(day) + 0.5 + width / 2
                if let budget = calories.days[day].budget {
                    Rectangle().fill(.primary).frame(width: width + 6, height: 2).padding(1).background(Color.card)
                        .position(x: middle, y: height - budget / calories.high * height)
                }
                if let note = calories.days[day].note {
                    Turned { Text(note).foregroundStyle(.secondary).rotationEffect(.degrees(-90)) }
                        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                        .frame(width: width, height: height, alignment: .bottom).position(x: middle, y: height / 2 - 6)
                }
            }
        }
        .contentShape(Rectangle())
        .onTapGesture { point in
            let tapped = nearest(point, in: places.map(\.frame)).map { places[$0].id }
            selected = tapped == selected ? nil : tapped
        }
        .accessibilityElement(children: .ignore).accessibilityChildren { row { spoken($0) } }
    }

    private func spoken(_ day: Int) -> some View {
        let entry = calories.days[day]
        var parts = [days[day].date.weekday(.wide)]
        if let burned = entry.burned { parts += ["burned \(figure(burned.kcal, "kcal"))"] + burned.parts.map(\.detail) }
        if let eaten = entry.eaten { parts += ["eaten \(figure(eaten.kcal, "kcal"))"] + eaten.parts.map(\.detail) }
        if let note = entry.note { parts.append(note) }
        if let budget = entry.budget { parts.append("goal \(figure(budget, "kcal"))") }
        if let net = entry.net { parts.append("net \(signed(net, "kcal"))") }
        if let goal = entry.goal { parts.append(goal.spoken) }
        return Color.clear.accessibilityElement().accessibilityLabel(parts.joined(separator: ", "))
            .accessibilityHidden(days[day].state == "future")
    }

    private func below(_ day: Int) -> some View {
        let date = days[day].date, name = Text(date.weekday(textSize.isAccessibilitySize ? .narrow : .abbreviated))
        return VStack(spacing: 0) {
            if days[day].state == "future" {
                name.foregroundStyle(.secondary).frame(minHeight: 30).accessibilityHidden(true)
            } else {
                Button { open(date) } label: {
                    name.fontWeight(.semibold).frame(maxWidth: .infinity, minHeight: 30).contentShape(Rectangle())
                }
                .foregroundStyle(.tint).accessibilityLabel("Open \(date.text())")
            }
            if let goal = calories.days[day].goal {
                Group {
                    if let note = goal.note { upright { Text(note).foregroundStyle(Color.over).lineLimit(2).minimumScaleFactor(0.5) } }
                    else { Image(systemName: "checkmark").font(.footnote).foregroundStyle(Color.met) }
                }
                .fontWeight(.semibold).multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 28, alignment: .top).contentShape(Rectangle())
                .onTapGesture { selected = selected == mark(day) ? nil : mark(day) }
                .accessibilityHidden(true)  // the day says it
            }
        }
        .lineLimit(1).minimumScaleFactor(0.6)
    }

    private var legend: some View {
        HStack(spacing: 14) {
            if calories.days.contains(where: { $0.burned != nil }) { key("Burned", Color.flow("exercise"), 10) }
            if calories.days.contains(where: { $0.eaten != nil }) { key("Eaten", Color.flow("food"), 10) }
            if calories.days.contains(where: { $0.budget != nil }) { key("Goal", .primary, 2) }
        }
        .foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.5).frame(maxWidth: .infinity).accessibilityHidden(true)
    }

    private func key(_ name: String, _ color: Color, _ height: CGFloat) -> some View {
        HStack(spacing: 5) {
            RoundedRectangle(cornerRadius: min(2, height / 2)).fill(color).frame(width: 12, height: height)
            Text(name)
        }
    }
}

// MARK: trackers

/// A card for each thing with a goal of its own, and one switch for all of them.
struct Trackers: View {
    let week: WeekRecords
    @Binding var selected: String?
    @AppStorage("weekShowsPercent") private var wanted = false
    @Environment(\.dynamicTypeSize) private var textSize
    static let notice = "no goals"  // as what is selected
    private var notice: String { Self.notice }
    @Environment(\.pageBottom) private var bottom

    /// Under the whole of it, or above it where there is no room below.
    private struct Beside: Layout {
        let room: CGFloat
        private let gap = 6.0

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize { proposal.replacingUnspecifiedDimensions() }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let size = subviews[0].sizeThatFits(.init(width: bounds.width, height: nil)), below = gap + size.height <= room
            subviews[0].place(at: CGPoint(x: bounds.maxX, y: below ? bounds.maxY + gap : bounds.minY - gap),
                              anchor: below ? .topTrailing : .bottomTrailing, proposal: .init(size))
        }
    }

    var body: some View {
        let percent = wanted && week.noGoals == nil
        VStack(spacing: 10) {
            let bar = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8)) : AnyLayout(HStackLayout(spacing: 12))
            bar {
                Text("Nutrients").font(.headline).padding(.leading, 4).accessibilityAddTraits(.isHeader)
                Picker("Show", selection: Binding { percent } set: { choose($0) }) {
                    Text("Amount").tag(false)
                    Text("% of goal").tag(true)
                }
                .pickerStyle(.segmented)
            }
            .overlay {
                if selected == notice, let words = week.noGoals {
                    GeometryReader { box in
                        Beside(room: bottom - box.frame(in: .global).maxY) { explanation(words) }
                    }
                }
            }
            .zIndex(1)
            ForEach(week.trackers) { TrackerCard(tracker: $0, days: week.days, percent: percent, selected: $selected) }
        }
    }

    private func choose(_ percent: Bool) {
        guard percent, let words = week.noGoals else { wanted = percent; selected = nil; return }
        selected = notice
        AccessibilityNotification.Announcement(words).post()
    }

    /// Over what is beside the switch, so that nothing moves; until the next tap, or a few seconds.
    private func explanation(_ words: String) -> some View {
        Text(words).font(.footnote).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 14).padding(.vertical, 10)
            .foregroundStyle(Color(.systemBackground))
            .background(Color(.label), in: RoundedRectangle(cornerRadius: 10))
            .accessibilityHidden(true)  // announced
            .task {
                try? await Task.sleep(for: .seconds(6))
                if !Task.isCancelled, selected == notice { selected = nil }
            }
    }
}

private struct TrackerCard: View {
    let tracker: WeekRecords.Tracker
    let days: [WeekRecords.Entry]
    let percent: Bool
    @Binding var selected: String?
    private let height = 62.0  // 56 and room for the line on the highest

    var body: some View {
        let open = tracker.days.indices.first { selected == id($0) && !tracker.days[$0].detail.isEmpty }
        let without = percent ? tracker.noGoal : nil  // the words in place of the bars
        let headline = tracker.headline(percent: percent)
        Card {
            VStack(alignment: .leading, spacing: 4) {
                CardHead(title: tracker.title, details: tracker.days.map(\.detail), detail: open.map { (tracker.days[$0].detail, $0) }, selected: selected) {
                    if without == nil {
                        Text("\(Text(headline.figure).font(.headline))\(Text(headline.rest).font(.subheadline).foregroundStyle(.secondary))")
                            .lineLimit(1).minimumScaleFactor(0.6)
                    } else { Text("") }
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("\(tracker.title), \(without ?? headline.figure + headline.rest)").accessibilityAddTraits(.isHeader)
                WeekPlot(days: days, height: height) { plot($0, open) }
                    .opacity(without == nil ? 1 : 0).accessibilityHidden(without != nil).allowsHitTesting(without == nil)
                    .overlay { if let without { Text(without).font(.subheadline).foregroundStyle(.secondary).accessibilityHidden(true) } }
            }
        }
    }

    private func id(_ day: Int) -> String { "\(tracker.name) \(day)" }

    private func plot(_ columns: Columns, _ open: Int?) -> some View {
        let top = 6.0  // for half of the goal's number over the highest line
        func y(_ part: Double) -> CGFloat { top + (1 - part) * (height - top) }
        let levels = tracker.days.map { tracker.line($0, percent: percent) }, width = min(columns.each * 0.56, 36)
        return ZStack(alignment: .topLeading) {
            Path { $0.move(to: CGPoint(x: columns.margin, y: height)); $0.addLine(to: CGPoint(x: columns.width, y: height)) }.stroke(Color.aimless, lineWidth: 1)
            ForEach(tracker.days.indices, id: \.self) { day in
                let entry = tracker.days[day]
                if let part = tracker.bar(entry, percent: percent), part > 0 {
                    UnevenRoundedRectangle(topLeadingRadius: 3, topTrailingRadius: 3).fill(color(entry))
                        .frame(width: width, height: max(part * (height - top), 2))
                        .position(x: columns.middle(day), y: height - max(part * (height - top), 2) / 2)
                        .opacity((days[day].isToday ? 0.5 : 1) * (open == nil || open == day ? 1 : 0.35))
                } else if percent, entry.amount != nil, entry.goal == nil {
                    Capsule().fill(.secondary).frame(width: 10, height: 2).position(x: columns.middle(day), y: height - 6)
                }
            }
            ForEach(Array(steps(levels).enumerated()), id: \.offset) { _, run in
                Path { $0.addLines(run.map { CGPoint(x: columns.margin + $0.x * columns.each, y: y($0.y)) }) }.stroke(Color.goal, lineWidth: 2)
            }
            if let last = levels.lastIndex(where: { $0 != nil }) {
                Text(percent ? "100%" : figure(tracker.days[last].goal!)).font(.caption2).foregroundStyle(.secondary).monospacedDigit()
                    .lineLimit(1).minimumScaleFactor(0.5)
                    .frame(width: columns.margin - 4, height: 14, alignment: .leading).offset(y: y(levels[last]!) - 7).accessibilityHidden(true)
            }
            DayTaps(columns: columns, labels: tracker.days.indices.filter { !tracker.days[$0].detail.isEmpty }
                .map { ($0, "\(days[$0].date.weekday(.wide)), \(tracker.days[$0].detail)") }, id: id, selected: $selected)
        }
    }

    /// Day's color for how much of the goal it is; gray, which says nothing, without one.
    private func color(_ day: WeekRecords.Tracker.Entry) -> Color {
        guard let goal = day.goal, let amount = day.amount else { return .aimless }
        return .status(tracker.kind, min(amount / goal, 1))
    }
}

// MARK: what it was made of

/// Types with what they came to, in the server's order. A food type has its share of the whole, an exercise its detail.
private struct Shares: View {
    let title: String
    let count: Int?
    let kind: String  // as in `Color.disc`
    let total: String
    let rows: [WeekRecords.Share]
    @ScaledMetric(relativeTo: .subheadline) private var scaled = 32.0
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 0) {
                let name = Text("\(title)\(Text(count.map { " \($0)×" } ?? "").font(.subheadline).fontWeight(.regular).foregroundStyle(.secondary))").accessibilityLabel(([title] + (count.map { [times($0)] } ?? [])).joined(separator: ", ")).accessibilityAddTraits(.isHeader), sum = Text(total).monospacedDigit()
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) { name; Spacer(); sum }
                    VStack(alignment: .leading, spacing: 2) { name; sum.minimumScaleFactor(0.6) }
                }
                .font(.headline).lineLimit(1).padding(.bottom, 8)
                ForEach(rows) { one in
                    Divider()
                    row(one).frame(minHeight: 50)
                }
            }
            .padding(.bottom, -8)  // the last row has its own room
        }
    }

    private func times(_ count: Int) -> String { "\(count) \(count == 1 ? "time" : "times")" }

    private func row(_ row: WeekRecords.Share) -> some View {
        let circle = min(scaled, 48), large = textSize.isAccessibilitySize
        let detail = row.detail.flatMap { $0.isEmpty ? nil : $0 }
        let line = large ? AnyLayout(VStackLayout(alignment: .leading, spacing: 3)) : AnyLayout(HStackLayout(spacing: 12))
        return HStack(spacing: 10) {
            TypeIcon(name: row.icon).foregroundStyle(Color.ink(kind)).frame(width: circle * 0.62, height: circle * 0.62)
                .frame(width: circle, height: circle).background(Color.disc(kind), in: Circle())
            line {
                VStack(alignment: .leading, spacing: 4) {
                    Text("\(Text(row.title).fontWeight(.medium))\(Text(" \(row.count)×").foregroundStyle(.secondary))")
                    if let detail { Text(detail).font(.footnote).foregroundStyle(.secondary) }
                    if let pct = row.pct {
                        GeometryReader { box in
                            Capsule().fill(Color.track)
                            Capsule().fill(Color.flow(kind)).frame(width: box.size.width * min(pct, 100) / 100)
                        }
                        .frame(height: 6)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                VStack(alignment: large ? .leading : .trailing, spacing: 1) {
                    Text("\(Text(figure(row.kcal)).fontWeight(.semibold)) \(Text("kcal").foregroundStyle(.secondary))")
                    if let pct = row.pct { Text(figure(pct, "%")).font(.footnote).foregroundStyle(.secondary) }
                }
                .monospacedDigit().frame(minWidth: 72, alignment: large ? .leading : .trailing)
            }
            .font(.subheadline)
        }
        .padding(.vertical, 6)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(([row.title, times(row.count)] + (detail.map { [$0] } ?? []) + [figure(row.kcal, "kcal")] + (row.pct.map { [figure($0, "%")] } ?? [])).joined(separator: ", "))
    }
}

private extension Color {
    static let card = Color(.secondarySystemGroupedBackground)
    static let goal = Color.primary.opacity(0.75)
    static let aimless = pair(0xA9ACB7, 0x6D707C)  // without a goal
    static let met = pair(0x2C7A4B, 0x6FC592)
    static let over = pair(0xA3261B, 0xFF9B91)
    // In the bars of the calories: the base burn, paler than the exercise on it, and what stands on each.
    static let base = pair(0xF8D9D5, 0x70494A)
    static let onExercise = pair(0x6B1F17, 0x4A1712)
    static let onFood = pair(0xFFFFFF, 0x05292A)
}

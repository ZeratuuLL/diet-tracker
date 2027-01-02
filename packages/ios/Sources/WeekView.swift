// The dashboard's week and month: what they came to, then day by day, then what they were made of. The charts take their
// columns from `Columns`, however many there are. A month's are too narrow for words, which only a tap says there.
import SwiftUI

struct WeekPage: View {
    let week: WeekRecords
    @Binding var selected: String?
    let open: (Day) -> Void

    var body: some View {
        SummaryCard(week: week, selected: $selected).zIndex(1)  // what a tap says may reach over the next card
        if week.empty { NoRecords() } else {
            WeightCard(week: week, selected: $selected, open: open)
            if let calories = week.calories { CaloriesCard(calories: calories, days: week.days, selected: $selected, open: open) }
            if !week.trackers.isEmpty {
                Text("Nutrients").font(.headline).frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 4).padding(.top, 8)
                    .accessibilityAddTraits(.isHeader)
                ForEach(week.trackers) { TrackerCard(tracker: $0, days: week.days, selected: $selected, open: open) }
            }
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

/// The net of the range, and the weight from its first to its last. Which days they are of, a tap says.
private struct SummaryCard: View {
    let week: WeekRecords
    @Binding var selected: String?
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        // Halves are too narrow for the figures at the largest text sizes.
        let layout = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 16)) : AnyLayout(HStackLayout(alignment: .top, spacing: 12))
        Card {
            layout {
                half("net", said: week.net.figure == nil ? nil : week.net.detail, spoken: week.netSpoken) {
                    Text("Net calories").font(.headline).lineLimit(2).minimumScaleFactor(0.6).frame(minHeight: 28).accessibilityHidden(true)  // as high as the switch
                } figures: {
                    if let net = week.net.figure {
                        Pill(text: quiet(net: net, unit: .footnote), lines: 2)
                    } else { nothing(week.net.detail) }
                }
                Divider()
                half("weight", said: week.weight.detail, spoken: week.weightSpoken) {
                    UnitHead { Text("Weight").font(.headline).accessibilityHidden(true) }
                } figures: {
                    if let to = week.weight.to {
                        let unit = week.weight.unit ?? "", last = number(to.value, unit)
                        if let from = week.weight.from, let way = week.weight.way, let change = week.weight.change {
                            Text("\(figure(from.value))\u{a0}\(Text(Image(systemName: way.symbol)).font(.footnote.bold()))\u{a0}\(last)")
                                .font(.system(.title3, design: .rounded).weight(.bold)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
                            Pill(text: number(abs(change), unit))
                        } else {
                            last.font(.system(.title3, design: .rounded).weight(.bold)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
                        }
                    } else { nothing("No weigh-in") }
                }
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func number(_ value: Double, _ unit: String) -> Text { quiet(figure(value, unit), unit: .footnote) }
    private func nothing(_ words: String) -> some View { Text(words).font(.subheadline).foregroundStyle(.secondary) }

    private func half(_ name: String, said: String?, spoken: String, @ViewBuilder head: () -> some View, @ViewBuilder figures: () -> some View) -> some View {
        let id = "summary \(name)"
        return VStack(alignment: .leading, spacing: 10) {
            head()
            // They may get smaller for the width, but not to save height.
            VStack(alignment: .leading, spacing: 8) { figures() }
                .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
                .overlay(alignment: .bottomLeading) {
                    if selected == id, let said {
                        Color.clear.frame(height: 0).overlay(alignment: .topLeading) {
                            Said(text: said).fixedSize(horizontal: false, vertical: true).padding(.top, 2)
                        }
                    }
                }
                .accessibilityElement(children: .ignore).accessibilityLabel(spoken)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .contentShape(Rectangle())
        .onTapGesture { selected = selected == id || said == nil ? nil : id }
    }

    private struct Pill: View {
        let text: Text
        var lines = 1

        var body: some View {
            text.font(.system(.body, design: .rounded).weight(.bold)).monospacedDigit().lineLimit(lines).minimumScaleFactor(0.4)
                .padding(.horizontal, 10).padding(.vertical, 4)
                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 16))
        }
    }
}

// MARK: day by day

/// The width of the margin, which grows with the text in it. It has room for "surplus".
struct Margin: DynamicProperty {
    @ScaledMetric(relativeTo: .caption2) private var scaled = 45.0
    var width: Double { min(scaled, 60) }
}

/// Of the names and figures in a chart: a column of a narrow screen has no room for larger ones.
let largest = DynamicTypeSize.accessibility3

/// A plot over the days with the names of the days under it.
private struct WeekPlot<Content: View>: View {
    let days: [WeekRecords.Entry]
    let height: CGFloat
    @ViewBuilder let content: (Columns) -> Content
    private let margin = Margin()
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(spacing: 4) {
            GeometryReader { box in content(Columns(margin: margin.width, width: box.size.width, count: days.count)) }.frame(height: height)
            if days.isMonth { Labels(days: days).font(.caption2) } else {
                HStack(spacing: 0) {
                    ForEach(days, id: \.date) { day in
                        Text(day.date.weekday(textSize.isAccessibilitySize ? .narrow : .abbreviated))
                            .fontWeight(day.isToday ? .semibold : .regular).foregroundStyle(day.isToday ? .primary : .secondary)
                            .lineLimit(1).minimumScaleFactor(0.6).frame(minWidth: 0, maxWidth: .infinity)
                    }
                }
                .font(.caption2).padding(.leading, margin.width).accessibilityHidden(true)
            }
        }
        .dynamicTypeSize(...largest)
    }
}

/// The server's labels under a month, one for seven days, each wider than its column.
private struct Labels: View {
    let days: [WeekRecords.Entry]
    private let margin = Margin()

    var body: some View {
        Text("0").hidden().frame(maxWidth: .infinity).overlay {
            GeometryReader { box in
                let columns = Columns(margin: margin.width, width: box.size.width, count: days.count)
                ForEach(days.indices.filter { days[$0].label != nil }, id: \.self) { day in
                    Text(days[day].label!).fontWeight(days[day].isToday ? .semibold : .regular).foregroundStyle(days[day].isToday ? .primary : .secondary)
                        .lineLimit(1).minimumScaleFactor(0.5).frame(width: 7 * columns.each - 4)
                        .position(x: columns.middle(day), y: box.size.height / 2)
                }
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)  // room for the one with its month
        .accessibilityHidden(true)
    }
}

/// A card's name with its figure; what a tapped day says stands in the figure's place, in a week above that day, in a month with
/// its date at the right, so that it covers no day and no name. Where the longest has no room beside the name, it has a line of
/// its own from the start, so that a tap moves nothing.
private struct CardHead<Name: View, Figure: View>: View {
    let id: String
    let days: [WeekRecords.Entry]
    let chosen: Int?
    let words: (Int) -> String
    let open: (Day) -> Void
    @ViewBuilder let name: Name
    @ViewBuilder let figure: Figure  // one view, if only an empty text
    private let margin = Margin()
    @Environment(\.page) private var page

    var body: some View {
        let all = days.indices.map(words)
        Places(margin: margin.width, count: days.count, day: chosen, above: !days.isMonth) {
            name
            figure.opacity(chosen == nil ? 1 : 0)
            if days.isMonth {
                DayFigures(longest: days, words: all).hidden()
                if let chosen { DayFigures(date: days[chosen].date, words: words(chosen), open: open) }
            } else {
                DetailBox(text: all.max { $0.count < $1.count } ?? "").hidden()
                if let chosen { DetailBox(text: words(chosen)) }
            }
        }
        .id("head of \(id)")
        // The box is seen also when only the lower part of the card was.
        .onChange(of: chosen) { if $1 != nil { withAnimation { page?.scrollTo("head of \(id)") } } }
    }

    /// The name, the figure and the longest text a tap can show, on as few lines as they have room on.
    private struct Places: Layout {
        let margin: CGFloat
        let count: Int
        let day: Int?
        let above: Bool  // the day, and else at the right
        private let gap = 8.0

        private func lines(_ width: CGFloat, _ views: Subviews) -> (figure: Int, detail: Int) {
            let widths = views.prefix(3).map { $0.sizeThatFits(.unspecified).width }, name = widths[0] + gap
            return name + widths[1] > width ? (1, 1) : (0, name + widths[2] > width ? 1 : 0)
        }

        private func heights(_ width: CGFloat, _ views: Subviews, _ lines: (figure: Int, detail: Int)) -> [CGFloat] {
            let high = views.prefix(3).map { $0.sizeThatFits(.init(width: width, height: nil)).height }
            return (0...lines.detail).map { line in
                max(line == 0 ? high[0] : 0, line == lines.figure ? high[1] : 0, line == lines.detail ? high[2] : 0)
            }
        }

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let width = proposal.replacingUnspecifiedDimensions().width
            return CGSize(width: width, height: heights(width, subviews, lines(width, subviews)).reduce(0, +))
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let lines = lines(bounds.width, subviews), heights = heights(bounds.width, subviews, lines), whole = ProposedViewSize(width: bounds.width, height: nil)
            func middle(_ line: Int) -> CGFloat { bounds.minY + heights.prefix(line).reduce(0, +) + heights[line] / 2 }
            // The name and a figure beside it stay at the top of a higher text.
            let top = above ? middle(0) : bounds.minY + subviews.prefix(lines.figure == 0 ? 2 : 1).map { $0.sizeThatFits(whole).height }.max()! / 2
            subviews[0].place(at: CGPoint(x: bounds.minX, y: top), anchor: .leading, proposal: whole)
            subviews[1].place(at: CGPoint(x: lines.figure == 0 ? bounds.maxX : bounds.minX, y: lines.figure == 0 ? top : middle(lines.figure)),
                              anchor: lines.figure == 0 ? .trailing : .leading, proposal: whole)
            subviews[2].place(at: bounds.origin, proposal: .zero)  // only for its size
            guard let day, subviews.count > 3 else { return }
            let left = bounds.minX + (lines.detail == 0 ? subviews[0].sizeThatFits(whole).width + gap : 0)
            let box = subviews[3].sizeThatFits(.init(width: bounds.maxX - left, height: nil))
            let x = above ? bounds.minX + Columns(margin: margin, width: bounds.width, count: count).middle(day) - box.width / 2 : .infinity
            subviews[3].place(at: CGPoint(x: min(max(x, left), bounds.maxX - box.width), y: middle(lines.detail)), anchor: .leading,
                              proposal: .init(box))
        }
    }
}

/// What a tapped day of a week says.
private struct DetailBox: View {
    let text: String
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        Text(unbroken(text)).font(.footnote.weight(.medium)).monospacedDigit().lineLimit(textSize.isAccessibilitySize ? 3 : 1).minimumScaleFactor(0.5)
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
            .padding(.horizontal, 9).padding(.vertical, 3)
            .foregroundStyle(Color(.systemBackground))
            .background(Color(.label), in: RoundedRectangle(cornerRadius: 7))
            .accessibilityHidden(true)
    }
}

/// The chosen day of a month, in the head of its card: its date, which opens it, and under it its figures, in the calories
/// after what was eaten, by type. VoiceOver finds the date here, and the rest in the plot.
private struct DayFigures: View {
    let date: Day
    let words: String
    var meals: [WeekRecords.Calories.Part]?
    var open: (Day) -> Void = { _ in }
    @ScaledMetric(relativeTo: .footnote) private var icon = 14.0

    /// Invisible, for its size: with the longest of each.
    init(longest days: [WeekRecords.Entry], words: [String], meals: [[WeekRecords.Calories.Part]]? = nil) {
        date = days.map(\.date).max { $0.text().count < $1.text().count }!
        self.words = words.max { $0.count < $1.count } ?? ""
        self.meals = meals.map { $0.max { Self.length($0) < Self.length($1) } ?? [] }
    }

    init(date: Day, words: String, meals: [WeekRecords.Calories.Part]? = nil, open: @escaping (Day) -> Void) {
        (self.date, self.words, self.meals, self.open) = (date, words, meals, open)
    }

    private static func length(_ meals: [WeekRecords.Calories.Part]) -> Int { meals.map { 4 + figure($0.kcal).count }.reduce(0, +) }

    var body: some View {
        let says = Text(unbroken(words)).fontWeight(.semibold).accessibilityHidden(true)
        Group {
            if let meals {
                VStack(alignment: .leading, spacing: 2) {
                    Flow {
                        link(above: 4, below: 20)  // not over the switch
                        ForEach(meals.indices, id: \.self) { index in
                            HStack(spacing: 2) {
                                TypeIcon(name: meals[index].icon).foregroundStyle(Color.ink("food")).frame(width: icon, height: icon)
                                Text(figure(meals[index].kcal)).foregroundStyle(.secondary)
                            }
                            .font(.caption).accessibilityHidden(true)
                        }
                    }
                    if !words.isEmpty { says }
                }
            } else {
                VStack(alignment: .trailing, spacing: 2) { link(above: 16, below: 4); says.multilineTextAlignment(.trailing) }
            }
        }
        .font(.footnote).monospacedDigit().dynamicTypeSize(...DynamicTypeSize.accessibility2)
        .contentShape(Rectangle()).onTapGesture {}  // a tap beside the date keeps the day
    }

    private func link(above: Double, below: Double) -> some View {
        Button { open(date) } label: {
            HStack(spacing: 4) {
                Text(date.text())
                Image(systemName: "chevron.right").font(.caption2)
            }
            .fontWeight(.semibold).lineLimit(1).foregroundStyle(.tint)
            .padding(.top, above).padding(.bottom, below).padding(.horizontal, 8).contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityLabel("Open \(date.text())").padding(.top, -above).padding(.bottom, -below).padding(.horizontal, -8)
    }

    /// Beside each other, and on further lines where there is no room.
    private struct Flow: Layout {
        private let gap = 6.0, between = 2.0

        private func frames(_ width: CGFloat?, _ subviews: Subviews) -> [CGRect] {
            var x = 0.0, y = 0.0, high = 0.0
            return subviews.map { view in
                var size = view.sizeThatFits(.unspecified)
                if let width {
                    if x > 0, x + size.width > width { (x, y, high) = (0, y + high + between, 0) }
                    if size.width > width { size = view.sizeThatFits(.init(width: width, height: nil)) }
                }
                defer { (x, high) = (x + size.width + gap, max(high, size.height)) }
                return CGRect(origin: CGPoint(x: x, y: y), size: size)
            }
        }

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let all = frames(proposal.width, subviews)
            return CGSize(width: all.map(\.maxX).max() ?? 0, height: all.map(\.maxY).max() ?? 0)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            for (view, frame) in zip(subviews, frames(bounds.width + 0.5, subviews)) {
                view.place(at: CGPoint(x: bounds.minX + frame.minX, y: bounds.minY + frame.minY), proposal: .init(frame.size))
            }
        }
    }
}

/// Over the plot of a card: a tap or a finger that slides sideways chooses the day under it; up and down it scrolls the page.
/// For VoiceOver the plot is one element, which goes a day at a time.
private struct DayChoice: View {
    let title: String
    let columns: Columns
    let days: [WeekRecords.Entry]
    let chosen: Int?
    let words: (Int) -> String
    let choose: (Int) -> Void
    let open: (Day) -> Void
    var part: (CGPoint) -> Bool = { _ in false }  // chooses what a tap means instead of the day

    var body: some View {
        let last = days.reached - 1, day = chosen ?? last
        ZStack(alignment: .topLeading) {
            if let chosen {
                Rectangle().fill(.primary.opacity(0.07)).frame(width: columns.each).offset(x: columns.middle(chosen) - columns.each / 2)
            }
            Slide { choose(at: $0) }.onTapGesture { point in
                if let day = columns.day(at: point.x), day < days.reached, !part(point) { choose(at: point.x) }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(title) by day").accessibilityValue("\(days[day].date.text()), \(words(day))")
        .accessibilityAdjustableAction { way in choose(min(max(day + (way == .increment ? 1 : -1), 0), last)) }
        .accessibilityAction(named: "Open day") { open(days[day].date) }
    }

    private func choose(at x: Double) {
        if let day = columns.day(at: x), day < days.reached, day != chosen { choose(day) }
    }

    /// Where a finger is that began to slide sideways. SwiftUI's own gesture would keep the page from scrolling.
    private struct Slide: UIViewRepresentable {
        let moved: (Double) -> Void

        func makeUIView(context: Context) -> UIView {
            let view = UIView(), pan = UIPanGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.slide))
            pan.maximumNumberOfTouches = 1
            pan.delegate = context.coordinator
            view.addGestureRecognizer(pan)
            return view
        }

        func updateUIView(_ view: UIView, context: Context) { context.coordinator.moved = moved }
        func makeCoordinator() -> Coordinator { Coordinator(moved) }

        final class Coordinator: NSObject, UIGestureRecognizerDelegate {
            var moved: (Double) -> Void
            init(_ moved: @escaping (Double) -> Void) { self.moved = moved }

            @objc func slide(_ pan: UIPanGestureRecognizer) {
                if pan.state == .began || pan.state == .changed { moved(pan.location(in: pan.view).x) }
            }

            func gestureRecognizerShouldBegin(_ gesture: UIGestureRecognizer) -> Bool {
                guard let pan = gesture as? UIPanGestureRecognizer else { return true }
                let way = pan.velocity(in: pan.view)  // the translation can still be 0 here
                return abs(way.x) > abs(way.y)
            }

            /// The page waits until it is clear which way the finger goes.
            func gestureRecognizer(_ gesture: UIGestureRecognizer, shouldBeRequiredToFailBy other: UIGestureRecognizer) -> Bool {
                other.view is UIScrollView && other is UIPanGestureRecognizer
            }
        }
    }
}

/// The weigh-ins on their days, in the color of quiet text, which judges nothing.
private struct WeightCard: View {
    let week: WeekRecords
    @Binding var selected: String?
    let open: (Day) -> Void
    private let title = "Weigh-ins"
    private let height = 70.0  // 56 between the ends of the scale

    var body: some View {
        Card {
            let name = Text(title).font(.headline).accessibilityAddTraits(.isHeader)
            if let line = week.weightLine {
                let chosen = line.points.indices.first { selected == id($0) }, words = { line.points[$0]?.label ?? "No weigh-in" }
                VStack(alignment: .leading, spacing: 4) {
                    CardHead(id: title, days: week.days, chosen: chosen, words: words, open: open) { name } figure: { Text("") }
                    WeekPlot(days: week.days, height: height) { columns in
                        ZStack {
                            PointsPlot(line: line, columns: columns, height: height)
                            DayChoice(title: title, columns: columns, days: week.days, chosen: chosen, words: words, choose: { selected = id($0) }, open: open)
                        }
                    }
                }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    name
                    Text("No weigh-ins").font(.subheadline).foregroundStyle(.secondary)
                }
            }
        }
    }

    private func id(_ day: Int) -> String { "weight \(day)" }
}

/// Points on their days over the levels of a scale, and a line from one to the next.
private struct PointsPlot: View {
    let line: WeekRecords.WeightLine
    let columns: Columns
    let height: Double

    var body: some View {
        let edge = 7.0, point = min(10, columns.each / 2)  // the edge is half of a scale number, and more than a point
        func y(_ value: Double) -> CGFloat { edge + (line.high - value) / (line.high - line.low) * (height - 2 * edge) }
        let places = line.points.enumerated().compactMap { day, one in one.map { (id: day, at: CGPoint(x: columns.middle(day), y: y($0.value))) } }
        return ZStack(alignment: .topLeading) {
            ForEach(line.ticks, id: \.value) { tick in
                columns.level(y(tick.value)).stroke(Color.track, lineWidth: 1)
                Scale(words: [tick.label], columns: columns, at: y(tick.value))
            }
            Path { $0.addLines(places.map(\.at)) }.stroke(.secondary, style: StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
            ForEach(places, id: \.id) { place in
                Circle().fill(.primary).frame(width: point, height: point)
                    .padding(point < 10 ? 1 : 1.5).background(Color.card, in: Circle()).position(place.at)
            }
        }
    }
}

// MARK: the pieces of the charts

private extension Columns {
    /// A line over all of them.
    func level(_ y: CGFloat) -> Path { Path { $0.move(to: CGPoint(x: margin, y: y)); $0.addLine(to: CGPoint(x: width, y: y)) } }

    /// A thin line before each day on which another goal begins.
    func starts(_ goals: WeekRecords.Goals?, _ height: CGFloat) -> some View {
        Path { path in
            for day in goals?.starts ?? [] {
                let x = margin + Double(day) * each
                path.move(to: CGPoint(x: x, y: 0))
                path.addLine(to: CGPoint(x: x, y: height))
            }
        }
        .stroke(.secondary, lineWidth: 1)
    }

    /// Of one bar in each.
    var bar: Double { min(each * 0.56, 36) }
}

/// The size in which the longest of some texts is as wide as the room, or the size itself where that has room.
private func size(of texts: [String], in room: Double, upTo size: Double, _ weight: UIFont.Weight = .regular) -> Double {
    let longest = texts.map { width(of: $0, size, weight) }.max() ?? 0
    return longest <= room || room <= 0 ? size : size * room / longest
}

private func width(of text: String, _ size: Double, _ weight: UIFont.Weight) -> Double {
    (text as NSString).size(withAttributes: [.font: UIFont.monospacedDigitSystemFont(ofSize: size, weight: weight)]).width
}

/// Which goal held when, where it changes in the range.
private struct GoalWords: View {
    let goals: WeekRecords.Goals
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        // At the largest text sizes one of them is longer than a line.
        Text(textSize.isAccessibilitySize ? goals.caption : unbroken(goals.caption)).font(.caption).foregroundStyle(.secondary).monospacedDigit()
            .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading).dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }
}

/// Words under each other, all in the size in which the longest has room, of them or of others that stand near.
private struct Lines: View {
    let words: [String]
    var near: [String] = []
    let width: Double
    @ScaledMetric(relativeTo: .caption2) private var caption2 = 11.0

    var body: some View {
        VStack(spacing: -1) {
            ForEach(words, id: \.self) { Text($0).lineLimit(1).minimumScaleFactor(0.5) }
        }
        .font(.system(size: size(of: words + near, in: width - 1, upTo: caption2))).foregroundStyle(.secondary).monospacedDigit()
    }
}

/// What stands in the margin at a level of the drawing, in one size in all charts.
private struct Scale: View {
    let words: [String]
    let columns: Columns
    let at: Double

    var body: some View {
        let high = columns.word * Double(words.count)
        VStack(alignment: .trailing, spacing: 0) {
            ForEach(words, id: \.self) { Text($0).lineLimit(1).minimumScaleFactor(0.5).frame(height: columns.word) }
        }
        .font(.system(size: columns.word * 11 / 13)).foregroundStyle(.secondary).monospacedDigit()
        .frame(width: columns.margin - 5, alignment: .trailing).offset(y: at - high / 2).accessibilityHidden(true)
    }
}

/// A bar that stands on its flat end, and is round at the other, or jagged where it goes on beyond the drawing.
private struct BarShape: Shape {
    let cut: Bool
    var down = false

    func path(in box: CGRect) -> Path {
        var path = Path()
        if cut {
            let tooth = min(5, box.height * 0.6)
            path.addLines([CGPoint(x: box.minX, y: box.maxY)] + (0...4).map {
                CGPoint(x: box.minX + box.width * Double($0) / 4, y: box.minY + ($0 % 2 == 0 ? tooth : 0))
            } + [CGPoint(x: box.maxX, y: box.maxY)])
            path.closeSubpath()
        } else {
            let round = min(4, box.width / 3, box.height)
            path = UnevenRoundedRectangle(topLeadingRadius: round, topTrailingRadius: round).path(in: box)
        }
        return down ? path.applying(CGAffineTransform(a: 1, b: 0, c: 0, d: -1, tx: 0, ty: box.minY + box.maxY)) : path
    }
}

/// On a day of a week without a bar: why, over the line from which the bars go or hanging from it, level or with very large text
/// upright, or a dash.
private struct Instead: View {
    let day: WeekRecords.Entry
    let at: Int
    let columns: Columns
    var from = 0.0
    let to: Double  // that line, or the end of the drawing when they hang
    var hangs = false
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let room = max(to - from - 4, 0), alignment = hangs ? Alignment.top : .bottom, all = ["open", "no record"]  // in one size
        if columns.count > 7 {} else if let words = day.without {
            Group {
                if textSize.isAccessibilitySize { Words(text: words, near: all, width: columns.each, height: room, alignment: alignment, ground: .card) } else {
                    Lines(words: words.components(separatedBy: " "), near: all.flatMap { $0.components(separatedBy: " ") }, width: columns.each - 2).fixedSize(horizontal: false, vertical: true)
                        .frame(width: columns.each - 2, height: room, alignment: alignment)
                }
            }
            .position(x: columns.middle(at), y: from + (hangs ? 4 : 0) + room / 2)
        } else if day.state == "counted" {
            Capsule().fill(.secondary).frame(width: 10, height: 2).position(x: columns.middle(at), y: hangs ? from + 6 : to - 6)
        }
    }
}

/// Each day's net from a real zero line, with the sign of the goal upward, and the goal as a line that steps where it changed. In a
/// week the size of each net stands at the end of its bar.
private struct NetPlot: View {
    let chart: WeekRecords.Calories.Net.Chart
    let goals: WeekRecords.Goals?
    let days: [WeekRecords.Entry]
    let columns: Columns
    let height: Double
    let over, under: Double  // the room above and below for what stands beside the ends of the scale
    @Environment(\.dynamicTypeSize) private var textSize
    @ScaledMetric(relativeTo: .caption2) private var caption2 = 11.0

    /// On its end at the largest text sizes, as in Breakdown, or else in the size in which the longest leaves a gap beside it.
    private struct Figure { let text: String, day: Int, size: Double, wide: Double, at: BarFigure }

    private var figures: [Figure] {
        let texts = days.isMonth ? [] : days.indices.compactMap { day in days[day].state == "counted" ? chart.days[day].figure.map { (day, number(of: $0)) } : nil }
        let turned = textSize.isAccessibilitySize, size = turned ? caption2 : size(of: texts.map(\.1), in: columns.each - 7, upTo: caption2, .semibold)
        return texts.compactMap { day, text in
            guard let value = chart.days[day].value else { return nil }
            let long = width(of: text, size, .semibold) + 2, digits = size * 0.72 + 2
            return Figure(text: text, day: day, size: size, wide: turned ? digits : long, at: BarFigure(value: value, goal: chart.days[day].goal, high: turned ? long : digits, turned: turned))
        }
    }

    var body: some View {
        let scale = { chart.marks(height: $0, word: columns.word) + chart.sideMarks(word: columns.word) }, figures = figures
        let free = chart.inset(height: height, word: columns.word, over: over, under: under, figures: figures.map(\.at), marks: scale), own = height - free.top - free.bottom
        ZStack(alignment: .topLeading) {
            drawing(scale(own), height: own)
            ForEach(figures, id: \.day) { figure in
                Text(figure.text).font(.system(size: figure.size, weight: .semibold)).monospacedDigit().fixedSize().rotationEffect(.degrees(textSize.isAccessibilitySize ? -90 : 0))
                    .frame(width: figure.wide, height: figure.at.high).background(Color.card)  // no line goes through it
                    .position(x: columns.middle(figure.day), y: chart.middle(of: figure.at, height: own))
            }
        }
        .frame(height: own).padding(.top, free.top).padding(.bottom, free.bottom)
            .accessibilityHidden(true)
    }

    private func drawing(_ scale: [Mark], height: Double) -> some View {
        let y = { (value: Double) in chart.place(value) * height }, zero = y(0)
        return ZStack(alignment: .topLeading) {
            columns.starts(goals, height)
            columns.level(zero).stroke(Color.aimless, lineWidth: 1)
            ForEach(chart.days.indices, id: \.self) { day in
                if days[day].state == "counted", let value = chart.days[day].value {
                    let bar = chart.bar(value, height: height), tall = max(bar.long, 2)
                    BarShape(cut: chart.days[day].cut, down: bar.down).fill(Color.level(chart.days[day].level))
                        .frame(width: columns.bar, height: tall).position(x: columns.middle(day), y: zero + (bar.down ? tall : -tall) / 2)
                }
            }
            ForEach(Array(steps(chart.days.map { $0.goal.map(y) }).enumerated()), id: \.offset) { _, run in
                Path { $0.addLines(run.map { CGPoint(x: columns.margin + $0.x * columns.each, y: $0.y) }) }.stroke(Color.goal, lineWidth: 2)
            }
            ForEach(chart.days.indices.filter { days[$0].state != "counted" || chart.days[$0].value == nil }, id: \.self) { day in
                // On its end it needs all the height there is, and like a figure stands before the goal's line.
                let room = chart.room(goal: textSize.isAccessibilitySize ? nil : chart.days[day].goal, height: height)
                Instead(day: days[day], at: day, columns: columns, from: room.from, to: room.to, hangs: room.hangs)
            }
            ForEach(scale, id: \.words) { Scale(words: $0.words, columns: columns, at: y($0.value) + $0.shift) }
        }
    }
}

/// Words in place of a bar that is too narrow for them, on their end.
private struct Words: View {
    let text: String
    var near: [String] = []
    let width, height: CGFloat
    let alignment: Alignment
    var ground = Color.clear  // behind them, where a line would go through them
    @ScaledMetric(relativeTo: .caption2) private var caption2 = 11.0

    var body: some View {
        Turned { Text(text).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.5).background(ground).rotationEffect(.degrees(-90)) }
            .font(.system(size: size(of: near + [text], in: height - 1, upTo: min(caption2, 20)))).frame(width: width, height: height, alignment: alignment).accessibilityHidden(true)
    }
}

/// As wide as what stands in it on its end is high, and no longer than there is room.
private struct Turned: Layout {
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let size = subviews.first?.sizeThatFits(.init(width: proposal.height, height: nil)) ?? .zero
        return CGSize(width: size.height, height: size.width)
    }
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: CGPoint(x: bounds.midX, y: bounds.midY), anchor: .center, proposal: .init(width: bounds.height, height: nil))
    }
}

// MARK: calories

/// Two views that take the same room, so that nothing moves between them. Net: each day's net against its goal. Breakdown:
/// two bars a day, what was burned, the base burn with the exercise on it, and what was eaten, by type, or for a month three rows
/// of thin bars. In a week the day's net stands at its bar in Net, and in a row above the bars of Breakdown. Without a base burn there is no net, and only the breakdown.
private struct CaloriesCard: View {
    let calories: WeekRecords.Calories
    let days: [WeekRecords.Entry]
    @Binding var selected: String?
    let open: (Day) -> Void
    @AppStorage("weekShowsBreakdown") private var wanted = false
    private let margin = Margin()
    private let height = 150.0  // of a plot
    private let air = 14.0  // between a month's rows, whose plots are so much higher in both views
    @Environment(\.dynamicTypeSize) private var textSize
    @Environment(\.page) private var page
    @ScaledMetric(relativeTo: .caption2) private var caption2 = 11.0
    @ScaledMetric(relativeTo: .caption2) private var scaledCaption = 18.0
    @State private var figuresWidth = 0.0

    private struct Place { let id: String, day: Int, kind: String, part: WeekRecords.Calories.Part, frame: CGRect }

    private var chart: WeekRecords.Calories.Net.Chart? { calories.net.chart }
    private var caption: Double { min(scaledCaption, 44) }  // a line over a month's rows
    private var netLines: Double { textSize.isAccessibilitySize ? 2 : 1 }  // of them, for a day's net and its base burn
    private var word: Double { Columns(margin: margin.width, width: 0, count: 1).word }  // on a scale; two of them need room beside a row
    private var breakdown: Bool { wanted || chart == nil }
    private var chosen: Int? { days.indices.first { selected == id($0) } }

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 6) {
                head.id("head of Calories")
                if chart == nil, let notice = calories.net.notice { self.notice(notice) }
                Group { if days.isMonth { month } else { week } }.dynamicTypeSize(...largest).font(.caption2)
            }
        }
        // What a tap says is seen also when only the lower part of the card was.
        .onChange(of: detail == nil ? nil : selected) { if $1 != nil { withAnimation { page?.scrollTo("head of Calories") } } }
    }

    private var week: some View {
        VStack(alignment: .leading, spacing: 6) {
            line
            goals.opacity(breakdown ? 0 : 1).accessibilityHidden(breakdown)
            VStack(alignment: .leading, spacing: 6) {
                figures
                plot { columns, _ in
                    let places = places(columns)
                    ZStack {
                        parts(columns, places)
                        choice(columns) { point in
                            guard let near = nearest(point, in: places.map(\.frame), of: columns) else { return false }
                            selected = places[near].id
                            return true
                        }
                    }
                }
                .frame(height: height)
            }
            .opacity(breakdown ? 1 : 0).accessibilityHidden(!breakdown)
            .overlay {
                if !breakdown, let chart {
                    plot { columns, height in
                        ZStack { NetPlot(chart: chart, goals: calories.net.goals, days: days, columns: columns, height: height, over: 0, under: 30); choice(columns) }
                    }
                }
            }
            row { day in name(day) }
        }
    }

    /// The chosen day stands in the place of the headline. In Breakdown that is only its date and what was eaten, by type, as all
    /// else of it stands over the rows, which so have more of the height that both views share.
    private var month: some View {
        let meals = calories.days.map { $0.eaten?.parts ?? [] }
        let netHead = DayFigures(longest: days, words: chart?.days.compactMap(\.detail) ?? [], meals: meals)
        let rowsHead = DayFigures(longest: days, words: [], meals: meals)
        return VStack(alignment: .leading, spacing: 6) {
            ZStack {
                if let chart { VStack(spacing: 6) { ZStack { netHead; headline(chart) }; goals; Color.clear.frame(height: height + 2 * air) } }
                VStack(spacing: 4) { rowsHead; Color.clear.frame(height: max(height, (2 + netLines) * caption + 3 * 2.45 * word) + 2 * air) }
            }
            .hidden()
            .overlay {
                VStack(alignment: .leading, spacing: breakdown ? 4 : 6) {
                    ZStack(alignment: .topLeading) {
                        if !breakdown, let chart {
                            ZStack { netHead; headline(chart) }.hidden()
                            if chosen == nil { headline(chart) }
                        } else { rowsHead.hidden() }
                        if let chosen {
                            DayFigures(date: days[chosen].date, words: breakdown ? "" : line(chosen), meals: meals[chosen], open: open)
                        }
                    }
                    if !breakdown { goals }
                    plot { columns, height in
                        ZStack {
                            if !breakdown, let chart { NetPlot(chart: chart, goals: calories.net.goals, days: days, columns: columns, height: height, over: 4, under: 6) } else { rows(columns, height) }
                            choice(columns)
                        }
                    }
                }
            }
            Labels(days: days)
        }
    }

    @ViewBuilder private var goals: some View { if let goals = calories.net.goals { GoalWords(goals: goals) } }

    private func plot(@ViewBuilder _ content: @escaping (Columns, Double) -> some View) -> some View {
        GeometryReader { box in content(Columns(margin: margin.width, width: box.size.width, count: days.count), box.size.height) }
    }

    private var head: some View {
        let bar = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8)) : AnyLayout(HStackLayout(spacing: 12))
        return bar {
            Text("Calories").font(.headline).accessibilityAddTraits(.isHeader)
            if chart != nil {
                Picker("Calories, view", selection: Binding { breakdown } set: { wanted = $0; selected = nil }) {
                    Text("Net").tag(false)
                    Text("Breakdown").tag(true)
                }
                .pickerStyle(.segmented)
            }
        }
    }

    private func notice(_ words: String) -> some View {
        Text(words).font(.subheadline).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    private func choice(_ columns: Columns, _ part: @escaping (CGPoint) -> Bool = { _ in false }) -> some View {
        DayChoice(title: "Calories", columns: columns, days: days, chosen: chosen, words: spoken, choose: { selected = id($0) }, open: open, part: part)
    }

    /// The headline or the legend, and in its place what a tap says, above the day it belongs to. Both are always laid out,
    /// so that the two views are equally high and a tap moves nothing.
    private var line: some View {
        ZStack(alignment: .leading) {
            if let chart { headline(chart).opacity(breakdown || detail != nil ? 0 : 1).accessibilityHidden(breakdown) }
            legend.opacity(breakdown && detail == nil ? 1 : 0)
            DetailBox(text: calories.days.compactMap(\.line).max { $0.count < $1.count } ?? "").hidden()
            DetailBox(text: chart?.days.compactMap(\.detail).max { $0.count < $1.count } ?? "").hidden()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay { if let detail { AboveDay(margin: margin.width, count: days.count, day: detail.day) { DetailBox(text: detail.text) } } }
    }

    private struct AboveDay: Layout {
        let margin: CGFloat
        let count, day: Int

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize { proposal.replacingUnspecifiedDimensions() }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let box = subviews[0].sizeThatFits(.init(width: bounds.width, height: nil))
            let x = Columns(margin: margin, width: bounds.width, count: count).middle(day) - box.width / 2
            subviews[0].place(at: CGPoint(x: bounds.minX + min(max(x, 0), bounds.width - box.width), y: bounds.midY), anchor: .leading, proposal: .init(box))
        }
    }

    @ViewBuilder private func headline(_ chart: WeekRecords.Calories.Net.Chart) -> some View {
        if let words = calories.net.notice { notice(words) } else {
            Text(calories.net.headline?.note ?? "—").font(.headline).lineLimit(1).minimumScaleFactor(0.6)
                .accessibilityLabel(calories.net.headline?.note ?? "Nothing to compare yet")
        }
    }

    /// The size of a day's net.
    private func net(_ day: Int) -> String? { chart?.days[day].figure.map(number) }

    /// The nets in a row above the bars of Breakdown, all in the size in which the longest leaves a gap beside it.
    private var figures: some View {
        let columns = Columns(margin: margin.width, width: figuresWidth, count: days.count)
        let size = size(of: days.indices.compactMap(net), in: columns.each - 7, upTo: caption2, .semibold)
        return ZStack(alignment: .bottomLeading) {
            row(.bottom) { day in
                upright {
                    Text(net(day) ?? " ").font(textSize.isAccessibilitySize ? .caption2 : .system(size: size)).fontWeight(.semibold).monospacedDigit().lineLimit(1).minimumScaleFactor(0.5)
                }
            }
            if chart != nil {
                Text("Net").foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.5).frame(width: margin.width - 4, alignment: .leading)
            }
        }
        .onGeometryChange(for: Double.self) { $0.size.width } action: { figuresWidth = $0 }
        // A tap on a figure chooses its day, as one on the column below.
        .contentShape(Rectangle().inset(by: -4))
        .onTapGesture { if let day = columns.day(at: $0.x), day < days.reached { selected = id(day) } }
        .accessibilityHidden(true)
    }

    private var detail: (text: String, day: Int)? {
        if let chosen { return (line(chosen), chosen) }
        for (day, entry) in calories.days.enumerated() {
            for (kind, bar) in [("exercise", entry.burned), ("food", entry.eaten)] {
                for (index, part) in (bar?.parts ?? []).enumerated() where selected == id(day, kind, index) { return (part.detail, day) }
            }
        }
        return nil
    }

    /// All that a day has to say in the view that shows; VoiceOver also reads its parts, of a month what was eaten.
    private func line(_ day: Int) -> String {
        (breakdown ? calories.days[day].line : chart?.days[day].detail) ?? ""
    }
    private func spoken(_ day: Int) -> String {
        let entry = calories.days[day], parts = days.isMonth ? entry.eaten?.parts ?? [] : breakdown ? [entry.burned, entry.eaten].flatMap { $0?.parts ?? [] } : []
        return ([line(day)] + parts.map(\.detail)).joined(separator: ", ")
    }

    private func id(_ day: Int) -> String { "calories \(day)" }
    private func id(_ day: Int, _ kind: String, _ part: Int) -> String { "calories \(day) \(kind) \(part)" }

    /// One cell for each day, also where it is empty.
    private func row(_ alignment: VerticalAlignment = .top, @ViewBuilder _ cell: @escaping (Int) -> some View) -> some View {
        HStack(alignment: alignment, spacing: 0) { ForEach(days.indices, id: \.self) { day in ZStack { cell(day) }.frame(minWidth: 0, maxWidth: .infinity) } }.padding(.leading, margin.width)
    }

    /// Text that no column is wide enough for at the largest sizes stands on its end there.
    private func upright(@ViewBuilder _ text: () -> some View) -> some View {
        let layout = textSize.isAccessibilitySize ? AnyLayout(Turned()) : AnyLayout(ZStackLayout())
        return layout { text().rotationEffect(.degrees(textSize.isAccessibilitySize ? -90 : 0)) }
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

    private func parts(_ columns: Columns, _ places: [Place]) -> some View {
        let width = width(columns), chosen = places.contains { $0.id == selected }
        return ZStack(alignment: .topLeading) {
            columns.level(height).stroke(Color.aimless, lineWidth: 1)
            ForEach(places, id: \.id) { place in
                let tall = max(place.frame.height - 1, 1), icon = min(12, width - 2)
                RoundedRectangle(cornerRadius: min(2, tall / 2)).fill(place.part.type == "base" ? Color.base : .flow(place.kind))
                    .overlay {
                        if tall >= 15 {
                            TypeIcon(name: place.part.icon).frame(width: icon, height: icon)
                                .foregroundStyle(place.kind == "food" ? Color.onFood : place.part.type == "base" ? .ink(place.kind) : .onExercise)
                        }
                    }
                    .frame(width: width, height: tall).position(x: place.frame.midX, y: place.frame.minY + 1 + tall / 2)
                    .opacity((days[place.day].isToday ? 0.5 : 1) * (!chosen || place.id == selected ? 1 : 0.45))
            }
            ForEach(calories.days.indices, id: \.self) { day in
                // Nothing eaten is not the same as no record.
                if calories.days[day].eaten?.kcal == 0 {
                    Rectangle().fill(Color.flow("food")).frame(width: width, height: 2).position(x: columns.middle(day) + 0.5 + width / 2, y: height - 1)
                        .opacity(days[day].isToday ? 0.5 : 1)
                }
                if let note = calories.days[day].note {
                    Words(text: note, width: width, height: height, alignment: .bottom).position(x: columns.middle(day) + 0.5 + width / 2, y: height / 2 - 6)
                }
            }
        }
    }

    /// A month's breakdown, under each other on the same days: over its bars the name of each row and its figure, or what the chosen
    /// day has there. The net has the scale and the colors of the other view.
    private func rows(_ columns: Columns, _ height: Double) -> some View {
        let rows = calories.rows ?? [], over = rows.map { $0.name == "net" ? netLines * caption : caption }
        let tall = (height + air - over.reduce(0, +)) / Double(max(rows.count, 1)) - air
        return ZStack(alignment: .topLeading) {
            ForEach(Array(rows.enumerated()), id: \.element.name) { index, row in
                let top = over[..<index].reduce(0, +) + (tall + air) * Double(index), y = { (value: Double) in top + over[index] + row.place(value) * tall }, zero = y(0)
                let said = chosen.map { calories.words(of: row, on: $0, isToday: days[$0].isToday) } ?? row.figure ?? ""
                Text("\(Text(row.title).fontWeight(.semibold).foregroundStyle(.primary)) \(said)").foregroundStyle(chosen == nil ? .secondary : .primary).monospacedDigit()
                    .lineLimit(over[index] > caption ? 2 : 1).minimumScaleFactor(0.5)
                    .frame(width: columns.width - columns.margin, height: over[index], alignment: over[index] > caption ? .bottomLeading : .leading).offset(x: columns.margin, y: top)
                ForEach(row.marks(height: tall, word: columns.word, under: 6), id: \.value) { mark in
                    columns.level(y(mark.value)).stroke(Color.track, lineWidth: 1)
                    Scale(words: mark.words, columns: columns, at: y(mark.value) + mark.shift)
                }
                columns.level(zero).stroke(Color.aimless, lineWidth: 1)
                ForEach(row.values.indices, id: \.self) { day in
                    if let value = row.values[day] {  // a thin mark for 0
                        let bar = row.bar(value, height: tall)
                        BarShape(cut: bar.cut, down: bar.down).fill(color(row, day))
                            .frame(width: columns.bar, height: bar.long).position(x: columns.middle(day), y: zero + (bar.down ? bar.long : -bar.long) / 2)
                            .opacity(days[day].isToday ? 0.5 : 1)
                    }
                }
            }
        }
    }

    private func color(_ row: WeekRecords.Calories.Row, _ day: Int) -> Color {
        row.name == "net" ? .level(chart?.days[day].level) : .flow(row.name == "eaten" ? "food" : "exercise")
    }

    private func name(_ day: Int) -> some View {
        let date = days[day].date, name = Text(date.weekday(textSize.isAccessibilitySize ? .narrow : .abbreviated))
        return Group {
            if days[day].state == "future" {
                name.foregroundStyle(.secondary).frame(minHeight: 30).accessibilityHidden(true)
            } else {
                Button { open(date) } label: {
                    name.fontWeight(.semibold).frame(maxWidth: .infinity, minHeight: 30).contentShape(Rectangle())
                }
                .foregroundStyle(.tint).accessibilityLabel("Open \(date.text())")
            }
        }
        .lineLimit(1).minimumScaleFactor(0.6)
    }

    private var legend: some View {
        let keys = textSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2)) : AnyLayout(HStackLayout(spacing: 14))
        return keys {
            if calories.days.contains(where: { $0.burned != nil }) { key("Burned", Color.flow("exercise")) }
            if calories.days.contains(where: { $0.eaten != nil }) { key("Eaten", Color.flow("food")) }
        }
        .font(.footnote).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.5).accessibilityHidden(true)
    }

    private func key(_ name: String, _ color: Color) -> some View {
        HStack(spacing: 5) {
            RoundedRectangle(cornerRadius: 2).fill(color).frame(width: 12, height: 10)
            Text(name)
        }
    }
}

// MARK: nutrients

/// A nutrient on each day, as a bar of Day stood upright: a gray track up to the day's goal and what was eaten filling it,
/// which goes on over the track when it is more.
private struct TrackerCard: View {
    let tracker: WeekRecords.Tracker
    let days: [WeekRecords.Entry]
    @Binding var selected: String?
    let open: (Day) -> Void
    private let height = 90.0

    var body: some View {
        let chosen = tracker.days.indices.first { selected == id($0) }
        let average = tracker.average.map { figure($0, tracker.unit) }
        Card {
            VStack(alignment: .leading, spacing: 6) {
                CardHead(id: tracker.name, days: days, chosen: chosen, words: words, open: open) {
                    Text("\(Text(tracker.title).font(.headline)) \(Text(tracker.target?.label ?? "").font(.subheadline).foregroundStyle(.secondary))").lineLimit(1).minimumScaleFactor(0.6)
                        .accessibilityLabel([tracker.title, tracker.target?.label, average.map { "\($0) a day" }].compactMap { $0 }.joined(separator: ", "))
                        .accessibilityAddTraits(.isHeader)
                } figure: {
                    Text("\(quiet(average ?? "—", unit: .subheadline).font(.headline))\(Text(average == nil ? "" : " a day").font(.subheadline).foregroundStyle(.secondary))")
                        .lineLimit(1).minimumScaleFactor(0.6).accessibilityHidden(true)  // the name says it
                }
                if let goals = tracker.goals { GoalWords(goals: goals) }
                WeekPlot(days: days, height: height) { columns in
                    ZStack {
                        TrackPlot(tracker: tracker, days: days, columns: columns, height: height)
                        DayChoice(title: tracker.title, columns: columns, days: days, chosen: chosen, words: words, choose: { selected = id($0) }, open: open)
                    }
                }
            }
        }
    }

    private func id(_ day: Int) -> String { "\(tracker.name) \(day)" }
    private func words(_ day: Int) -> String { tracker.days[day].detail ?? "" }
}

private struct TrackPlot: View {
    let tracker: WeekRecords.Tracker
    let days: [WeekRecords.Entry]
    let columns: Columns
    let height: Double

    var body: some View {
        ZStack(alignment: .topLeading) {
            columns.starts(tracker.goals, height)
            columns.level(height).stroke(Color.aimless, lineWidth: 1)
            ForEach(tracker.days.indices, id: \.self) { day in
                let entry = tracker.days[day]
                if let amount = entry.amount {
                    if let goal = entry.goal, amount < goal { bar(BarShape(cut: false), .track, tall: tracker.height(goal) * height, day) }
                    bar(BarShape(cut: entry.cut), .level(entry.level), tall: max(tracker.height(amount) * height, 2), day)
                    if let goal = entry.goal, amount > goal {
                        Rectangle().fill(Color.card).frame(width: columns.bar, height: 2).position(x: columns.middle(day), y: height * (1 - tracker.height(goal)))
                    }
                } else {
                    Instead(day: days[day], at: day, columns: columns, to: height)
                }
            }
        }
        .accessibilityHidden(true)
    }

    private func bar(_ shape: BarShape, _ color: Color, tall: Double, _ day: Int) -> some View {
        shape.fill(color).frame(width: columns.bar, height: tall).position(x: columns.middle(day), y: height - tall / 2)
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
                let name = Text("\(title)\(Text(count.map { " \($0)×" } ?? "").font(.subheadline).fontWeight(.regular).foregroundStyle(.secondary))").accessibilityLabel(([title] + (count.map { [times($0)] } ?? [])).joined(separator: ", ")).accessibilityAddTraits(.isHeader), sum = quiet(total, unit: .subheadline).monospacedDigit()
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

    private func amount(_ kcal: Double) -> Text {
        Text("\(Text(figure(kcal)).fontWeight(.semibold)) \(Text("kcal").foregroundStyle(.secondary))")
    }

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
                    ZStack(alignment: .trailing) {
                        if !large { amount(rows.map(\.kcal).max { figure($0).count < figure($1).count } ?? 0).hidden() }  // for bars of one length
                        amount(row.kcal)
                    }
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
    // In the bars of the calories: the base burn, paler than the exercise on it, and what stands on each.
    static let base = pair(0xF8D9D5, 0x70494A)
    static let onExercise = pair(0x6B1F17, 0x4A1712)
    static let onFood = pair(0xFFFFFF, 0x05292A)
}

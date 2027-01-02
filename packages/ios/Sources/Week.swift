// The dashboard's answer for a range of days, as packages/diet/README.md describes it. Its words and figures are
// shown as they come; the only arithmetic is where a point, a bar or a line stands.
// Foundation only, so it also compiles into the macOS checks.
import Foundation

/// The ways to choose the days of Week and of Month.
enum WeekKind: String, Decodable {
    case week, last7, month, pastMonth = "past-month"

    static let weeks = [week, last7], months = [month, pastMonth]

    var isMonth: Bool { Self.months.contains(self) }
    var name: String { ["Mon–Sun", "Past 7 days", "Calendar month", "Past month"][at] }
    var current: String { ["This week", "Past 7 days", "This month", "Past month"][at] }  // the one with today
    var step: String { ["week", "7 days", "month", "month"][at] }                         // what an arrow goes by
    private var at: Int { (Self.weeks + Self.months).firstIndex(of: self)! }

    /// The first and the last day of the range that holds a day up to today, as the server has it, for when it cannot say.
    func range(with day: Day, today: Day) -> (start: Day, end: Day) {
        switch self {
        case .week:
            let start = day.adding(-day.daysAfterMonday)
            return (start, start.adding(6))
        case .last7:
            let end = today.adding(-today.days(after: day) / 7 * 7)
            return (end.adding(-6), end)
        case .month: return (day.on(1), day.on(31))
        case .pastMonth:
            // It ends on today's number, or on the last day of a shorter month, and starts after the one before it ends.
            let end = day.on(today.number), last = day.days(after: end) > 0 ? day.on(1).adding(31).on(today.number) : end
            return (last.on(1).adding(-1).on(today.number).adding(1), last)
        }
    }

    /// A day of the range before, or after, the one that holds a day; none when today is in it.
    func beside(_ way: Int, _ day: Day, today: Day) -> Day? {
        let own = range(with: day, today: today), next = way < 0 ? own.start.adding(-1) : own.end.adding(1)
        return today.days(after: range(with: next, today: today).end) > 0 ? next : nil
    }

    /// "Dec 21 – 27", or "December 2026" for a calendar month.
    func dates(from start: Day, to end: Day, seen today: Day) -> String { self == .month ? start.month : start.text(to: end, seen: today) }
}

/// A vertical scale, on which one of the signs is drawn upward.
protocol Upright {
    var up: String { get }  // positive or negative
    var low: Double { get }
    var high: Double { get }
    var ticks: [WeekRecords.Tick] { get }
}

/// Words under each other beside a scale, with their middle at a level of it or so much lower.
struct Mark: Equatable { let words: [String]; let value, shift: Double }

/// What stands at the end of a day's bar: how high it is drawn, the goal whose line can come near it, and whether it stands on its end.
struct BarFigure: Equatable { let value: Double; let goal: Double?; let high: Double; var turned = false }

extension Upright {
    /// Where a value stands, from 0 at the top of the drawing to 1 at its bottom. One beyond an end stands there.
    func place(_ value: Double) -> Double {
        let held = min(max(value, low), high)
        return (up == "negative" ? held - low : high - held) / (high - low)
    }

    /// The bar of a value from the zero line, in a drawing of this height. Its sign says which way it goes, also where the scale ends
    /// at zero: there, as at any end, one that goes on beyond it is cut, and just long enough to see. Of 0 there is a thin mark.
    func bar(_ value: Double, height: Double) -> (long: Double, down: Bool, cut: Bool) {
        let cut = value < low || value > high
        return (max(abs(place(value) - place(0)) * height, cut ? 4 : value == 0 ? 2 : 1), value != 0 && (value > 0) == (up == "negative"), cut)
    }

    /// What stands beside its ticks when the drawing and each word are so high: the number of a net over its side, and the name of a
    /// goal over both. Where that would touch the zero it stands beyond its line, and at zero its number is the zero.
    func marks(height: Double, word: Double) -> [Mark] {
        ticks.map { tick in
            let words = tick.words
            let half = Double(words.count) * word / 2, away = (place(tick.value) - place(0)) * height
            let beyond = half + 1 + max(word / 2 - abs(away), 0)  // off the line, and off the zero's label where that reaches over it
            let shift = tick.value == 0 ? word / 2 - half : abs(away) < half + word / 2 + 4 ? beyond * (away > 0 ? 1 : -1) : 0
            return Mark(words: words, value: tick.value, shift: shift)
        }
    }

    /// The same in a low drawing, which keeps its height: no mark reaches further below it than `under`, and one that would touch the
    /// mark under it stands so much higher than its line.
    func marks(height: Double, word: Double, under: Double) -> [Mark] {
        var floor = height + under
        return ticks.sorted { place($0.value) > place($1.value) }.map { tick in
            let high = Double(tick.words.count) * word, line = place(tick.value) * height, middle = min(line, floor - high / 2)
            floor = middle - high / 2
            return Mark(words: tick.words, value: tick.value, shift: middle - line)
        }
    }

    /// The middle of a bar's figure, which is so high and stands directly beyond the bar's end, or beyond a goal's line
    /// that it would meet there: with the line cut behind it, what is left of that reads as a minus. One on its end would stand too far
    /// away there, and the line goes behind it.
    func middle(of figure: BarFigure, height: Double) -> Double {
        let bar = bar(figure.value, height: height), way = bar.down ? 1.0 : -1
        let near = place(0) * height + way * (max(bar.long, 2) + 2)
        let line = figure.goal.map { way * (place($0) * height - near) } ?? -.infinity  // from the near edge, and 1 to both sides
        let more = !figure.turned && line > -2 && line < figure.high + 3 ? line + 2 : 0
        return near + way * (more + figure.high / 2)
    }

    /// How much lower the drawing begins, and higher it ends, so that its marks reach no further than `over` and `under` beyond the
    /// height that it has, and the figures of its bars not at all.
    func inset(height: Double, word: Double, over: Double, under: Double, figures: [BarFigure] = [], marks: (Double) -> [Mark]) -> (top: Double, bottom: Double) {
        var top = 0.0, bottom = 0.0
        for _ in 0..<20 {  // each of the two changes the other a little
            let own = height - top - bottom
            for mark in marks(own) {
                let middle = place(mark.value) * own + mark.shift, half = Double(mark.words.count) * word / 2
                (top, bottom) = (max(top, half - middle - over), max(bottom, middle + half - own - under))
            }
            for figure in figures {
                let middle = middle(of: figure, height: own), half = figure.high / 2
                (top, bottom) = (max(top, half - middle), max(bottom, middle + half - own))
            }
        }
        return (top, bottom)
    }
}

/// The number of a server's figure such as "665 kcal deficit", where it stands without its words.
func number(of figure: String) -> String { String(figure.prefix { $0 != " " }) }

/// A week, or a month, which is the same with more days.
struct WeekRecords: Decodable, Equatable {
    struct Entry: Decodable, Equatable {
        let date: Day
        let state: String  // counted, empty, today or future
        let label: String?  // under some columns of a month

        var isToday: Bool { state == "today" }
        /// What stands in place of a bar of a week; a counted day without one has a dash.
        var without: String? { ["today": "open", "empty": "no record"][state] }
    }
    struct Net: Decodable, Equatable { let figure: String?; let detail: String }  // "1283 kcal deficit", if there is one
    /// From the last weigh-in before the range, or else the first in it, to the last in it.
    struct Weight: Decodable, Equatable {
        struct Point: Decodable, Equatable { let value: Double; let date: Day }

        let unit: String?
        let from, to: Point?  // none before a second one, and none at all
        let change: Double?
        let way: Way?
        let detail: String?
    }
    /// A level of a scale. That of a net has the name of its side.
    struct Tick: Decodable, Equatable {
        let value: Double
        let label: String
        let side: String?
        let goal: Bool?
        /// What stands beside it, under each other.
        var words: [String] { (goal == true ? ["goal"] : []) + [label] + (side.map { [$0] } ?? []) }
    }
    struct WeightLine: Decodable, Equatable {
        struct Point: Decodable, Equatable { let value: Double; let label: String }

        let low, high: Double
        let ticks: [Tick]
        let points: [Point?]  // one for each day
    }
    /// For a range in which a goal changes: which one held when, and the places of the days on which another one begins.
    struct Goals: Decodable, Equatable { let caption: String; let starts: [Int] }
    /// What was eaten of one nutrient, day by day, against the goal of each day.
    struct Tracker: Decodable, Equatable, Identifiable {
        struct Target: Decodable, Equatable { let label: String }  // "≥ 130 g"
        struct Entry: Decodable, Equatable {
            let amount, goal: Double?
            let level: Double?   // for `Color.level`
            let cut: Bool        // it goes beyond the drawing
            let detail: String?  // what a tap says; none on a day to come
        }

        let name, title, unit: String
        let average: Double?
        let target: Target?
        let goals: Goals?
        let high: Double  // the top of the bars, which begin at 0
        let days: [Entry]

        var id: String { name }

        /// How high an amount stands in the drawing, from 0 to 1.
        func height(_ amount: Double) -> Double { min(amount / high, 1) }
    }
    struct Calories: Decodable, Equatable {
        struct Part: Decodable, Equatable { let type, title: String; let icon: String?; let kcal: Double; let detail: String }
        struct Bar: Decodable, Equatable { let kcal: Double; let parts: [Part] }  // from the bottom
        struct Entry: Decodable, Equatable {
            let net: Double?
            let note: String?  // in place of what was eaten: "no record", or "0 kcal" when nothing was
            let burned, eaten: Bar?
            let line: String?  // all it has to say in the breakdown, when it is chosen
        }
        /// Each day's net from its zero line, and the goal it had.
        struct Net: Decodable, Equatable {
            struct Headline: Decodable, Equatable { let note: String }
            struct Entry: Decodable, Equatable {
                let value, goal: Double?
                let figure: String?  // the net in words
                let level: Double?   // for `Color.level`; none without a goal
                let cut: Bool        // it goes beyond the drawing
                let detail: String?  // what a tap says; none on a day to come
            }
            struct Chart: Decodable, Equatable, Upright {
                /// The names of the sides above and below the zero line; none where a goal's tick has it or nothing is drawn.
                struct Sides: Decodable, Equatable { let up, down: String? }

                let up: String
                let low, high: Double
                let ticks: [Tick]
                let sides: Sides
                let days: [Entry]

                /// Where the words of a day without a bar have room in a drawing of this height: over the zero line and below the
                /// day's goal, or over a goal that leaves none, or else they hang from the zero line.
                func room(goal: Double?, height: Double, least: Double = 32) -> (from: Double, to: Double, hangs: Bool) {
                    let zero = place(0) * height, line = min(goal.map { place($0) * height } ?? 0, zero)
                    return zero - line >= least ? (line, zero, false) : line >= least ? (0, line, false) : (zero, height, true)
                }

                /// The names of the sides, each directly beyond what stands at zero.
                func sideMarks(word: Double) -> [Mark] {
                    let above = ticks.contains { $0.value == 0 && $0.goal == true } ? 2.0 : 1
                    return [(sides.up, -above), (sides.down, 1)].compactMap { name, words in name.map { Mark(words: [$0], value: 0, shift: words * word) } }
                }
            }

            let headline: Headline?  // none before a day can be compared
            let notice: String?      // why there is no goal, or no net at all
            let goals: Goals?
            let chart: Chart?        // none without a base burn

            private enum Keys: CodingKey { case headline, notice, goals, days }
            init(from decoder: Decoder) throws {
                let own = try decoder.container(keyedBy: Keys.self)
                headline = try own.decodeIfPresent(Headline.self, forKey: .headline)
                notice = try own.decodeIfPresent(String.self, forKey: .notice)
                goals = try own.decodeIfPresent(Goals.self, forKey: .goals)
                let none = try !own.contains(.days) || own.decodeNil(forKey: .days)
                chart = none ? nil : try Chart(from: decoder)  // beside them, not nested
            }
        }

        /// One of the three rows of a month's breakdown: eaten, exercise and net.
        struct Row: Decodable, Equatable, Upright {
            let name, title: String
            let figure: String?  // of the whole month
            let up: String
            let low, high: Double
            let ticks: [Tick]
            let values: [Double?]  // one for each day
        }

        let high: Double  // the top of a week's breakdown
        let net: Net
        let days: [Entry]
        let rows: [Row]?  // only of a month

        /// What stands over a row when a day is chosen, in place of the figure of the month.
        func words(of row: Row, on day: Int, isToday: Bool) -> String {
            let soFar = row.name != "exercise" && isToday ? " so far" : ""
            guard row.name == "net" else { return (row.values[day].map { figure($0, "kcal") } ?? (row.name == "eaten" ? "no record" : "none")) + soFar }
            guard let net = net.chart?.days[day].figure else { return "—" }
            let base = days[day].burned?.parts.first { $0.type == "base" }
            return net + (base.map { "\u{a0}· base\u{a0}burn\u{a0}\(figure($0.kcal))" } ?? "")
        }
    }
    struct Share: Decodable, Equatable, Identifiable {
        let type, title: String
        let icon: String?
        let count: Int
        let kcal: Double
        let pct: Double?     // of a food type
        let detail: String?  // of an exercise: its distance and minutes; can be empty

        var id: String { type }
    }
    struct FoodTypes: Decodable, Equatable { let kcal: Double; let rows: [Share] }
    struct Exercises: Decodable, Equatable { let count: Int; let kcal: Double; let rows: [Share] }

    let weightUnit: String
    let profileName: String?
    let kind: WeekKind
    let start, end: Day
    let previous: Day  // a day of the range before
    let next: Day?     // and of the one after; none when today is in this one
    let title: String?  // "This week", "Last month" and so on
    let empty: Bool
    let days: [Entry]
    let net: Net
    let weight: Weight
    let weightLine: WeightLine?
    let calories: Calories?
    let trackers: [Tracker]
    let foodTypes: FoodTypes
    let exercise: Exercises

    /// A day of the range before, or after.
    func beside(_ way: Int) -> Day? { way < 0 ? previous : next }

    /// "Net calories, 1283 kcal deficit, 6 of 7 days"
    var netSpoken: String { ["Net calories", net.figure, net.detail].compactMap { $0 }.joined(separator: ", ") }

    /// "Weight, from 82.8 to 82.1 kg, down 0.7 kg, Dec 20 to Dec 27"
    var weightSpoken: String {
        guard let to = weight.to else { return "Weight, no weigh-in" }
        let unit = weight.unit ?? "", last = figure(to.value, unit)
        let change = weight.change.flatMap { change in weight.way?.words(unit, change) }
        return (["Weight", weight.from.map { "from \(figure($0.value)) to \(last)" } ?? last] + [change, weight.detail].compactMap { $0 }).joined(separator: ", ")
    }
}

/// What the cards of the days share, so that a day stands at the same place in all: a margin for the scale, then equal
/// columns.
struct Columns {
    let margin: Double
    let width: Double  // of the whole card's content
    let count: Int

    var each: Double { (width - margin) / Double(count) }
    /// How high a word of a scale is: all of them have the size in which "surplus" has room in the margin, 11 points in one of 45.
    var word: Double { (margin - 5) * 13 / 40 }
    func middle(_ day: Int) -> Double { margin + (Double(day) + 0.5) * each }

    /// The day whose column is there.
    func day(at x: Double) -> Int? { x >= margin && x < width ? min(Int((x - margin) / each), count - 1) : nil }
}

extension [WeekRecords.Entry] {
    /// Of a month each column is too narrow for words.
    var isMonth: Bool { count > 7 }

    /// How many of them can be chosen: all up to today.
    var reached: Int { (lastIndex { $0.state != "future" } ?? -1) + 1 }
}

/// Words of which a line ends only after a dot, or another mark, and never between a figure and its unit: "Eaten 1919 · Burned 1740".
func unbroken(_ words: String, at mark: String = "·") -> String {
    words.replacingOccurrences(of: " ", with: "\u{a0}").replacingOccurrences(of: "\u{a0}\(mark)\u{a0}", with: "\u{a0}\(mark) ")
}

/// Where a line over the days runs: for each stretch of days with a level, its corners as days from the left and levels.
/// Each day is crossed at its own level from edge to edge, so that a changed goal is a step.
func steps(_ levels: [Double?]) -> [[CGPoint]] {
    var runs: [[CGPoint]] = []
    for (day, level) in levels.enumerated() {
        guard let level else { continue }
        if day == 0 || levels[day - 1] == nil { runs.append([]) }
        runs[runs.count - 1] += [CGPoint(x: Double(day), y: level), CGPoint(x: Double(day + 1), y: level)]
    }
    return runs
}

extension WeekRecords.Calories.Bar {
    /// Where its parts stand when a bar of `high` has this height: their distance from the bottom and their own height.
    /// A part without calories has no place.
    func places(high: Double, height: Double) -> [(part: Int, bottom: Double, height: Double)] {
        var bottom = 0.0
        return parts.enumerated().compactMap { index, part in
            guard part.kcal > 0 else { return nil }
            let place = (part: index, bottom: bottom, height: part.kcal / high * height)
            bottom += place.height
            return place
        }
    }
}

/// The part that a tap means, of the bar in its half of its day: the one it is on, or else the nearest, unless that is further
/// away than a finger is wide.
func nearest(_ point: CGPoint, in places: [CGRect], of columns: Columns, within reach: Double = 22) -> Int? {
    func half(_ x: Double) -> Double { ((x - columns.margin) / columns.each * 2).rounded(.down) }
    func distance(_ part: Int) -> Double { max(places[part].minY - point.y, 0, point.y - places[part].maxY) }
    return places.indices.filter { half(places[$0].midX) == half(point.x) }.min { distance($0) < distance($1) }.flatMap { distance($0) <= reach ? $0 : nil }
}

extension AgentAPI {
    /// The range of this kind that holds the day.
    func week(_ kind: WeekKind, _ day: Day, today: Day) async throws -> WeekRecords {
        try await call("v1/dashboard/range/\(kind.rawValue)/\(day.iso)/\(today.iso)", timeout: 15, as: WeekRecords.self)
    }
}

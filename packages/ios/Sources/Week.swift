// The dashboard's answer for a range of days, as packages/diet/README.md describes it. Its words and figures are
// shown as they come; the only arithmetic is where a point, a bar or a line stands.
// Foundation only, so it also compiles into the macOS checks.
import Foundation

/// The ways to choose the days of Week.
enum WeekKind: String, Decodable, CaseIterable {
    case week, last7

    var name: String { self == .week ? "Mon–Sun" : "Last 7 days" }
    var current: String { self == .week ? "This week" : "Last 7 days" }  // the one with today
    var step: String { self == .week ? "week" : "7 days" }               // what an arrow goes by

    /// The first and the last day of the range that holds a day up to today, as the server has it, for when it cannot say.
    func range(with day: Day, today: Day) -> (start: Day, end: Day) {
        let start = self == .week ? day.adding(-day.daysAfterMonday) : today.adding(-today.days(after: day) / 7 * 7 - 6)
        return (start, start.adding(6))
    }
}

struct WeekRecords: Decodable, Equatable {
    struct Entry: Decodable, Equatable {
        let date: Day
        let state: String  // counted, empty, today or future

        var isToday: Bool { state == "today" }
        /// What stands in place of a bar; a counted day without one has a dash.
        var without: String? { ["today": "open", "empty": "no record"][state] }
    }
    struct Net: Decodable, Equatable { let value: Double?; let unit, detail: String }
    /// From the last weigh-in before the range, or else the first in it, to the last in it.
    struct Weight: Decodable, Equatable {
        struct Point: Decodable, Equatable { let value: Double; let date: Day }

        let unit: String?
        let from, to: Point?  // none before a second one, and none at all
        let change: Double?
        let way: Way?
        let detail: String?
    }
    /// A level of a scale.
    struct Tick: Decodable, Equatable { let value: Double; let label: String; let goal: Bool? }
    struct WeightLine: Decodable, Equatable {
        struct Point: Decodable, Equatable { let value: Double; let label: String }

        let low, high: Double
        let ticks: [Tick]
        let points: [Point?]  // one for each day
    }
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
            let note: String?  // in place of what was eaten
            let burned, eaten: Bar?
            let line: String?  // all it has to say in the breakdown, when it is chosen
        }
        /// Each day's net from its zero line, and the goal it had.
        struct Net: Decodable, Equatable {
            struct Headline: Decodable, Equatable { let note: String }
            struct Entry: Decodable, Equatable {
                let value, goal: Double?
                let level: Double?   // for `Color.level`; none without a goal
                let cut: Bool        // it goes beyond the drawing
                let detail: String?  // what a tap says; none on a day to come
            }
            struct Chart: Decodable, Equatable {
                let up: String  // the sign that is drawn upward: positive or negative
                let low, high: Double
                let ticks: [Tick]
                let days: [Entry]

                /// Where a value stands, from 0 at the top of the drawing to 1 at its bottom.
                func place(_ value: Double) -> Double {
                    let held = min(max(value, low), high)
                    return (up == "negative" ? held - low : high - held) / (high - low)
                }

                /// Where the words of a day without a bar have room in a drawing of this height: over the zero line and below the
                /// day's goal, or over a goal that leaves none, or else they hang from the zero line.
                func room(goal: Double?, height: Double, least: Double = 32) -> (from: Double, to: Double, hangs: Bool) {
                    let zero = place(0) * height, line = min(goal.map { place($0) * height } ?? 0, zero)
                    return zero - line >= least ? (line, zero, false) : line >= least ? (0, line, false) : (zero, height, true)
                }

                /// On which side of its line the name of a goal stands: beside it, or beyond it where the zero is too near,
                /// above (-1) or below (1).
                func aside(_ goal: Double) -> Int {
                    let line = place(goal), zero = place(0)
                    return abs(line - zero) >= 0.16 ? 0 : line > zero ? 1 : -1
                }
            }

            let headline: Headline?  // none before a day can be compared
            let notice: String?      // why there is no goal, or no net at all
            let chart: Chart?        // none without a base burn

            private enum Keys: CodingKey { case headline, notice, days }
            init(from decoder: Decoder) throws {
                let own = try decoder.container(keyedBy: Keys.self)
                headline = try own.decodeIfPresent(Headline.self, forKey: .headline)
                notice = try own.decodeIfPresent(String.self, forKey: .notice)
                let none = try !own.contains(.days) || own.decodeNil(forKey: .days)
                chart = none ? nil : try Chart(from: decoder)  // beside them, not nested
            }
        }

        let high: Double  // the top of the breakdown
        let net: Net
        let days: [Entry]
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
    let start, end: Day
    let previous: Day  // a day of the range before
    let next: Day?     // and of the one after; none when today is in this one
    let title: String?  // "This week", "Last week" and so on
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

    /// "Net calories, down 1283 kcal, 6 of 7 days"
    var netSpoken: String {
        (["Net calories"] + [net.value.map { Way($0).words(net.unit, $0) }, net.detail].compactMap { $0 }).joined(separator: ", ")
    }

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
    func middle(_ day: Int) -> Double { margin + (Double(day) + 0.5) * each }

    /// The day whose column is there.
    func day(at x: Double) -> Int? { x >= margin && x < width ? min(Int((x - margin) / each), count - 1) : nil }
}

extension [WeekRecords.Entry] {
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

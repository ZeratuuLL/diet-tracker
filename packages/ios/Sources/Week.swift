// The dashboard's answer for a calendar week, as packages/diet/README.md describes it. Its words and figures are
// shown as they come; the only arithmetic is where a point, a bar or a line stands.
// Foundation only, so it also compiles into the macOS checks.
import Foundation

struct WeekRecords: Decodable, Equatable {
    struct Entry: Decodable, Equatable {
        let date: Day
        let state: String  // counted, empty, today or future

        var isToday: Bool { state == "today" }
    }
    struct Net: Decodable, Equatable { let value: Double?; let unit, note: String }
    struct Weight: Decodable, Equatable {
        let value: Double?
        let unit: String?
        let note: String
        let change: DayRecords.WeightChange?
    }
    struct WeightLine: Decodable, Equatable {
        struct Mark: Decodable, Equatable { let value: Double; let label: String }

        let low, high: Double
        let ticks: [Mark]
        let points: [Mark?]  // one for each day
    }
    /// What was eaten of one thing, day by day, against the goal of each day.
    struct Tracker: Decodable, Equatable, Identifiable {
        struct Entry: Decodable, Equatable {
            let amount, goal, pct: Double?
            let detail: String  // what a tap says; empty without an amount
        }

        let name, title, unit: String
        let kind: String  // as in `TargetRow`
        let noGoal: String?  // words for a week in which no day has one
        let average, pct: Double?
        let pctNote: String?  // over how many days, when not over all that count
        let high, highPct: Double  // the tops of the two views
        let days: [Entry]

        var id: String { name }

        func headline(percent: Bool) -> (figure: String, rest: String) {
            if percent { return pct.map { (figure($0, "%"), pctNote.map { " · " + $0 } ?? " of goal") } ?? ("—", "") }
            return average.map { (figure($0, unit), " a day") } ?? ("—", "")
        }

        /// How high a day's bar is, from 0 to 1; without an amount, or a percentage where that is wanted, there is none.
        func bar(_ day: Entry, percent: Bool) -> Double? { percent ? day.pct.map { $0 / highPct } : day.amount.map { $0 / high } }
        func line(_ day: Entry, percent: Bool) -> Double? { day.goal.map { percent ? 100 / highPct : $0 / high } }
    }
    /// Two bars for each day on one scale, which ends at `high`.
    struct Calories: Decodable, Equatable {
        struct Part: Decodable, Equatable { let type, title: String; let icon: String?; let kcal: Double; let detail: String }
        struct Bar: Decodable, Equatable { let kcal: Double; let parts: [Part] }  // from the bottom
        struct Goal: Decodable, Equatable { let note: String?; let spoken, detail: String }  // the detail is what a tap says
        struct Headline: Decodable, Equatable { let note: String }
        struct Entry: Decodable, Equatable {
            let net, budget: Double?
            let note: String?  // in place of what was eaten
            let burned, eaten: Bar?
            let goal: Goal?

            var details: [String] { ((burned?.parts ?? []) + (eaten?.parts ?? [])).map(\.detail) + (goal.map { [$0.detail] } ?? []) }
        }

        let high: Double
        let headline: Headline?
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

    let start, end: Day
    let title: String?  // "This week" or "Last week"
    let empty: Bool
    let partial: String?
    let days: [Entry]
    let net: Net
    let weight: Weight
    let weightLine: WeightLine?
    let calories: Calories?
    let noGoals: String?  // why there are no percentages at all
    let trackers: [Tracker]
    let foodTypes: FoodTypes
    let exercise: Exercises

    /// "since Dec 20", with the year when the same date came again in between.
    var weightSince: String? {
        weight.change.map { "since \($0.since.text(year: $0.since.noon <= end.adding(-365).noon, weekday: false))" }
    }

    /// "Weight, down 0.7 kg since Dec 20, 82.1 kg on Dec 27"
    var weightSpoken: String {
        var parts = ["Weight"]
        if let value = weight.value {
            if let change = weight.change, let since = weightSince {
                parts.append("\(change.value == 0 ? "no change" : "\(change.direction) \(figure(abs(change.value), weight.unit ?? ""))") \(since)")
            } else { parts.append(figure(value, weight.unit ?? "")) }
        }
        return (parts + [weight.note]).joined(separator: ", ")
    }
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

/// The place that a tap means: the one it is on, or else the nearest, unless that is further away than a finger is wide.
func nearest(_ point: CGPoint, in places: [CGRect], within reach: Double = 22) -> Int? {
    func distance(_ place: CGRect) -> Double {
        hypot(max(place.minX - point.x, 0, point.x - place.maxX), max(place.minY - point.y, 0, point.y - place.maxY))
    }
    return places.indices.min { distance(places[$0]) < distance(places[$1]) }.flatMap { distance(places[$0]) <= reach ? $0 : nil }
}

extension AgentAPI {
    func week(_ day: Day, today: Day) async throws -> WeekRecords {
        try await call("v1/dashboard/week/\(day.iso)/\(today.iso)", timeout: 15, as: WeekRecords.self)
    }
}

// The dashboard's three answers, as packages/diet/README.md describes them, and how their figures are written.
// Every figure is final: nothing here adds, rounds or converts.
// Foundation only, so it also compiles into the macOS checks.
import Foundation

/// A calendar day, the same wherever it is read.
struct Day: Decodable, Hashable {
    let iso: String  // YYYY-MM-DD
    let noon: Date   // in UTC, only to count and to write days

    private static let calendar: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        return calendar
    }()

    init?(_ iso: String) {
        let parts = iso.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3,
              let noon = Self.calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2], hour: 12))
        else { return nil }
        self.init(noon: noon)
    }

    private init(noon: Date) {
        let parts = Self.calendar.dateComponents([.year, .month, .day], from: noon)
        iso = String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
        self.noon = noon
    }

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        guard let day = try Day(value.decode(String.self)) else {
            throw DecodingError.dataCorruptedError(in: value, debugDescription: "not a day")
        }
        self = day
    }

    /// The day it is on this device.
    static func today(_ now: Date = .now, in zone: TimeZone = .current) -> Day {
        var local = calendar
        local.timeZone = zone
        let parts = local.dateComponents([.year, .month, .day], from: now)
        return Day(noon: calendar.date(from: DateComponents(year: parts.year, month: parts.month, day: parts.day, hour: 12))!)
    }

    func adding(_ days: Int) -> Day { Day(noon: Self.calendar.date(byAdding: .day, value: days, to: noon)!) }

    /// "Wed, Dec 30", or "Dec 30" without the weekday, or "Dec 30, 2026" with the year.
    func text(year: Bool = false, weekday: Bool = true) -> String {
        let style = Date.FormatStyle(calendar: Self.calendar, timeZone: .gmt).month(.abbreviated).day()
        return noon.formatted(year ? style.year() : weekday ? style.weekday(.abbreviated) : style)
    }
}

/// A figure exactly as the server gave it.
func figure(_ value: Double, _ unit: String = "") -> String {
    let number = value == value.rounded() ? String(Int(value)) : "\(value)"
    return number + (unit.isEmpty || unit == "%" ? unit : " " + unit)
}

struct Totals: Decodable, Equatable {
    let kcalEaten, kcalBurned, kcalNet, proteinG, fatG, carbsG, fiberG: Double
}

/// A day against one of its targets, computed by the server.
struct TargetRow: Decodable, Equatable, Identifiable {
    let name, unit: String
    let target, extra, budget, eaten, pct, left, over, scale: Double

    var id: String { name }
    var title: String {
        ["kcal": "Calories", "protein_g": "Protein", "fat_g": "Fat", "carbs_g": "Carbs", "fiber_g": "Fiber"][name] ?? name
    }
    var ofTarget: String { "of \(figure(target, unit))" }
    var rest: String { over > 0 ? "\(figure(over, unit)) over" : "\(figure(left, unit)) left" }
    var exercise: String? { extra > 0 ? "Extra from exercise: \(figure(extra, unit))" : nil }

    /// The row as VoiceOver reads it.
    var spoken: String {
        "\(title): \(figure(eaten)) \(ofTarget), \(figure(pct, "%")), \(rest)." + (exercise.map { " \($0)." } ?? "")
    }
}

struct DayRecords: Decodable, Equatable {
    struct Split: Decodable, Equatable {
        let proteinPct, fatPct, carbsPct: Double
        let proteinKcal, fatKcal, carbsKcal: Double?  // an older server sends only the shares
    }
    struct Food: Decodable, Equatable, Identifiable {
        let id: String
        let name: String
        let kcal, proteinG, fatG, carbsG, fiberG: Double
    }
    struct Exercise: Decodable, Equatable, Identifiable {
        let id: String
        let name: String
        let kcal: Double
    }
    struct Weight: Decodable, Equatable { let value: Double; let unit: String }
    struct WeightChange: Decodable, Equatable {
        let value: Double
        let since: Day

        var symbol: String { value < 0 ? "arrow.down" : value > 0 ? "arrow.up" : "equal" }
        var direction: String { value < 0 ? "down" : value > 0 ? "up" : "no change," }
    }
    struct Summary: Decodable, Equatable { let text: String; let confirmedAt: String }

    let date: Day
    let hasRecords: Bool  // food or exercise; a day without them can still have a weight or a summary
    let totals: Totals
    let split: Split?
    let targets: [TargetRow]?  // an older server sends none
    let food: [Food]
    let exercise: [Exercise]
    let weight: Weight?
    let weightChange: WeightChange?
    let summary: Summary?

    var isEmpty: Bool { !hasRecords && weight == nil && summary == nil }

    /// "since Dec 29", with the year when the same date came again in between.
    var weightSince: String? {
        weightChange.map { "since \($0.since.text(year: $0.since.noon <= date.adding(-365).noon, weekday: false))" }
    }

    /// The weight as VoiceOver reads it: "Weight, 81.2 kg, down 0.5 kg since Dec 29".
    var weightSpoken: String? {
        guard let weight else { return nil }
        let shown = "Weight, \(figure(weight.value, weight.unit))"
        guard let change = weightChange, let since = weightSince else { return shown }
        return "\(shown), \(change.direction) \(figure(abs(change.value), weight.unit)) \(since)"
    }
}

struct Point: Decodable, Equatable {
    let date: Day
    let value: Double
}

struct PeriodRecords: Decodable, Equatable {
    struct Entry: Decodable, Equatable {
        let date: Day
        let hasRecords: Bool
        let totals: Totals

        private enum Keys: CodingKey { case date, hasRecords }
        init(from decoder: Decoder) throws {
            let own = try decoder.container(keyedBy: Keys.self)
            date = try own.decode(Day.self, forKey: .date)
            hasRecords = try own.decode(Bool.self, forKey: .hasRecords)
            totals = try Totals(from: decoder)  // beside them, not nested
        }
    }
    struct Averages: Decodable, Equatable { let kcalEaten, kcalBurned, proteinG, fatG, carbsG, fiberG: Double }
    struct Trend: Decodable, Equatable { let unit: String?; let points: [Point]; let change: Double? }

    let start, end: Day
    let daysWithRecords: Int
    let perDay: [Entry]  // every day, oldest first
    let averages: Averages?
    let weight: Trend

    var isEmpty: Bool { averages == nil && weight.points.isEmpty }
}

struct ScanRecords: Decodable, Equatable {
    /// What a scan may measure; a scan, or the change between two, can lack any of it.
    struct Measures: Decodable, Equatable {
        let totalMass, bodyFatPct, fatMass, leanMass, boneMineralContent, visceralFat: Double?

        /// Those that are there, with their names and units.
        func list(_ unit: String?, percent: String = "%") -> [(name: String, text: String)] {
            [("Body fat", bodyFatPct, percent), ("Fat mass", fatMass, unit ?? ""), ("Lean mass", leanMass, unit ?? ""),
             ("Total mass", totalMass, unit ?? ""), ("Bone mineral content", boneMineralContent, unit ?? ""),
             ("Visceral fat", visceralFat, unit ?? "")]
                .compactMap { name, value, unit in value.map { (name, figure($0, unit)) } }
        }
    }
    struct Scan: Decodable, Equatable, Identifiable {
        let id: String
        let date: Day
        let method, note: String?
        let measures: Measures

        private enum Keys: CodingKey { case id, date, method, note }
        init(from decoder: Decoder) throws {
            let own = try decoder.container(keyedBy: Keys.self)
            id = try own.decode(String.self, forKey: .id)
            date = try own.decode(Day.self, forKey: .date)
            method = try own.decodeIfPresent(String.self, forKey: .method)
            note = try own.decodeIfPresent(String.self, forKey: .note)
            measures = try Measures(from: decoder)
        }
    }
    struct Change: Decodable, Equatable {
        let from, to: Day
        let measures: Measures

        private enum Keys: CodingKey { case from, to }
        init(from decoder: Decoder) throws {
            let own = try decoder.container(keyedBy: Keys.self)
            from = try own.decode(Day.self, forKey: .from)
            to = try own.decode(Day.self, forKey: .to)
            measures = try Measures(from: decoder)
        }
    }

    let unit: String?
    let scans: [Scan]  // oldest first
    let change: Change?

    /// One measure over time, without the scans that lack it.
    func points(_ measure: KeyPath<Measures, Double?>) -> [Point] {
        scans.compactMap { scan in scan.measures[keyPath: measure].map { Point(date: scan.date, value: $0) } }
    }
}

extension AgentAPI {
    func day(_ day: Day) async throws -> DayRecords {
        try await call("v1/dashboard/day/\(day.iso)", timeout: 15, as: DayRecords.self)
    }

    func period(_ end: Day, days: Int) async throws -> PeriodRecords {
        try await call("v1/dashboard/period/\(end.iso)/\(days)", timeout: 15, as: PeriodRecords.self)
    }

    func scans() async throws -> ScanRecords {
        try await call("v1/dashboard/scans", timeout: 15, as: ScanRecords.self)
    }
}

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

/// The same with its sign: "+120 kcal", or "−826 kcal" with a minus as wide as the plus.
func signed(_ value: Double, _ unit: String = "") -> String {
    (value < 0 ? "\u{2212}" : value > 0 ? "+" : "") + figure(abs(value), unit)
}

struct Totals: Decodable, Equatable {
    let kcalEaten, proteinG, fatG, carbsG, fiberG: Double
}

/// What a day's body and exercise burned, and eaten minus both, computed by the server.
struct Energy: Decodable, Equatable {
    let resting: Double?  // the base burn
    let exercise: Double
    let net: Double?  // not without food or without a base burn
}

/// A day against its calorie budget or one of its targets, computed by the server.
struct TargetRow: Decodable, Equatable, Identifiable {
    let name, unit: String
    let kind: String  // "limit", not to be passed, or "reach"
    let target, extra, budget, eaten, pct, left, over: Double  // the budget is the target and what exercise adds

    var id: String { name }
    var title: String {
        ["kcal": "Calorie budget", "protein_g": "Protein", "fat_g": "Fat", "carbs_g": "Carbs", "fiber_g": "Fiber"][name] ?? name
    }
    var ofBudget: String { "of \(figure(budget, unit))" }
    var rest: String { over > 0 ? "\(figure(over, unit)) over" : "\(figure(left, unit)) left" }
    /// What the budget consists of, if exercise added to it.
    var sum: String? { extra > 0 ? "\(figure(target)) + \(figure(extra)) exercise" : nil }
    /// The row as VoiceOver reads it: in short, and with what was eaten.
    var spokenShare: String { "\(title), \(figure(pct, "%")) \(ofBudget), \(rest)" }
    var spoken: String {
        "\(title): \(figure(eaten, unit)) eaten, \(figure(pct, "%")) \(ofBudget), \(rest)"
            + (extra > 0 ? ", \(figure(target)) plus \(figure(extra)) from exercise" : "")
    }
    /// How much of the bar is filled.
    var fraction: Double { min(eaten / budget, 1) }
}

/// What the day's calories are made of, computed by the server: of the budget, with what is left of it, or of what was eaten.
struct CalorieParts: Decodable, Equatable {
    struct Slice: Decodable, Equatable, Identifiable {
        let name: String  // protein, fat, carbs, other or left
        let kcal, pct: Double

        var id: String { name }
        var title: String { name.capitalized }
    }

    let whole: String  // "budget" or "eaten"
    let total: Double
    let slices: [Slice]

    /// "12% of budget"
    func share(_ slice: Slice) -> String { "\(figure(slice.pct, "%")) of \(whole == "budget" ? "budget" : "calories eaten")" }
    func spoken(_ slice: Slice) -> String { "\(slice.title), \(figure(slice.kcal, "kcal")), \(share(slice))" }

    /// Where each slice ends on the ring, from 0 to 1. A tiny one is drawn wide enough to see.
    var ends: [Double] {
        let widths = slices.map { max($0.kcal / total, 0.015) }, whole = widths.reduce(0, +)
        return widths.indices.map { widths[...$0].reduce(0, +) / whole }
    }

    /// The slice at a place on the ring.
    func slice(at place: Double) -> Slice? { zip(slices, ends).first { place < $1 }?.0 }
}

/// A color as red, green and blue from 0 to 1.
struct Tone {
    let red, green, blue: Double

    init(_ hex: Int) { (red, green, blue) = (Double(hex >> 16) / 255, Double(hex >> 8 & 0xFF) / 255, Double(hex & 0xFF) / 255) }

    var hex: Int { [red, green, blue].reduce(0) { $0 << 8 | Int(($1 * 255).rounded()) } }

    /// How a budget or target stands: a limit goes from green to red as it is used up, a target to reach from red to green.
    static func status(_ kind: String, _ fraction: Double, dark: Bool) -> Tone {
        let green = Tone(dark ? 0x3CB878 : 0x2FA866), yellow = Tone(dark ? 0xE5B93A : 0xE3B01C)
        let orange = Tone(dark ? 0xF08D45 : 0xEE8130), red = Tone(dark ? 0xE85F55 : 0xDC4A41)
        let points: [(Double, Tone)] = kind == "reach" ? [(0, red), (0.4, orange), (0.7, yellow), (1, green)]
            : [(0, green), (0.5, green), (0.75, yellow), (0.9, orange), (1, red)]
        guard let next = points.firstIndex(where: { fraction < $0.0 }) else { return points.last!.1 }
        guard next > 0 else { return points[0].1 }
        let (from, to) = (points[next - 1], points[next])
        return from.1.mixed(with: to.1, (fraction - from.0) / (to.0 - from.0))
    }

    /// Between the two in OKLCH, where the colors on the way stay clear.
    private func mixed(with other: Tone, _ part: Double) -> Tone {
        let (a, b) = (lch, other.lch)
        let l = a.l + (b.l - a.l) * part, c = a.c + (b.c - a.c) * part, h = a.h + (b.h - a.h) * part
        return Tone(l: l, a: c * cos(h), b: c * sin(h))
    }

    // Björn Ottosson's OKLab, from and to sRGB.
    private var lch: (l: Double, c: Double, h: Double) {
        let (r, g, b) = (Self.linear(red), Self.linear(green), Self.linear(blue))
        let l = cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
        let m = cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
        let s = cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
        let x = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
        let y = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
        return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, hypot(x, y), atan2(y, x))
    }

    private init(l: Double, a: Double, b: Double) {
        let x = pow(l + 0.3963377774 * a + 0.2158037573 * b, 3)
        let y = pow(l - 0.1055613458 * a - 0.0638541728 * b, 3)
        let z = pow(l - 0.0894841775 * a - 1.2914855480 * b, 3)
        red = Self.shown(4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z)
        green = Self.shown(-1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z)
        blue = Self.shown(-0.0041960863 * x - 0.7034186147 * y + 1.7076147010 * z)
    }

    private static func linear(_ value: Double) -> Double { value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4) }
    private static func shown(_ value: Double) -> Double {
        let value = min(max(value, 0), 1)
        return value <= 0.0031308 ? value * 12.92 : 1.055 * pow(value, 1 / 2.4) - 0.055
    }
}

struct DayRecords: Decodable, Equatable {
    struct Food: Decodable, Equatable, Identifiable {
        let id: String
        let name: String
        let kcal, proteinG, fatG, carbsG, fiberG: Double
    }
    struct Exercise: Decodable, Equatable, Identifiable {
        let id: String
        let name: String  // in the person's own words
        let kcal: Double
        let type: String?
        let minutes, distance: Double?  // only as stated
        let distanceUnit: String?

        /// The types and their icons; every other record keeps its name in the list.
        private static let symbols = [
            "walking": "figure.walk", "running": "figure.run", "hiking": "figure.hiking", "cycling": "figure.outdoor.cycle",
            "swimming": "figure.pool.swim", "strength": "figure.strengthtraining.traditional", "cardio": "bolt.heart.fill",
            "yoga": "figure.mind.and.body", "sports": "soccerball",
        ]
        private var known: String? { type.flatMap { Self.symbols[$0] } }

        var symbol: String { known ?? "figure" }
        /// Beside the icon: "5 km · 28 min", nothing when no amount was stated, or the name when the icon does not say what it was.
        var shown: String { known == nil ? name : amount }
        /// "Running · 5 km run", or nothing when the name is there already.
        var details: String? { known == nil ? nil : "\(title) · \(name)" }
        var spoken: String { "\(title), \(name), \(figure(kcal, "kcal"))" }

        private var title: String { known == nil ? "Other" : type!.capitalized }
        private var amount: String {
            [distance.map { figure($0, distanceUnit ?? "") }, minutes.map { figure($0, "min") }].compactMap { $0 }.joined(separator: " · ")
        }
    }
    struct Weight: Decodable, Equatable { let value: Double; let unit: String }
    struct WeightChange: Decodable, Equatable {
        let value: Double
        let since: Day

        var symbol: String { value < 0 ? "arrow.down" : value > 0 ? "arrow.up" : "equal" }
        var direction: String { value < 0 ? "down" : value > 0 ? "up" : "no change," }
    }
    /// The weigh-ins of the days up to and including this one, at most one for each.
    struct WeightTrend: Decodable, Equatable {
        let days: Int
        let start, end: Day
        let unit: String?
        let points: [Point]  // oldest first

        /// "2 weigh-ins in the 14 days to Dec 30, from 81.7 kg on Dec 29 to 81.2 kg on Dec 30"
        var spoken: String? {
            guard let first = points.first, let last = points.last else { return nil }
            func at(_ point: Point) -> String { "\(figure(point.value, unit ?? "")) on \(point.date.text(weekday: false))" }
            return "\(points.count) \(points.count == 1 ? "weigh-in" : "weigh-ins") in the \(days) days to \(end.text(weekday: false)), "
                + (points.count == 1 ? at(last) : "from \(at(first)) to \(at(last))")
        }
    }
    struct Summary: Decodable, Equatable { let text: String; let confirmedAt: String }

    let date: Day
    let hasRecords: Bool  // food or exercise; a day without them can still have a weight or a summary
    let totals: Totals
    let calories: CalorieParts
    let energy: Energy
    let targets: [TargetRow]
    let food: [Food]
    let exercise: [Exercise]
    let weight: Weight?
    let weightChange: WeightChange?
    let weightTrend: WeightTrend?
    let summary: Summary?

    /// Nothing was recorded; there can still be a budget or targets.
    var isEmpty: Bool { !hasRecords && weight == nil && summary == nil }

    var budget: TargetRow? { targets.first { $0.name == "kcal" } }
    var nutrientTargets: [TargetRow] { targets.filter { $0.name != "kcal" } }

    /// "3 foods · 1 exercise"
    var counts: String {
        [(food.count, "food"), (exercise.count, "exercise")].filter { $0.0 > 0 }
            .map { "\($0) \($1)\($0 == 1 ? "" : "s")" }.joined(separator: " · ")
    }

    /// What was eaten of the nutrients that have no target, which would show them already.
    var otherNutrients: [String] {
        food.isEmpty ? [] : [("protein_g", "Protein", totals.proteinG), ("fat_g", "Fat", totals.fatG), ("carbs_g", "Carbs", totals.carbsG), ("fiber_g", "Fiber", totals.fiberG)]
            .filter { nutrient in !nutrientTargets.contains { $0.name == nutrient.0 } }.map { "\($0.1) \(figure($0.2, "g"))" }
    }

    /// "since Dec 29", with the year when the same date came again in between.
    var weightSince: String? {
        weightChange.map { "since \($0.since.text(year: $0.since.noon <= date.adding(-365).noon, weekday: false))" }
    }

    /// The weight as VoiceOver reads it: "Weight, 81.2 kg, down 0.5 kg since Dec 29", then the weigh-ins before it.
    var weightSpoken: String {
        var shown = "Weight, " + (weight.map { figure($0.value, $0.unit) } ?? "no weigh-in")
        if let weight, let change = weightChange, let since = weightSince {
            shown += ", \(change.direction) \(figure(abs(change.value), weight.unit)) \(since)"
        }
        return [shown, weightTrend?.spoken].compactMap { $0 }.joined(separator: ". ")
    }
}

/// The day's calories as columns: each begins where the one before it ended, and Net runs from zero to the result.
/// Without a net nothing may look like a sum, so each column begins at zero. The figures are the server's.
struct Waterfall {
    enum Kind { case increase, decrease, net }
    struct Column {
        let name: String
        let kind: Kind
        let value, start: Double

        var end: Double { start + value }
        var text: String { signed(value) }
        var spoken: String { "\(name) \(signed(value, "kcal"))" }
    }

    static let height = 48.0
    let columns: [Column]
    let connectors: [Int]  // the columns from whose end a line leads to the next one
    private let heights: [Double: Double]

    init(_ day: DayRecords) {
        let energy = day.energy, chained = energy.net != nil
        var columns: [Column] = []
        func add(_ name: String, _ value: Double, _ kind: Kind) {
            columns.append(Column(name: name, kind: kind, value: value, start: chained ? columns.last?.end ?? 0 : 0))
        }
        if !day.food.isEmpty { add("Eaten", day.totals.kcalEaten, .increase) }
        if let base = energy.resting { add("Base burn", -base, .decrease) }
        if energy.exercise > 0 { add("Exercise", -energy.exercise, .decrease) }
        if let net = energy.net { columns.append(Column(name: "Net", kind: .net, value: net, start: 0)) }
        self.columns = columns
        connectors = chained ? columns.indices.dropLast().filter { columns[$0].value != 0 } : []
        heights = Self.heights(of: Set(columns.flatMap { [$0.start, $0.end] } + [0]).sorted())
    }

    /// How high above the lower edge a number of calories is.
    func height(of level: Double) -> Double { heights[level]! }

    var spoken: String { columns.map(\.spoken).joined(separator: ", ") }

    /// In proportion, but at least 2 apart, so that also a small difference shows. The web page does the same.
    private static func heights(of levels: [Double]) -> [Double: Double] {
        guard let low = levels.first, let high = levels.last, high > low else { return [0: height / 2] }
        var heights = [low: 0.0], before = 0.0
        for (at, level) in levels.enumerated().dropFirst() {
            before = min(max((level - low) / (high - low) * height, before + 2), height - 2 * Double(levels.count - 1 - at))
            heights[level] = before
        }
        return heights
    }
}

struct Point: Decodable, Equatable {
    let date: Day
    let value: Double
}

/// Where a line has its points: by date between two days, and between its lowest and highest value.
func places(_ points: [Point], from start: Day, to end: Day, in size: CGSize, edge: Double) -> [CGPoint] {
    guard let low = points.map(\.value).min(), let high = points.map(\.value).max() else { return [] }
    let span = end.noon.timeIntervalSince(start.noon)
    return points.map { point in
        CGPoint(x: edge + (span > 0 ? point.date.noon.timeIntervalSince(start.noon) / span * (size.width - 2 * edge) : 0),
                y: high > low ? edge + (high - point.value) / (high - low) * (size.height - 2 * edge) : size.height / 2)
    }
}

struct PeriodRecords: Decodable, Equatable {
    struct Entry: Decodable, Equatable {
        let date: Day
        let hasRecords: Bool
        let totals: Totals
        let energy: Energy

        private enum Keys: CodingKey { case date, hasRecords, energy }
        init(from decoder: Decoder) throws {
            let own = try decoder.container(keyedBy: Keys.self)
            date = try own.decode(Day.self, forKey: .date)
            hasRecords = try own.decode(Bool.self, forKey: .hasRecords)
            energy = try own.decode(Energy.self, forKey: .energy)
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

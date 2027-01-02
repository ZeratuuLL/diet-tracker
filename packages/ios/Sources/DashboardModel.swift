// What the dashboard shows: one of its four views, and the server's latest answer for it.
import SwiftUI

@MainActor @Observable final class DashboardModel {
    enum Page: String, CaseIterable { case day = "Day", week = "Week", month = "Month", scans = "Scans" }

    enum Request: Hashable {
        case day(Day)
        case week(WeekKind, Day, today: Day)  // the range that holds the day
        case period(Day, days: Int)
        case scans
    }

    enum Answer: Equatable {
        case day(DayRecords)
        case week(WeekRecords)
        case period(PeriodRecords)
        case scans(ScanRecords)

        var weightUnit: String {
            switch self {
            case .day(let day): day.weightUnit
            case .week(let week): week.weightUnit
            case .period(let period): period.weightUnit
            case .scans(let scans): scans.weightUnit
            }
        }
        var profileName: String? {
            switch self {
            case .day(let day): day.profileName
            case .week(let week): week.profileName
            case .period(let period): period.profileName
            case .scans(let scans): scans.profileName
            }
        }
    }

    var page = Page.day {
        didSet {
            guard page != oldValue else { return }
            if !opened { show(week: nil) }
            (opened, named) = (false, nil)
        }
    }
    private(set) var today = Day.today()
    private(set) var profileName: String?  // of the latest answer, so that it stays while another one is read
    private var chosen: Day?  // nil: today, also after midnight
    private(set) var weekKind = WeekKind.week
    private var chosenWeek: Day?  // a day of it; nil: the one with today
    private var named: WeekRecords?  // the week that was on screen last
    private var ahead = 0  // the presses of an arrow since then, which wait for the answer: forward, or below 0 back
    private var opened = false  // the day, from a week, which Week still shows if it is the next view
    private var answers: [Request: Answer] = [:]
    private var problems: [Request: APIError] = [:]
    private(set) var savesUnit = false
    private var refusal: String?  // of the last choice of a weight unit
    private var unconfirmed: String?  // the unit that was chosen last, until figures come in it
    @ObservationIgnored private var reads = 0
    @ObservationIgnored private var newest: [Request: Int] = [:]  // the latest started read that an answer shows
    private let api: AgentAPI

    init(api: AgentAPI) {
        self.api = api
        UserDefaults.standard.string(forKey: Self.kindKey).flatMap(WeekKind.init).map { weekKind = $0 }
    }

    private static let kindKey = "weekRange"

    var day: Day { chosen ?? today }

    var request: Request {
        switch page {
        case .day: .day(day)
        case .week: .week(weekKind, chosenWeek ?? today, today: today)
        case .month: .period(today, days: 30)
        case .scans: .scans
        }
    }

    /// An earlier answer stays on screen while it is read again, and when that fails, unless the server refuses the records.
    var answer: Answer? { answers[request] }
    var problem: APIError? { problems[request] }

    /// Why the last choice of a weight unit may not hold, until the next one or another view.
    var unitProblem: String? { savesUnit ? nil : refusal ?? unconfirmed.map { "\($0) is not confirmed. Choose again." } }

    func leaveUnitProblem() { if !savesUnit { (refusal, unconfirmed) = (nil, nil) } }

    func move(_ days: Int) {
        let next = day.adding(days)
        chosen = next == today ? nil : next
    }

    private var week: WeekRecords? { if case .week(let week) = answer { week } else { nil } }

    /// The week whose name and dates are shown: until the answer for another one, still those of the one before.
    var weekShown: WeekRecords? { week ?? (problem == nil ? named : nil) }
    /// Its dates, which the app works out itself when it has no answer to take them from.
    var weekDates: String {
        let range = weekShown.map { ($0.start, $0.end) } ?? weekKind.range(with: chosenWeek ?? today, today: today)
        return range.0.text(to: range.1, seen: today)
    }
    var isCurrentWeek: Bool { week.map { $0.next == nil } ?? (chosenWeek == nil) }

    /// The server says which week is beside one, so a press before its answer waits for it.
    func move(weeks way: Int) {
        guard let week, ahead == 0 else {
            ahead += way
            if problem != nil { Task { await load() } }
            return
        }
        if let next = week.beside(way) { show(week: next) }
    }

    /// Also of the kind that is chosen already, it shows the range with today.
    func choose(_ kind: WeekKind) {
        weekKind = kind
        UserDefaults.standard.set(kind.rawValue, forKey: Self.kindKey)
        show(week: nil)
    }

    private func show(week day: Day?) {
        (chosenWeek, ahead) = (day, 0)
        if day == nil { named = nil }  // what the range with today is called is known before its answer
    }

    /// What follows from the answer for the week on screen.
    private func arrive(at week: WeekRecords) {
        named = week
        if week.next == nil, chosenWeek != nil {
            chosenWeek = nil  // it moves on with the days
            answers[request] = .week(week)
        }
        let waiting = ahead
        ahead = 0
        if waiting != 0, let next = week.beside(waiting) {
            (chosenWeek, ahead) = (next, waiting - waiting.signum())
        }
    }

    func moveToToday() {
        (chosen, opened) = (nil, false)
        show(week: nil)
    }

    /// From a week, which Week shows again when it is the next view.
    func open(_ day: Day) {
        chosen = day == today ? nil : day
        opened = true
        page = .day
        opened = true
    }

    /// Nothing tells of the new unit but the figures, which are read again whatever became of the choice.
    func choose(weightUnit unit: String) async {
        guard !savesUnit else { return }
        (savesUnit, refusal, unconfirmed) = (true, nil, unit)
        do { try await api.save(weightUnit: unit) } catch {
            if let error = error as? APIError, !error.unanswered { (refusal, unconfirmed) = (error.message, nil) }
        }
        answers = answers.filter { $0.key == request }  // the other views have the old one
        await load()
        savesUnit = false
    }

    func load() async {
        if today != .today() { today = .today() }
        let request = request
        reads += 1
        let number = reads
        do {
            let answer: Answer = switch request {
            case .day(let day): .day(try await api.day(day))
            case .week(let kind, let day, let today): .week(try await api.week(kind, day, today: today))
            case .period(let end, let days): .period(try await api.period(end, days: days))
            case .scans: .scans(try await api.scans())
            }
            // Reads can overlap, and one that started earlier must not undo a later one.
            guard number > newest[request] ?? 0 else { return }
            newest[request] = number
            answers[request] = answer
            problems[request] = nil
            profileName = answer.profileName
            if answer.weightUnit == unconfirmed { unconfirmed = nil }
            if case .week(let week) = answer, request == self.request { arrive(at: week) }
        } catch {
            guard !Task.isCancelled, number > newest[request] ?? 0 else { return }
            let problem = error as? APIError ?? APIError(status: 0, code: "failed", message: error.localizedDescription)
            problems[request] = problem
            (named, ahead) = (nil, 0)
            if problem.recordsRefused {
                newest[request] = number
                answers = [:]  // of the other views too: they are of the same records
            }
        }
    }
}

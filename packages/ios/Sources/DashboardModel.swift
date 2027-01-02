// What the dashboard shows: one of its four views, and the server's latest answer for it.
import SwiftUI

@MainActor @Observable final class DashboardModel {
    enum Page: String, CaseIterable { case day = "Day", week = "Week", month = "Month", scans = "Scans" }

    enum Request: Hashable {
        case day(Day)
        case week(WeekKind, Day, today: Day)  // the range that holds the day, also in Month
        case scans
    }

    enum Answer: Equatable {
        case day(DayRecords)
        case week(WeekRecords)
        case scans(ScanRecords)

        var weightUnit: String {
            switch self {
            case .day(let day): day.weightUnit
            case .week(let week): week.weightUnit
            case .scans(let scans): scans.weightUnit
            }
        }
        var profileName: String? {
            switch self {
            case .day(let day): day.profileName
            case .week(let week): week.profileName
            case .scans(let scans): scans.profileName
            }
        }
    }

    var page = Page.day {
        didSet {
            guard page != oldValue else { return }
            show(week: openedFrom?.page == page ? openedFrom?.day : nil)
            (openedFrom, named) = (nil, nil)
        }
    }
    private(set) var today = Day.today()
    private(set) var profileName: String?  // of the latest answer, so that it stays while another one is read
    private var chosen: Day?  // nil: today, also after midnight
    private var kinds = [Page.week: WeekKind.week, .month: .month]  // a choice for each of the two
    private var chosenWeek: Day?  // a day of it; nil: the one with today
    private var named: WeekRecords?  // the week that was on screen last
    private var ahead = 0  // the presses of an arrow since then, which wait for the answer: forward, or below 0 back
    private var openedFrom: (page: Page, day: Day?)?  // the view and its range with the day that was opened, until another view
    private var answers: [Request: Answer] = [:]
    private var problems: [Request: APIError] = [:]
    private(set) var savesUnit = false
    private var refusal: String?  // of the last choice of a weight unit
    private var unconfirmed: String?  // the unit that was chosen last, until figures come in it
    private(set) var savesMark = false
    private var markRefusal: (day: Day, words: String)?  // of the last press that says that nothing was eaten, or takes it back
    private var unconfirmedMark: (day: Day, marked: Bool)?  // that press when no answer came to it, until the day comes so
    @ObservationIgnored private var reads = 0
    @ObservationIgnored private var newest: [Request: Int] = [:]  // the latest started read that an answer shows
    private let api: AgentAPI

    init(api: AgentAPI) {
        self.api = api
        for page in kinds.keys { UserDefaults.standard.string(forKey: key(page)).flatMap(WeekKind.init).map { kinds[page] = $0 } }
    }

    private func key(_ page: Page) -> String { page == .month ? "monthRange" : "weekRange" }

    var day: Day { chosen ?? today }

    var request: Request {
        switch page {
        case .day: .day(day)
        case .week, .month: .week(weekKind, chosenWeek ?? today, today: today)
        case .scans: .scans
        }
    }

    /// An earlier answer stays on screen while it is read again, and when that fails, unless the server refuses the records.
    var answer: Answer? { answers[request] }
    var problem: APIError? { problems[request] }

    /// Why the last choice of a weight unit may not hold, until the next one, another view or new records.
    var unitProblem: String? { savesUnit ? nil : refusal ?? unconfirmed.map { "\($0) is not confirmed. Choose again." } }

    /// Why the last press on "I ate nothing" or "Undo" of this day may not hold, until the next one, another view or new records.
    func markProblem(on day: Day) -> String? {
        savesMark ? nil : markRefusal?.day == day ? markRefusal?.words : unconfirmedMark?.day == day ? "Not confirmed. Try again." : nil
    }

    func leaveProblems() {
        if !savesUnit { (refusal, unconfirmed) = (nil, nil) }
        if !savesMark { (markRefusal, unconfirmedMark) = (nil, nil) }
    }

    func move(_ days: Int) {
        let next = day.adding(days)
        chosen = next == today ? nil : next
    }

    private var week: WeekRecords? { if case .week(let week) = answer { week } else { nil } }

    /// The week whose name and dates are shown: until the answer for another one, still those of the one before.
    var weekShown: WeekRecords? { week ?? (problem == nil ? named : nil) }
    var weekKind: WeekKind { kinds[page] ?? .week }
    /// Its dates, which the app works out itself when it has no answer to take them from.
    var weekDates: String {
        let range = weekShown.map { ($0.start, $0.end) } ?? weekKind.range(with: chosenWeek ?? today, today: today)
        return weekKind.dates(from: range.0, to: range.1, seen: today)
    }
    var isCurrentWeek: Bool { week.map { $0.next == nil } ?? (chosenWeek == nil) }

    /// The server says which week is beside one, so a press before its answer waits for it. When there is none the app works it out.
    func move(weeks way: Int) {
        if let week, ahead == 0 {
            if let next = week.beside(way) { show(week: next) }
        } else if problem == nil { ahead += way } else {
            show(week: weekKind.beside(way, chosenWeek ?? today, today: today))
        }
    }

    /// Also of the kind that is chosen already, it shows the range with today.
    func choose(_ kind: WeekKind) {
        kinds[page] = kind
        UserDefaults.standard.set(kind.rawValue, forKey: key(page))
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
        (chosen, openedFrom) = (nil, nil)
        show(week: nil)
    }

    /// From Week or Month, which shows the same range again when it is the next view.
    func open(_ day: Day) {
        let from = (page, chosenWeek)
        chosen = day == today ? nil : day
        page = .day
        openedFrom = from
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

    /// One press is one write, for the day that was on screen. The day is read again whatever became of it, and nothing is sent again.
    func mark(nothingEaten marked: Bool, on day: Day) async {
        guard !savesMark else { return }
        (savesMark, markRefusal, unconfirmedMark) = (true, nil, nil)
        do { try await api.save(nothingEaten: marked, on: day, today: .today()) } catch {
            if let error = error as? APIError, !error.unanswered { markRefusal = (day, error.message) } else { unconfirmedMark = (day, marked) }
        }
        answers = answers.filter { $0.key == request }  // the day counts in the ranges too
        await load()
        savesMark = false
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
            case .scans: .scans(try await api.scans())
            }
            // Reads can overlap, and one that started earlier must not undo a later one.
            guard number > newest[request] ?? 0 else { return }
            newest[request] = number
            answers[request] = answer
            problems[request] = nil
            profileName = answer.profileName
            if answer.weightUnit == unconfirmed { unconfirmed = nil }
            // A refusal speaks of the records as they were at the press. Each press reads them itself, and a later read may find others.
            if !savesUnit { refusal = nil }
            if !savesMark { markRefusal = nil }
            if case .day(let day) = answer, let (date, marked) = unconfirmedMark, day.date == date,
               day.nothingEaten == marked || !day.takesMark(today: today) { unconfirmedMark = nil }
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

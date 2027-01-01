// What the dashboard shows: one of its four views, and the server's latest answer for it.
import SwiftUI

@MainActor @Observable final class DashboardModel {
    enum Page: String, CaseIterable { case day = "Day", week = "Week", month = "Month", scans = "Scans" }

    enum Request: Hashable {
        case day(Day)
        case week(Day, today: Day)  // its Monday
        case period(Day, days: Int)
        case scans
    }

    enum Answer {
        case day(DayRecords)
        case week(WeekRecords)
        case period(PeriodRecords)
        case scans(ScanRecords)
    }

    var page = Page.day {
        didSet {
            guard page != oldValue else { return }
            if page == .week { chosenWeek = openedFrom }
            openedFrom = nil
        }
    }
    private(set) var today = Day.today()
    private var chosen: Day?  // nil: today, also after midnight
    private var chosenWeek: Day?  // its Monday; nil: the one with today
    private var openedFrom: Day?  // the chosen week with the day that was opened, until another view
    private var answers: [Request: Answer] = [:]
    private var problems: [Request: APIError] = [:]
    @ObservationIgnored private var reads = 0
    @ObservationIgnored private var newest: [Request: Int] = [:]  // the latest started read that an answer shows
    @ObservationIgnored private var outdated = 0  // the latest read from before the weight unit changed
    @ObservationIgnored private var unitChanges = 0
    private let api: AgentAPI

    init(api: AgentAPI) { self.api = api }

    var day: Day { chosen ?? today }
    var week: Day { chosenWeek ?? today.monday }

    var request: Request {
        switch page {
        case .day: .day(day)
        case .week: .week(week, today: today)
        case .month: .period(today, days: 30)
        case .scans: .scans
        }
    }

    /// An earlier answer stays on screen while it is read again, and when that fails, unless the server refuses the records.
    var answer: Answer? { answers[request] }
    var problem: APIError? { problems[request] }

    func move(_ days: Int) {
        let next = day.adding(days)
        chosen = next == today ? nil : next
    }

    func move(weeks: Int) {
        let next = week.adding(7 * weeks)
        chosenWeek = next == today.monday ? nil : next
    }

    func moveToToday() { (chosen, chosenWeek, openedFrom) = (nil, nil, nil) }

    func open(_ day: Day) {
        chosen = day == today ? nil : day
        page = .day
        openedFrom = chosenWeek
    }

    func load(unitChanges changes: Int) async {
        if unitChanges != changes {  // what was read is in the other weight unit
            unitChanges = changes
            outdated = reads
            (answers, problems) = ([:], [:])
        }
        if today != .today() { today = .today() }
        let request = request
        reads += 1
        let number = reads
        do {
            let answer: Answer = switch request {
            case .day(let day): .day(try await api.day(day))
            case .week(let week, let today): .week(try await api.week(week, today: today))
            case .period(let end, let days): .period(try await api.period(end, days: days))
            case .scans: .scans(try await api.scans())
            }
            // Reads can overlap, and one that started earlier must not undo a later one.
            guard number > max(newest[request] ?? 0, outdated) else { return }
            newest[request] = number
            answers[request] = answer
            problems[request] = nil
        } catch {
            guard !Task.isCancelled, number > max(newest[request] ?? 0, outdated) else { return }
            let problem = error as? APIError ?? APIError(status: 0, code: "failed", message: error.localizedDescription)
            problems[request] = problem
            if problem.recordsRefused {
                newest[request] = number
                answers = [:]  // of the other views too: they are of the same records
            }
        }
    }
}

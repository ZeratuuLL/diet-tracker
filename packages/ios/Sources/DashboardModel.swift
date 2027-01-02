// What the dashboard shows: one of its four views, and the server's latest answer for it.
import SwiftUI

@MainActor @Observable final class DashboardModel {
    enum Page: String, CaseIterable { case day = "Day", week = "Week", month = "Month", scans = "Scans" }

    enum Request: Hashable {
        case day(Day)
        case period(Day, days: Int)
        case scans
    }

    enum Answer: Equatable {
        case day(DayRecords)
        case period(PeriodRecords)
        case scans(ScanRecords)

        var weightUnit: String {
            switch self {
            case .day(let day): day.weightUnit
            case .period(let period): period.weightUnit
            case .scans(let scans): scans.weightUnit
            }
        }
    }

    var page = Page.day
    private(set) var today = Day.today()
    private var chosen: Day?  // nil: today, also after midnight
    private var answers: [Request: Answer] = [:]
    private var problems: [Request: APIError] = [:]
    private(set) var savesUnit = false
    private var refusal: String?  // of the last choice of a weight unit
    private var unconfirmed: String?  // the unit that was chosen last, until figures come in it
    @ObservationIgnored private var reads = 0
    @ObservationIgnored private var newest: [Request: Int] = [:]  // the latest started read that an answer shows
    private let api: AgentAPI

    init(api: AgentAPI) { self.api = api }

    var day: Day { chosen ?? today }

    var request: Request {
        switch page {
        case .day: .day(day)
        case .week: .period(today, days: 7)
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

    func moveToToday() { chosen = nil }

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
            case .period(let end, let days): .period(try await api.period(end, days: days))
            case .scans: .scans(try await api.scans())
            }
            // Reads can overlap, and one that started earlier must not undo a later one.
            guard number > newest[request] ?? 0 else { return }
            newest[request] = number
            answers[request] = answer
            problems[request] = nil
            if answer.weightUnit == unconfirmed { unconfirmed = nil }
        } catch {
            guard !Task.isCancelled, number > newest[request] ?? 0 else { return }
            let problem = error as? APIError ?? APIError(status: 0, code: "failed", message: error.localizedDescription)
            problems[request] = problem
            if problem.recordsRefused {
                newest[request] = number
                answers = [:]  // of the other views too: they are of the same records
            }
        }
    }
}

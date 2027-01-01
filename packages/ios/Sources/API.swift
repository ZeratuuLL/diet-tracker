// The server's HTTP interface (packages/agent/server.py) as this app uses it.
// Foundation only, so it also compiles into the macOS checks.
import Foundation

struct Runtime: Decodable, Identifiable, Equatable {
    let name: String
    let installed: Bool
    var id: String { name }
    var label: String { Runtime.label(name) }

    static func label(_ name: String) -> String {
        ["claude-code-local": "Claude Code", "codex-local": "Codex"][name] ?? name
    }
}

struct CatalogModel: Decodable, Identifiable, Hashable {
    let id: String
    let label: String?
    let resolvedId: String?
    let efforts: [String]?
    let defaultEffort: String?

    var title: String { label.flatMap { $0.isEmpty ? nil : $0 } ?? id }
    /// Whether this is the model a choice shows. A plain name may have moved on: a chat saved on Opus 5.5
    /// is not on the Opus 5.6 that "opus" lists now. One without a version runs what is listed.
    func isCurrent(_ id: String, name: String) -> Bool { self.id == id && (name == title || name == plainName(id) ?? id) }
    /// A model can be chosen only when the catalog says which efforts it takes.
    var selectable: Bool { !(efforts ?? []).isEmpty }

    /// The wanted effort if this model takes it, else its default, else its first.
    func effort(for wanted: String) -> String {
        let listed = efforts ?? []
        if listed.contains(wanted) { return wanted }
        if let defaultEffort, listed.contains(defaultEffort) { return defaultEffort }
        return listed.first ?? ""
    }
}

/// "Opus" for the plain name "opus", which states no version. Nil for any other ID.
func plainName(_ id: String) -> String? {
    id.range(of: "^[a-z]+$", options: .regularExpression) == nil ? nil : id.capitalized
}

struct Catalog: Decodable, Equatable {
    let status: String
    let reason: String?
    let models: [CatalogModel]
    /// Known but no longer offered: only a chat already on one can use it.
    let older: [CatalogModel]
}

struct Conversation: Decodable, Identifiable, Equatable {
    let id: String
    let runtime: String
    var model: String
    var modelName: String?  // what a person is shown instead of the ID
    var effort: String
    let createdAt: String
    var preview: String?
    var running: Bool?  // a turn is in progress on the server; only in the list

    var title: String { preview.flatMap { $0.isEmpty ? nil : $0 } ?? "No messages yet" }

    var date: Date? { Date(server: createdAt) }
}

struct ConversationList: Decodable, Equatable {
    let conversations: [Conversation]
}

struct Message: Decodable, Equatable {
    let turn: Int
    let role: String
    let text: String
    let status: String?
    let errorCode: String?
    let reason: String?
}

struct TurnInfo: Decodable, Equatable {
    let turn: Int
    let model: String?
    let modelName: String?
    let effort: String?
    let dismissed: Bool
    let calls: [ToolCall]
    let thinking: [Thinking]
}

struct Transcript: Decodable, Equatable {
    var model: String
    var modelName: String?
    var effort: String
    let messages: [Message]
    let turns: [TurnInfo]

    /// The message whose reply the server is still working on.
    var running: Message? { messages.last { $0.role == "user" && $0.status == "running" } }
}

enum TurnEvent: Equatable {
    case started(turn: Int)
    case text(String)
    /// A tool call as the reply records it.
    case callStarted(call: String, tool: String, at: Int)
    case callEnded(call: String, outcome: String)
    /// The next piece of a block of the model's thinking.
    case thinking(Thinking)
    case finished
}

struct APIError: Error, Equatable {
    /// The HTTP status, or 0 when no usable answer arrived.
    let status: Int
    let code: String
    let message: String
    /// The request certainly never reached the server.
    var neverSent = false

    /// The server answered and refused, so nothing changed.
    var refused: Bool { (400..<500).contains(status) || code == "catalog_unavailable" }
    /// The server cannot use the saved records as they are, so no figure read from them stands any more.
    var recordsRefused: Bool { ["records_invalid", "records_unconverted"].contains(code) }
    /// The server did not say what became of the request: it may have been carried out.
    var unanswered: Bool { status == 0 || status >= 500 && !recordsRefused && code != "records_replaced" }
    /// The app's copy of a model list is out of date.
    var staleCatalog: Bool { ["catalog_unavailable", "model_not_in_catalog", "effort_invalid"].contains(code) }
}

/// Splits a `text/event-stream` body into events. Fed bytes, so a character split across
/// network packets is never decoded in halves.
struct SSEParser {
    private var line: [UInt8] = []
    private var name = "message"
    private var data: [String] = []

    mutating func feed(_ byte: UInt8) -> (name: String, data: String)? {
        guard byte == 0x0A else {
            line.append(byte)
            return nil
        }
        if line.last == 0x0D { line.removeLast() }
        let text = String(decoding: line, as: UTF8.self)
        line.removeAll(keepingCapacity: true)
        if text.isEmpty {
            defer { name = "message"; data = [] }
            return data.isEmpty ? nil : (name, data.joined(separator: "\n"))
        }
        let parts = text.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        var value = parts.count > 1 ? parts[1] : ""
        if value.first == " " { value = value.dropFirst() }
        switch parts[0] {
        case "event": name = String(value)
        case "data": data.append(String(value))
        default: break  // comments (keepalives) and fields this server does not send
        }
        return nil
    }
}

extension TurnEvent {
    init?(name: String, data: String) {
        struct Body: Decodable { let turn: Int?; let text: String?; let callId: String?
                                let tool: String?; let outcome: String?; let at: Int?
                                let index: Int?; let after: Int? }
        guard let body = try? AgentAPI.decoder.decode(Body.self, from: Data(data.utf8)) else { return nil }
        let call = body.callId ?? ""
        switch name {
        case "turn_started": self = .started(turn: body.turn ?? 0)
        case "text": self = .text(body.text ?? "")
        case "call_started": self = .callStarted(call: call, tool: body.tool ?? "", at: body.at ?? 0)
        case "call_ended": self = .callEnded(call: call, outcome: body.outcome ?? "uncertain")
        case "thinking": self = .thinking(Thinking(index: body.index, text: body.text ?? "", at: body.at ?? 0, after: body.after ?? 0))
        case "turn_completed", "turn_failed", "turn_cancelled": self = .finished
        default: return nil
        }
    }
}

/// One tool call of a reply, live or saved.
struct ToolCall: Decodable, Equatable {
    var id: String?  // only while live
    let tool: String
    var outcome: String?  // nil while it runs
    let at: Int  // how many UTF-16 units of the reply's text came before it

    func line(count: Int = 1) -> String {
        let line: String
        switch outcome {
        case nil: line = "Calling tool \(tool)…"
        case "completed": line = "Tool \(tool) succeeded"
        case "failed": line = "Tool \(tool) failed"
        case "cancelled": line = "Tool \(tool) stopped"
        default: line = "Tool \(tool) interrupted, result unknown"
        }
        return count > 1 ? line + " (\(count) calls)" : line
    }
}

/// One block of a model's thinking, live or saved. It is never part of the reply.
struct Thinking: Decodable, Equatable {
    var index: Int?  // which block of the turn; only while live
    var text: String
    let at: Int      // how many UTF-16 units of the reply's text came before it
    let after: Int   // how many tool calls came before it
}

extension [ToolCall] {
    /// Follow a live turn.
    mutating func apply(_ event: TurnEvent) {
        switch event {
        case .callStarted(let call, let tool, let at): append(ToolCall(id: call, tool: tool, at: at))
        case .callEnded(let call, let outcome):
            if let index = lastIndex(where: { $0.id == call }) { self[index].outcome = outcome }
        default: break
        }
    }
}

enum ReplyPart: Equatable {
    case text(String)
    case call(ToolCall, count: Int)
    case thinking(String)
}

/// A reply's text with its calls and thinking where they happened. Neighbouring calls of one tool with
/// the same outcome share a bubble, and neighbouring thinking shares a card. A saved turn that ended
/// without a reply has calls but no text; a running one has its text so far. Same rule as the web client.
func replyParts(_ text: String?, _ calls: [ToolCall], _ thinking: [Thinking] = []) -> [ReplyPart] {
    let units = Array((text ?? "").utf16)
    var parts: [ReplyPart] = []
    var done = 0
    func upTo(_ end: Int) {
        guard end > done else { return }
        parts.append(.text(String(decoding: units[done..<end], as: UTF16.self)))
        done = end
    }
    var waiting = thinking
    func think(upTo calls: Int) {
        for block in waiting where block.after <= calls {
            let thought = block.text.trimmingCharacters(in: .whitespacesAndNewlines)
            if thought.isEmpty { continue }
            upTo(min(block.at, units.count))
            if case .thinking(let last)? = parts.last {
                parts[parts.count - 1] = .thinking(last + "\n\n" + thought)
            } else {
                parts.append(.thinking(thought))
            }
        }
        waiting.removeAll { $0.after <= calls }
    }
    for (number, call) in calls.enumerated() {
        think(upTo: number)
        upTo(min(call.at, units.count))
        if case .call(let last, let count)? = parts.last, call.outcome != nil,
           last.tool == call.tool, last.outcome == call.outcome, last.at == call.at {
            parts[parts.count - 1] = .call(last, count: count + 1)
        } else {
            parts.append(.call(call, count: 1))
        }
    }
    think(upTo: .max)
    upTo(units.count)
    return parts
}

/// The unit of every body weight, which the server keeps for all devices, and what became of a choice of another.
struct WeightUnit: Equatable {
    private(set) var saved: String?        // as the server last said; nil while that is not known
    private(set) var wanted: String?       // on its way to the server
    private(set) var unconfirmed: String?  // sent, and never answered
    private(set) var reading = false
    private(set) var problem: String?

    /// The one to mark as the current one, if any.
    var marked: String? { wanted ?? saved }
    /// Another can be chosen: there is a saved one to go back to.
    var open: Bool { saved != nil && wanted == nil }

    mutating func choose(_ unit: String) { self = WeightUnit(saved: saved, wanted: unit) }

    /// The server's answer to the choice. Without one it is not known which unit is saved until the next read.
    mutating func answered(_ answer: Result<String, APIError>) {
        switch answer {
        case .success(let unit): self = WeightUnit(saved: unit)
        case .failure(let error) where error.unanswered: lose(wanted, error)
        case .failure(let error): self = WeightUnit(saved: saved, problem: error.message)
        }
    }

    /// A read is on its way. What was said about a choice without an answer stands until the read is there.
    mutating func ask() { self = WeightUnit(unconfirmed: unconfirmed, reading: true, problem: unconfirmed == nil ? nil : problem) }

    mutating func read(_ answer: Result<String, APIError>) {
        switch answer {
        case .success(let unit):
            let other = unconfirmed.flatMap { $0 == unit ? nil : "The server still has \(unit). Choose \($0) again." }
            self = WeightUnit(saved: unit, problem: other)
        case .failure(let error): lose(unconfirmed, error)
        }
    }

    private mutating func lose(_ unit: String?, _ error: APIError) {
        self = WeightUnit(unconfirmed: unit, problem: (unit.map { "It is not known whether \($0) was saved. " } ?? "") + error.message)
    }
}

struct AgentAPI {
    let server: URL

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }()

    private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: config)
    }()

    /// The server address a person typed or pasted. `https` is assumed; a page fragment is dropped.
    static func address(_ typed: String) -> URL? {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !text.contains(where: \.isWhitespace),
              var parts = URLComponents(string: text.contains("://") ? text : "https://" + text),
              ["http", "https"].contains(parts.scheme?.lowercased()), let host = parts.host, !host.isEmpty
        else { return nil }
        parts.query = nil
        parts.fragment = nil
        if !parts.path.hasSuffix("/") { parts.path += "/" }
        return parts.url
    }

    func runtimes(timeout: TimeInterval = 60) async throws -> [Runtime] {
        struct Body: Decodable { let runtimes: [Runtime] }
        return try await call("v1/runtimes", timeout: timeout, as: Body.self).runtimes
    }

    func catalog(_ runtime: String, refresh: Bool) async throws -> Catalog {
        try await call("v1/runtimes/\(runtime)/models" + (refresh ? "/refresh" : ""),
                       body: refresh ? [:] : nil, as: Catalog.self)
    }

    /// The saved weight unit, after saving the given one.
    func weightUnit(saving unit: String? = nil) async throws -> String {
        struct Body: Decodable { let weightUnit: String }
        return try await call("v1/preferences", body: unit.map { ["weight_unit": $0] }, timeout: 15, as: Body.self).weightUnit
    }

    func conversations() async throws -> ConversationList {
        try await call("v1/conversations", timeout: 15, as: ConversationList.self)
    }

    func create(runtime: String, model: String, effort: String) async throws -> Conversation {
        try await call("v1/conversations", body: ["runtime": runtime, "model": model, "effort": effort],
                       as: Conversation.self)
    }

    func transcript(_ id: String) async throws -> Transcript {
        try await call("v1/conversations/\(id)", timeout: 10, as: Transcript.self)
    }

    func saveSettings(_ id: String, model: String, effort: String) async throws -> Conversation {
        try await call("v1/conversations/\(id)/settings", body: ["model": model, "effort": effort],
                       as: Conversation.self)
    }

    /// Stop that turn and no other.
    func cancel(_ id: String, turn: Int) async throws {
        struct Body: Decodable {}
        _ = try await call("v1/conversations/\(id)/cancel", body: ["turn": turn], as: Body.self)
    }

    func delete(_ id: String) async throws {
        struct Body: Decodable {}
        _ = try await call("v1/conversations/\(id)/delete", body: [:], timeout: 15, as: Body.self)
    }

    func dismiss(_ id: String, turn: Int) async throws {
        struct Body: Decodable {}
        _ = try await call("v1/conversations/\(id)/dismiss", body: ["turn": turn], as: Body.self)
    }

    /// Send one message and deliver the reply's events until the stream ends. Never retried.
    ///
    /// Throws only when the turn was refused or got no answer at all. A stream that breaks
    /// later just returns: what the server saved is read back either way.
    func turn(_ id: String, text: String, onEvent: @MainActor (TurnEvent) -> Void) async throws {
        let message = ["text": text, "timezone": TimeZone.current.identifier]
        try await stream(makeRequest("v1/conversations/\(id)/turns", body: message), onEvent)
    }

    /// Join the turn in progress: its text and every tool call so far, then the rest as it happens.
    /// Only reads. Throws when the server refused or did not answer; the chat itself says why.
    func follow(_ id: String, onEvent: @MainActor (TurnEvent) -> Void) async throws {
        try await stream(makeRequest("v1/conversations/\(id)/events", body: nil), onEvent)
    }

    private func stream(_ request: URLRequest, _ onEvent: @MainActor (TurnEvent) -> Void) async throws {
        var request = request
        // The server writes a keepalive every 2 seconds, so silence this long is a dead connection.
        request.timeoutInterval = 20
        let bytes: URLSession.AsyncBytes, response: URLResponse
        do {
            (bytes, response) = try await Self.session.bytes(for: request)
        } catch {
            throw Self.unreachable(error, server)
        }
        do {
            guard Self.status(response) == 200 else {
                var body = Data()
                for try await byte in bytes { body.append(byte) }
                throw refusal(Self.status(response), body)
            }
            var parser = SSEParser()
            for try await byte in bytes {
                guard let (name, data) = parser.feed(byte), let event = TurnEvent(name: name, data: data) else { continue }
                await onEvent(event)
            }
        } catch let error as APIError {
            throw error
        } catch {}
    }

    // MARK: requests

    private func makeRequest(_ path: String, body: [String: Any]?) throws -> URLRequest {
        guard let url = URL(string: path, relativeTo: server) else {
            throw APIError(status: 0, code: "address", message: "The server address is not usable.", neverSent: true)
        }
        var request = URLRequest(url: url)
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        return request
    }

    func call<T: Decodable>(_ path: String, body: [String: Any]? = nil, timeout: TimeInterval = 60,
                            as type: T.Type) async throws -> T {
        let data = try await answer(path, body: body, timeout: timeout)
        do {
            return try Self.decoder.decode(type, from: data)
        } catch {
            throw APIError(status: 0, code: "not_diet_tracker",
                           message: "Something answered at this address, but not a Diet Tracker server.")
        }
    }

    private func answer(_ path: String, body: [String: Any]?, timeout: TimeInterval) async throws -> Data {
        var request = try makeRequest(path, body: body)
        request.timeoutInterval = timeout
        let data: Data, response: URLResponse
        do {
            (data, response) = try await Self.session.data(for: request)
        } catch {
            throw Self.unreachable(error, server)
        }
        guard (200..<300).contains(Self.status(response)) else { throw refusal(Self.status(response), data) }
        return data
    }

    private static func status(_ response: URLResponse) -> Int { (response as? HTTPURLResponse)?.statusCode ?? 0 }

    /// The server's own refusal, or what an answer that did not come from it probably means.
    func refusal(_ status: Int, _ body: Data) -> APIError {
        struct Body: Decodable { struct Detail: Decodable { let code: String; let message: String }; let error: Detail }
        if let error = try? Self.decoder.decode(Body.self, from: body).error {
            let host = server.host() ?? "this name"
            return APIError(status: status, code: error.code, message: error.code == "host_not_allowed"
                ? "The Diet Tracker server answered, but it does not accept the name \(host). Restart it with --allow-host \(host)."
                : error.message)
        }
        if (502...504).contains(status) {
            return APIError(status: status, code: "gateway",
                            message: "The computer answered, but the Diet Tracker server behind it did not (\(status)). Start it with bin/diet serve.")
        }
        return APIError(status: status, code: "http_\(status)",
                        message: "Something answered at this address, but not as the Diet Tracker server (\(status)). Check the port.")
    }

    static func unreachable(_ error: Error, _ server: URL) -> APIError {
        let host = server.host() ?? "the server"
        let code = (error as? URLError)?.code
        let message: String, neverSent: Bool
        switch code {
        case .cannotFindHost?, .dnsLookupFailed?:
            (message, neverSent) = ("\(host) was not found. Check the spelling, and that Tailscale is connected on this device.", true)
        case .cannotConnectToHost?:
            (message, neverSent) = ("Nothing accepted the connection at \(host). Check the port, that the computer is awake and that Tailscale Serve is on.", true)
        case .notConnectedToInternet?:
            (message, neverSent) = ("This device is offline.", true)
        case .appTransportSecurityRequiresSecureConnection?:
            (message, neverSent) = ("iOS allows only a secure address here. Use the https:// address from Tailscale Serve.", true)
        case .secureConnectionFailed?, .serverCertificateUntrusted?, .serverCertificateHasBadDate?,
             .serverCertificateNotYetValid?, .serverCertificateHasUnknownRoot?:
            (message, neverSent) = ("A secure connection to \(host) could not be made. Check that the address and port are the ones Tailscale Serve shows.", true)
        case .timedOut?:
            (message, neverSent) = ("\(host) did not answer in time. Check that the computer is awake and Tailscale is connected on both devices.", false)
        default:
            (message, neverSent) = ("The connection to the Diet Tracker server was lost.", false)
        }
        return APIError(status: 0, code: "network", message: message, neverSent: neverSent)
    }
}

extension Date {
    /// A time as the server writes it, with or without fractions of a second.
    init?(server text: String) {
        let style = Date.ISO8601FormatStyle(includingFractionalSeconds: true)
        guard let date = (try? style.parse(text)) ?? (try? Date.ISO8601FormatStyle().parse(text)) else { return nil }
        self = date
    }
}

/// The catalog models matching a typed query, best first: exact, prefix, substring, then the
/// query's characters in order. Equal ranks keep catalog order. Same rule as the web client.
func rankModels(_ models: [CatalogModel], _ query: String) -> [CatalogModel] {
    let needle = query.trimmingCharacters(in: .whitespaces).lowercased()
    guard !needle.isEmpty else { return models }
    let letters = needle.filter { !$0.isWhitespace }
    func rank(_ field: String) -> Int {
        let text = field.lowercased()
        if text == needle { return 0 }
        if text.hasPrefix(needle) { return 1 }
        if text.contains(needle) { return 2 }
        var rest = Substring(text)
        for letter in letters {
            guard let at = rest.firstIndex(of: letter) else { return 4 }
            rest = rest[rest.index(after: at)...]
        }
        return 3
    }
    return models.enumerated()
        .map { (index: $0.offset, model: $0.element,
                rank: [$0.element.title, $0.element.id, $0.element.resolvedId ?? ""].map(rank).min()!) }
        .filter { $0.rank < 4 }
        .sorted { ($0.rank, $0.index) < ($1.rank, $1.index) }
        .map(\.model)
}

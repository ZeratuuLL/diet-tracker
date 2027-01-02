// Checks of the pieces that need no device: event parsing, a live turn, decoding, addresses, model
// ranking, Markdown blocks, a draft, the drawings and the dashboard's answers. Run by test.sh as a plain macOS program.
import CoreGraphics
import Foundation

var failures = 0
func check(_ passed: Bool, _ what: String, line: Int = #line) {
    if !passed { failures += 1; print("FAILED line \(line): \(what)") }
}

func events(_ stream: String) -> [TurnEvent] {
    var parser = SSEParser()
    return Array(stream.utf8).compactMap { parser.feed($0) }.compactMap { TurnEvent(name: $0.name, data: $0.data) }
}

check(events("""
event: turn_started\ndata: {"seq": 1, "turn": 3}\n
: keepalive\n
event: text\ndata: {"turn": 3, "text": "caf\\u00e9 你好: a\\n\\nb"}\n
event: unknown\ndata: {"turn": 3}\n
event: turn_failed\ndata: {"turn": 3, "error_code": "runtime_failed", "reason": "runtime failed"}\n
event: text\ndata: {"text": "cut off
""") == [.started(turn: 3), .text("café 你好: a\n\nb"), .finished],
      "a turn's events, with comments and unknown events skipped and an unfinished event dropped")

let transcript = try AgentAPI.decoder.decode(Transcript.self, from: Data("""
{"id": "x", "runtime": "codex-local", "model": "m", "effort": "high", "created_at": "2026-01-02T03:04:05.123456+00:00",
 "next_actor": "user", "messages": [{"turn": 1, "role": "user", "text": "hi", "status": "failed",
 "error_code": "runtime_not_logged_in", "reason": "login required"}],
 "turns": [{"turn": 1, "model": null, "effort": null, "dismissed": true, "calls": [], "thinking": []}]}
""".utf8))
check(transcript.messages[0].reason == "login required" && transcript.messages[0].errorCode == "runtime_not_logged_in"
      && transcript.turns[0].dismissed, "a failed, dismissed turn")
let named = try AgentAPI.decoder.decode(Transcript.self, from: Data("""
{"model": "opus", "model_name": "Opus 5.6", "effort": "high", "messages": [],
 "turns": [{"turn": 1, "model": "opus", "model_name": "Opus", "effort": "high", "dismissed": false, "calls": [], "thinking": []}]}
""".utf8))
check(named.model == "opus" && named.modelName == "Opus 5.6" && named.turns[0].modelName == "Opus", "model names beside their IDs")
let listed = try AgentAPI.decoder.decode(Conversation.self, from: Data("""
{"id": "x", "runtime": "r", "model": "m", "model_name": "M 1", "effort": "e", "created_at": "2026-01-02T03:04:05.123456+00:00", "preview": "p"}
""".utf8))
check(listed.date.map { Int($0.timeIntervalSince1970) } == 1767323045, "the server's microsecond timestamps")
check(listed.modelName == "M 1", "a listed chat's model name")
let listing = try AgentAPI.decoder.decode(ConversationList.self, from: Data("""
{"follow": true, "conversations": [{"id": "x", "runtime": "r", "model": "m", "effort": "e", "created_at": "2026-01-02T03:04:05+00:00", "preview": null, "running": true}]}
""".utf8))
check(listing.conversations[0].running == true && listing.conversations[0].title == "No messages yet" && listing.conversations[0].date != nil, "a running chat without a message yet")

// A live turn across its streams.
func apply(_ live: inout LiveTurn, _ stream: UUID, _ events: [TurnEvent]) -> Bool {
    events.map { live.apply($0, from: stream) }.allSatisfy { $0 }
}
var live = LiveTurn(userText: "hi", model: "m", effort: "low")
let first = live.stream
check(apply(&live, first, [.started(turn: 2), .text("one "), .text("two ")]) && live.turn == 2 && live.text.isEmpty, "text waits to be shown")
live.show()
_ = live.apply(.text("lost"), from: first)
let second = live.join()
live.show()
live.end(first)
check(live.text == "one two " && !live.ended && !live.started, "a retired stream's late text and end change nothing")
check(apply(&live, second, [.started(turn: 2)]) && live.text == "one two " && live.started, "the text stays until the new stream has some")
check(apply(&live, first, [.text("stale"), .finished]) && !live.finished, "a retired stream's events are ignored")
_ = apply(&live, second, [.text("one two three "), .text("four")])
live.show()
_ = live.apply(.text(" five"), from: second)
live.end(second)
check(live.text == "one two three four five" && live.ended, "a joined stream shows the reply once, then goes on")
let third = live.join()
check(!live.apply(.started(turn: 3), from: third) && live.turn == 2, "a stream of another turn is reported")

// An unanswered message and the saved ones it may be.
let resent = try AgentAPI.decoder.decode(Transcript.self, from: Data("""
{"model": "m", "effort": "e", "turns": [], "messages": [
 {"turn": 1, "role": "user", "text": "hi", "status": "completed", "error_code": null, "reason": null},
 {"turn": 1, "role": "assistant", "text": "hi"},
 {"turn": 2, "role": "user", "text": "two eggs", "status": "running", "error_code": null, "reason": null}]}
""".utf8))
func unanswered(_ text: String, after: Int = 0, turn: Int? = nil) -> LiveTurn { LiveTurn(userText: text, model: nil, effort: nil, after: after, turn: turn) }
check(resent.messages.map(unanswered("hi").mayBe) == [true, false, false], "a saved message with the same text may be it, a reply is not")
check(!unanswered("hi", after: 1).mayBe(resent.messages[0]), "an earlier message is not it")
check(!unanswered("hi", turn: 3).mayBe(resent.messages[0]), "an answered message is known by its number")
check(resent.running?.turn == 2, "the message whose reply is still being written")

var calling = LiveTurn(userText: "hi", model: nil, effort: nil, turn: 1)
let logging = TurnEvent.callStarted(call: "a", tool: "Log food", at: 4)
_ = apply(&calling, calling.stream, [.started(turn: 1), .text("ab🙂"), logging])
check(calling.text == "ab🙂" && calling.calls.map(\.outcome) == [nil], "a call shows after the text that came before it")
let rejoined = calling.join()
_ = apply(&calling, rejoined, [.started(turn: 1), .text("ab🙂cd"), logging, .callEnded(call: "a", outcome: "completed")])
check(replyParts(calling.text, calling.calls) == [.text("ab🙂"), .call(calling.calls[0], count: 1), .text("cd")]
      && calling.calls[0].outcome == "completed", "joining again repeats each call once, in its place")

func catalog(_ extra: String) throws -> Catalog {
    try AgentAPI.decoder.decode(Catalog.self, from: Data(#"{"runtime": "r", "status": "ok", "reason": null, "models": [], "older": [\#(extra)]}"#.utf8))
}
check(try catalog(#"{"id": "old", "label": "Old", "resolved_id": null, "family": null, "efforts": ["low"], "default_effort": null}"#)
    .older.first?.efforts == ["low"], "a model that is no longer offered")

for (typed, expected) in [("my-mac.example.ts.net:8443", "https://my-mac.example.ts.net:8443/"),
                          (" https://my-mac.example.ts.net/#/c/12 ", "https://my-mac.example.ts.net/"),
                          ("", nil), ("ftp://x", nil), ("two words", nil)] {
    check(AgentAPI.address(typed)?.absoluteString == expected, "address \(typed)")
}
let refusing = AgentAPI(server: AgentAPI.address("my-mac.example.ts.net")!)
let refusal = refusing.refusal(403, Data(#"{"error": {"code": "host_not_allowed", "message": "no"}}"#.utf8))
check(refusal.refused && refusal.message.contains("--allow-host my-mac.example.ts.net"), "a refused host name says how to allow it")
let records = ["records_invalid", "records_unconverted", "busy"].map { refusing.refusal(503, Data(#"{"error": {"code": "\#($0)", "message": "why"}}"#.utf8)) }
check(records.map(\.recordsRefused) == [true, true, false] && records.allSatisfy { $0.message == "why" }
      && !refusing.refusal(503, Data()).recordsRefused && !AgentAPI.unreachable(URLError(.timedOut), refusing.server).recordsRefused,
      "refused records, and not a lost connection")

func model(_ id: String, _ label: String) -> CatalogModel {
    CatalogModel(id: id, label: label, resolvedId: nil, efforts: ["low", "high"], defaultEffort: "high")
}
let models = [model("a-opus", "Opus"), model("a-sonnet", "Sonnet"), model("opus", "Old")]
check(rankModels(models, "opus").map(\.id) == ["a-opus", "opus"], "exact matches in catalog order")
check(rankModels(models, "snt").map(\.id) == ["a-sonnet"], "letters in order")
let opus = model("opus", "Opus 5.6")
check(opus.isCurrent("opus", name: "Opus 5.6") && opus.isCurrent("opus", name: "Opus") && !opus.isCurrent("opus", name: "Opus 5.5")
      && !opus.isCurrent("claude-opus-5-6", name: "Opus 5.6"), "a chat on an earlier version of a plain name")
check(plainName("opus") == "Opus" && plainName("gpt-7") == nil, "plain names")
check(models[0].effort(for: "max") == "high" && models[0].effort(for: "low") == "low", "effort fitting")

let blocks = MarkdownBlock.parse("""
# Title
One **bold**
line https://example.com/a?b=1 and `https://code.example`

3. three
   - nested
4. four

> quoted

```swift
let x = 1

let y = 2
```

| A | B |
|---|---|
| 1 |   |
| 3 | [four](javascript:x) |

---
<b>raw</b>
""")
func text(_ block: MarkdownBlock) -> String { String(block.text.characters) }
check(blocks.map(\.id) == Array(blocks.indices), "stable block ids")
check(blocks[0].kind == .heading(1) && text(blocks[0]) == "Title", "heading")
check(text(blocks[1]) == "One bold\nline https://example.com/a?b=1 and https://code.example", "a line break is kept")
check(blocks[1].text.runs.compactMap(\.link).map(\.absoluteString) == ["https://example.com/a?b=1"], "a bare address is tappable, code is not")
check(blocks[2...4].map(\.marker) == ["3.", "•", "4."] && blocks[2...4].map(\.depth) == [1, 2, 1], "nested lists")
check(blocks[5].quoted, "quote")
check(blocks[6].kind == .code && text(blocks[6]) == "let x = 1\n\nlet y = 2", "code block")
if case .table(let rows) = blocks[7].kind {
    check(rows.map { $0.map { String($0.characters) } } == [["A", "B"], ["1", ""], ["3", "four"]], "table with an empty cell")
    check(rows[2][1].runs.allSatisfy { $0.link == nil }, "an unsafe link is not tappable")
} else { check(false, "table") }
check(blocks[8].kind == .rule, "rule")
check(blocks.last.map(text)?.contains("<b>raw</b>") == true, "raw HTML shows as text")

// Tool calls in a reply.
func call(_ tool: String, _ outcome: String?, _ at: Int) -> ToolCall { ToolCall(tool: tool, outcome: outcome, at: at) }
let eggs = call("Log food", "completed", 4)
check(replyParts("ab🙂cd", [eggs]) == [.text("ab🙂"), .call(eggs, count: 1), .text("cd")], "a call at its place, counted in UTF-16")
check(replyParts("ab🙂cd", [eggs, eggs]) == [.text("ab🙂"), .call(eggs, count: 2), .text("cd")], "equal neighbours share a bubble")
check(replyParts("abcdef", [eggs, call("Log food", "failed", 4), call("Log food", "failed", 5)]).count == 6, "another outcome or place is another bubble")
check(replyParts(nil, [call("Get day", nil, 0), call("Get day", nil, 0)]).count == 2, "open calls never share one, and need no text")
check(replyParts("ab", [eggs]) == [.text("ab"), .call(eggs, count: 1)], "a place past the end is the end")
check(replyParts("ab", []) == [.text("ab")] && replyParts("", []).isEmpty, "a reply without calls")
check([nil, "completed", "failed", "cancelled", "uncertain"].map { call("Get day", $0, 0).line() }
      == ["Calling tool Get day…", "Tool Get day succeeded", "Tool Get day failed", "Tool Get day stopped", "Tool Get day interrupted, result unknown"], "every line")
check(eggs.line(count: 3) == "Tool Log food succeeded (3 calls)", "the number of calls")

let called = try AgentAPI.decoder.decode(TurnInfo.self, from: Data("""
{"turn": 1, "model": "m", "effort": "e", "dismissed": false, "thinking": [],
 "calls": [{"tool": "Log food", "outcome": "completed", "at": 4}, {"tool": "Log food", "outcome": null, "at": 9}]}
""".utf8))
check(called.calls == [eggs, call("Log food", nil, 9)], "a turn's saved calls")

let callEvents = events("""
event: call_started\ndata: {"turn": 1, "call_id": "a", "tool": "Log food", "at": 4}\n
event: call_started\ndata: {"turn": 1, "call_id": "b", "tool": "Get day", "at": 6}\n
event: call_ended\ndata: {"turn": 1, "call_id": "a", "outcome": "failed"}\n
event: call_ended\ndata: {"turn": 1, "call_id": "unseen", "outcome": "completed"}\n\n
""")
check(callEvents.count == 4, "both call events")
var bubbles: [ToolCall] = []
for event in callEvents { bubbles.apply(event) }
check(bubbles == [ToolCall(id: "a", tool: "Log food", outcome: "failed", at: 4), ToolCall(id: "b", tool: "Get day", at: 6)],
      "a live call has the server's place and its own outcome, and an unseen one is ignored")
check(replyParts("ab🙂cd", bubbles) == [.text("ab🙂"), .call(bubbles[0], count: 1), .text("cd"), .call(bubbles[1], count: 1)],
      "a live call is placed even when later text came first")

// Thinking: a turn with text, a call, thinking and another call.
let sharedStart = events("""
event: turn_started\ndata: {"seq": 1, "turn": 1}\n
event: text\ndata: {"turn": 1, "text": "🙂"}\n
event: thinking\ndata: {"turn": 1, "index": 0, "at": 2, "after": 1, "text": "AB"}\n\n
""")
let sharedRest = events("""
event: thinking\ndata: {"turn": 1, "index": 0, "at": 2, "after": 1, "text": "D"}\n
event: call_started\ndata: {"turn": 1, "call_id": "a", "tool": "Log food", "at": 2}\n
event: call_ended\ndata: {"turn": 1, "call_id": "a", "outcome": "completed"}\n
event: call_started\ndata: {"turn": 1, "call_id": "b", "tool": "Log food", "at": 2}\n
event: call_ended\ndata: {"turn": 1, "call_id": "b", "outcome": "completed"}\n
event: thinking\ndata: {"turn": 1, "index": 1, "at": 2, "after": 2, "text": "EF"}\n
event: text\ndata: {"turn": 1, "text": "Done."}\n\n
""")
func block(_ index: Int?, _ text: String, _ at: Int, _ after: Int) -> Thinking { Thinking(index: index, text: text, at: at, after: after) }
check(sharedStart.last == .thinking(block(0, "AB", 2, 1)) && sharedRest.count == 7, "thinking events")
/// The parts with each call as its tool and number.
func outline(_ parts: [ReplyPart]) -> [String] {
    parts.map { part in
        switch part {
        case .text(let text): "text \(text)"
        case .call(let call, let count): "\(call.tool) \(count)"
        case .thinking(let text): "thinking \(text)"
        }
    }
}
let sharedParts = ["text 🙂", "Log food 1", "thinking ABCD", "Log food 1", "thinking EF", "text Done."]

var thinker = LiveTurn(userText: "hi", model: nil, effort: nil, turn: 1)
func thinkerParts() -> [String] { outline(replyParts(thinker.text, thinker.calls, thinker.thinking)) }
_ = apply(&thinker, thinker.stream, sharedStart)
check(thinker.thinking.isEmpty, "thinking waits to be shown, as text does")
thinker.show()
check(thinkerParts() == ["text 🙂", "thinking AB"], "live thinking whose call is not known yet follows the text")
let summary: [TurnEvent] = [.started(turn: 1), .text("🙂"), .thinking(block(0, "ABC", 2, 1))]
_ = apply(&thinker, thinker.join(), summary)  // lost at once
let rejoining = thinker.join()
_ = apply(&thinker, rejoining, [summary[0], summary[1]])
thinker.show()
check(thinkerParts() == ["text 🙂", "thinking AB"], "a card stays until the joined stream repeats it")
_ = apply(&thinker, rejoining, [summary[2]] + sharedRest)
thinker.show()
check(thinkerParts() == sharedParts, "after two joins each piece is there once, in its place")
// Joined again after all of it was shown: at every step of the repetition, and when it breaks off there,
// the parts are the ones already shown.
let repeated: [TurnEvent] = [.started(turn: 1), .text("🙂Done."), .thinking(block(0, "ABCD", 2, 1))] + sharedRest[1...4] + [.thinking(block(1, "EF", 2, 2))]
for count in 1...repeated.count {
    var broken = thinker
    let stream = broken.join()
    for event in repeated.prefix(count) {
        _ = broken.apply(event, from: stream)
        broken.show()
        check(outline(replyParts(broken.text, broken.calls, broken.thinking)) == sharedParts, "the parts stay as they are while they are repeated (\(count))")
    }
    broken.end(stream)
    check(outline(replyParts(broken.text, broken.calls, broken.thinking)) == sharedParts, "and when that breaks off after event \(count)")
    let next = broken.join()
    _ = apply(&broken, next, repeated + [.text(" Bye."), .finished])
    broken.end(next)
    check(outline(replyParts(broken.text, broken.calls, broken.thinking)) == sharedParts.dropLast() + ["text Done. Bye."], "the next stream goes on")
}

var silent = LiveTurn(userText: "hi", model: nil, effort: nil, turn: 1)
_ = apply(&silent, silent.stream, [.started(turn: 1), .thinking(block(0, "A", 0, 0))])
silent.show()
check(silent.thinking.map(\.text) == ["A"] && silent.text.isEmpty, "a stream with only thinking shows it")
_ = apply(&silent, silent.join(), [.started(turn: 1), .thinking(block(0, "AB", 0, 0)), .thinking(block(0, "C", 0, 0))])
silent.show()
check(silent.thinking.map(\.text) == ["ABC"], "and again after joining")

let thoughtful = try AgentAPI.decoder.decode(TurnInfo.self, from: Data("""
{"turn": 1, "model": "m", "effort": "e", "dismissed": false,
 "calls": [{"tool": "Log food", "outcome": "completed", "at": 2}, {"tool": "Log food", "outcome": "completed", "at": 2}],
 "thinking": [{"text": "ABCD", "at": 2, "after": 1}, {"text": "EF", "at": 2, "after": 2}]}
""".utf8))
check(thoughtful.thinking == [block(nil, "ABCD", 2, 1), block(nil, "EF", 2, 2)], "a turn's saved thinking")
check(outline(replyParts("🙂Done.", thoughtful.calls, thoughtful.thinking)) == sharedParts, "saved thinking is in the same places")
check(outline(replyParts("🙂Done.", thoughtful.calls)) == ["text 🙂", "Log food 2", "text Done."], "hidden thinking leaves the calls grouped as before")
let oneCall = [call("Log food", "completed", 2)]
check(outline(replyParts("🙂Done.", oneCall, [block(nil, "ABCD", 2, 0), block(nil, "EF", 2, 1)]))
      == ["text 🙂", "thinking ABCD", "Log food 1", "thinking EF", "text Done."], "thinking on both sides of one call")
check(outline(replyParts("ab", [], [block(nil, " A\n", 0, 0), block(nil, "\n\n", 1, 0), block(nil, "B", 0, 0)])) == ["thinking A\n\nB", "text ab"], "neighbours share a card, and a blank one is skipped")
check(outline(replyParts(nil, oneCall, [block(nil, "A", 9, 1)])) == ["Log food 1", "thinking A"], "a turn without a reply keeps its thinking")

let quiet = inlineMarkdown("**Plan**\n  - see [this](https://example.com) and `x`\n```\na\nb\n```")
check(String(quiet.characters) == "Plan\n  - see this and x\n```\na\nb\n```", "thinking keeps its lines: \(String(quiet.characters).debugDescription)")
check(quiet.runs.allSatisfy { $0.link == nil } && quiet.runs.first?.inlinePresentationIntent == .stronglyEmphasized, "with emphasis, and nothing tappable")

let draft = Draft()
draft.text = "first"
check(!draft.isBlank && draft.take() == "first" && draft.isBlank, "sending takes the text and empties the box")
draft.text = "typed since"
draft.giveBack("first")
check(draft.text == "first\n\ntyped since", "an unsent message comes back in front of what was typed since")

// The dashboard: the server's answers and how their figures are written.
check([84, 82.4, -0.5, 0].map { figure($0) } == ["84", "82.4", "-0.5", "0"], "figures as the server gave them")
check(figure(33.9, "g") == "33.9 g" && figure(27, "%") == "27%" && figure(1120, "kcal") == "1120 kcal", "with their units")

let lateEvening = Date(server: "2026-12-31T23:30:00-08:00")!
check(Day.today(lateEvening, in: TimeZone(identifier: "America/Los_Angeles")!).iso == "2026-12-31"
      && Day.today(lateEvening, in: .gmt).iso == "2027-01-01", "today is the day on the device")
check(Day("2027-01-01")?.adding(-1).iso == "2026-12-31" && Day("2026-03-07")?.adding(3).iso == "2026-03-10", "days over a year's end and a clock change")
check(Day("soon") == nil && Day("2026-03") == nil, "not a day")

let dayBody = """
{"weight_unit": "kg", "date": "2026-03-10", "weekday": "Tuesday", "has_records": true, "nothing_eaten": false, "eaten_known": true,
 "totals": {"kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60, "protein_g": 33.9, "fat_g": 18, "carbs_g": 50.1, "fiber_g": 8.1,
            "estimated": {"eaten": true, "burned": false, "net": true}},
 "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40, "protein_kcal": 128, "fat_kcal": 153, "carbs_kcal": 189},
 "calories": {"whole": "budget", "total": 2199, "slices": [
   {"name": "protein", "kcal": 128, "pct": 6}, {"name": "fat", "kcal": 150, "pct": 7}, {"name": "carbs", "kcal": 189, "pct": 9},
   {"name": "other", "kcal": 3, "pct": 0}, {"name": "left", "kcal": 1729, "pct": 79}]},
 "energy": {"resting": 1733, "resting_since": "2026-03-07", "exercise": 410, "burned": 2143, "net": -1673},
 "targets": [], "food": [{"id": "f1", "kind": "food", "date": "2026-03-10", "time": null, "name": "two boiled eggs", "type": "breakfast",
           "title": "Breakfast", "icon": "breakfast", "detail": "two boiled eggs", "kcal": 155, "protein_g": 12.6, "fat_g": 10.6,
           "carbs_g": 1.1, "fiber_g": 0, "estimated": true, "created_at": "2026-03-10T16:10:00Z", "updated_at": "2026-03-10T16:10:00Z"}],
 "exercise": [{"id": "e1", "kind": "exercise", "date": "2026-03-10", "time": "07:00", "type": "running", "minutes": 28, "distance_km": 5,
               "title": "Running", "icon": "running", "detail": "5 km · 28 min · 160 bpm", "kcal": 410, "estimated": false,
               "created_at": "2026-03-10T16:10:00Z", "updated_at": "2026-03-10T16:10:00Z"}],
 "weight": {"value": 82.4, "unit": "kg"}, "weights": [],
 "summary": {"text": "A good day.", "totals": {"kcal_eaten": 470}, "confirmed_at": "2026-03-10T21:04:11Z"}}
"""
let eaten = try AgentAPI.decoder.decode(DayRecords.self, from: Data(dayBody.utf8))
check(eaten.totals.kcalEaten == 470 && eaten.totals.proteinG == 33.9, "a day's totals")
let parts = eaten.calories
check(parts.slices.map(parts.spoken) == ["Protein, 128 kcal, 6% of budget", "Fat, 150 kcal, 7% of budget", "Carbs, 189 kcal, 9% of budget",
                                         "Other, 3 kcal, 0% of budget", "Left, 1729 kcal, 79% of budget"], "what its calories are made of")
check([0, 0.05, 0.2, 0.217, 0.5, 0.999].map { parts.slice(at: $0)?.name } == ["protein", "protein", "carbs", "other", "left", "left"]
      && parts.ends.last == 1, "the slices around the ring, a tiny one among them")
let ate = try AgentAPI.decoder.decode(CalorieParts.self, from: Data(#"{"whole": "eaten", "total": 200, "slices": [{"name": "fat", "kcal": 200, "pct": 100}]}"#.utf8))
check(ate.spoken(ate.slices[0]) == "Fat, 200 kcal, 100% of calories eaten", "without a budget, or past it")
check(eaten.food[0].nutrients.map(\.grams) == [12.6, 10.6, 1.1, 0]
      && eaten.food[0].spoken == "Breakfast, two boiled eggs, 155 kcal, Protein 12.6 g, Fat 10.6 g, Carbs 1.1 g, Fiber 0 g", "a food in the list")
check(eaten.exercise[0].icon == "running" && eaten.exercise[0].nutrients.isEmpty && eaten.energy.exercise == 410
      && eaten.exercise[0].spoken == "Running, 5 km · 28 min · 160 bpm, 410 kcal", "an exercise in the list")
check(eaten.weight == .init(value: 82.4, unit: "kg") && eaten.summary?.text == "A good day.", "its weight and summary")

/// The ends of each piece of a shape, in tenths, with the controls of its curves before them.
func pieces(_ d: String) -> [[Int]]? {
    guard let shape = Drawing.shape(d) else { return nil }
    var pieces: [[Int]] = []
    shape.applyWithBlock { element in
        let count = [CGPathElementType.addQuadCurveToPoint: 2, .addCurveToPoint: 3, .closeSubpath: 0][element.pointee.type] ?? 1
        pieces.append((0..<count).flatMap { [element.pointee.points[$0].x, element.pointee.points[$0].y].map { Int(($0 * 10).rounded()) } })
    }
    return pieces
}
check(pieces("M1 2 3,4H5V-6L7 8Z") == [[10, 20], [30, 40], [50, 40], [50, -60], [70, 80], []], "points and lines")
check(pieces("m10-.5.5.5h1v-2l1 1zl1 0m1 1") == [[100, -5], [105, 0], [115, 0], [115, -20], [125, -10], [], [110, -5], [120, 5]],
      "from the point before, and after Z from where the shape began")
check(pieces("M0 0C1 1 2 2 3 0S5 1 6 0") == [[0, 0], [10, 10, 20, 20, 30, 0], [40, -20, 50, 10, 60, 0]]
      && pieces("m1 1c1 1 2 2 3 0s2 1 3 0") == [[10, 10], [20, 20, 30, 30, 40, 10], [50, -10, 60, 20, 70, 10]], "S goes on from C")
check(pieces("M0 0Q1 1 2 0T4 0 6 0") == [[0, 0], [10, 10, 20, 0], [30, -10, 40, 0], [50, 10, 60, 0]]
      && pieces("m1 1q1 1 2 0t2 0h1t2 0") == [[10, 10], [20, 20, 30, 10], [40, 0, 50, 10], [60, 10], [60, 10, 80, 10]], "T goes on from Q only")
check(["", "L1 1", "M1", "M1 1A1 1 0 0 0 2 2", "M1 1C1 1 2 2", "M1 x", "M0 0Z1"].allSatisfy { Drawing.shape($0) == nil }, "no shape from anything else")
check(Drawing.read(Data(#"<svg><symbol id="a" viewBox="0 -9 9 9"><path d="M0 0h1"/></symbol><symbol id="b" viewBox="0 0 9 9"><path d="M0 0a1"/></symbol></svg>"#.utf8))
      .map { [$0.key: $0.value.box] } == [["a": CGRect(x: 0, y: -9, width: 9, height: 9)]], "what cannot be read is left out")

// The files of the web page and the server, from this checkout.
let icons = try Data(contentsOf: URL(fileURLWithPath: "../app/web/icons.svg")), drawings = Drawing.read(icons)
check(!drawings.isEmpty && drawings.count == String(decoding: icons, as: UTF8.self).components(separatedBy: "<symbol ").count - 1, "every drawing is read")
check(drawings.values.allSatisfy { $0.box.contains($0.path.boundingBoxOfPath) && $0.path.boundingBoxOfPath.height > $0.box.height / 2 }, "each fills its box and stays in it")
let types = try JSONDecoder().decode([String: [[String: String?]]].self, from: Data(contentsOf: URL(fileURLWithPath: "../diet/types.json")))
let iconNames = types.values.joined().compactMap { $0["icon"] ?? nil }
check(!iconNames.isEmpty && iconNames.allSatisfy { drawings[$0] != nil }, "every type has its drawing")

let noEnergy = #""energy": {"resting": null, "resting_since": null, "exercise": 0, "burned": null, "net": null}"#
let nothing = #""kcal_eaten": 0, "kcal_burned": 0, "kcal_net": 0, "protein_g": 0, "fat_g": 0, "carbs_g": 0, "fiber_g": 0, "estimated": {"eaten": false, "burned": false, "net": false}"#
func quietDay(_ weight: String, change: String = "null") throws -> DayRecords {
    try AgentAPI.decoder.decode(DayRecords.self, from: Data(#"{"weight_unit": "kg", "date": "2026-03-10", "has_records": false, "nothing_eaten": false, "eaten_known": false, "totals": {\#(nothing)}, "split": null, "calories": {"whole": "eaten", "total": 0, "slices": []}, \#(noEnergy), "targets": [], "food": [], "exercise": [], "weight": \#(weight), "weight_change": \#(change), "summary": null}"#.utf8))
}
check(try quietDay("null").isEmpty && !quietDay(#"{"value": 82.4, "unit": "kg"}"#).isEmpty, "a day with only a weight is not empty")
func weighed(_ value: String, _ since: String) throws -> DayRecords {
    try quietDay(#"{"value": 82.4, "unit": "kg"}"#, change: #"{"value": \#(value), "since": "\#(since)"}"#)
}
func on(_ date: String, year: Bool = false) -> String { Day(date)!.text(year: year, weekday: false) }
check(try weighed("-0.5", "2026-03-09").weightSpoken == "Weight, 82.4 kg, down 0.5 kg since \(on("2026-03-09"))"
      && weighed("0.4", "2026-02-27").weightSpoken == "Weight, 82.4 kg, up 0.4 kg since \(on("2026-02-27"))"
      && weighed("0", "2026-03-09").weightSpoken == "Weight, 82.4 kg, no change since \(on("2026-03-09"))", "a weight change in words")
check([-0.5, 0.4, 0].map { Way($0).symbol } == ["arrow.down.right", "arrow.up.right", "arrow.right"], "one arrow for a change, up, down or level")
check(try weighed("-0.5", "2026-03-09").weightChangeWords == "down 0.5 kg since \(on("2026-03-09"))" && quietDay("null").weightChangeWords == nil, "what a tap on it says")
check(Day("2026-12-30")!.full == "Wed, Dec 30, 2026", "a date in full")
check(try weighed("1", "2025-12-30").weightSince == "since \(on("2025-12-30"))"
      && weighed("1", "2025-03-10").weightSince == "since \(on("2025-03-10", year: true))", "with a year only from a year back")
check(eaten.weightChange == nil && eaten.weightSpoken == "Weight, 82.4 kg", "no change without an earlier weigh-in")
check(try quietDay("null").weightSpoken == "Weight, no weigh-in", "no weigh-in")

func against(_ rows: String) throws -> DayRecords {
    try AgentAPI.decoder.decode(DayRecords.self, from: Data(dayBody.replacingOccurrences(of: "\"targets\": [", with: "\"targets\": [\(rows)").utf8))
}
let measured = try against("""
  {"name": "kcal", "unit": "kcal", "rule": "le", "level": 0.9, "target": 1800, "extra": 399, "budget": 2199, "eaten": 1306, "pct": 59, "left": 893, "over": 0, "estimated": true},
  {"name": "protein_g", "unit": "g", "rule": "ge", "level": 0.5, "target": 120, "extra": 0, "budget": 120, "eaten": 60, "pct": 50, "left": 60, "over": 0, "estimated": true},
  {"name": "fat_g", "unit": "g", "rule": "le", "level": null, "target": 60, "extra": 0, "budget": 60, "eaten": 63.9, "pct": 107, "left": 0, "over": 3.9, "estimated": true}
""")
check(measured.budget?.spoken == "Calorie budget: 1306 kcal eaten, 59% of 2199 kcal, 893 kcal left, 1800 plus 399 from exercise"
      && measured.budget?.sum == "1800 + 399 exercise" && measured.nutrientTargets.allSatisfy { $0.sum == nil }
      && measured.nutrientTargets.map(\.spoken) == ["Protein: 60 g eaten, 50% of 120 g, 60 g left", "Fat: 63.9 g eaten, 107% of 60 g, 3.9 g over"]
      && measured.nutrientTargets[0].spokenShare == "Protein, 50% of 120 g, 60 g left", "a day against its budget and targets")
check(measured.nutrientTargets.map(\.fraction) == [0.5, 1], "a bar is never more than full")
check(measured.targets.map(\.level) == [0.9, 0.5, nil], "how good each is, for its color")
check(measured.otherNutrients == ["Carbs 50.1 g", "Fiber 8.1 g"], "what has a target is not listed again")
check(eaten.targets.isEmpty && eaten.budget == nil && eaten.otherNutrients == ["Protein 33.9 g", "Fat 18 g", "Carbs 50.1 g", "Fiber 8.1 g"], "a day without targets")

check([-826, 120, 0].map { signed($0, "kcal") } == ["\u{2212}826 kcal", "+120 kcal", "0 kcal"] && signed(-826) == "\u{2212}826", "the sign of a step")

let usual = """
{"low": -1730, "high": 0, "steps": [{"kind": "base", "id": null, "title": "Base burn", "icon": "base", "detail": "1730 a day since Mar 7", "name": null, "type": null, "kcal": -1730, "from": 0, "to": -1730},
 {"kind": "food", "id": "f1", "title": "Breakfast", "icon": "breakfast", "detail": "two boiled eggs", "name": "two boiled eggs", "type": null, "kcal": 1306, "from": -1730, "to": -424},
 {"kind": "exercise", "id": "e1", "title": "Running", "icon": "running", "detail": "5 km", "name": "treadmill", "type": "running", "kcal": -399, "from": -424, "to": -823},
 {"kind": "net", "id": null, "title": "Net", "icon": null, "detail": "", "name": null, "type": null, "figure": "823 kcal deficit", "kcal": -823, "from": 0, "to": -823}]}
"""
let stepped = try AgentAPI.decoder.decode(DayRecords.self, from: Data(dayBody.replacingOccurrences(of: "\"targets\": [", with: "\"flow\": \(usual), \"targets\": [").utf8))
let steps = stepped.flow!.steps
check(eaten.flow == nil && stepped.flow?.net?.kcal == -823 && stepped.flow?.columns.count == 3, "a day step by step, or none from a server that does not send it")
check(steps.map(\.icon) == ["base", "breakfast", "running", nil], "the icons of its columns")
check(steps.map(\.spoken) == ["Base burn, 1730 a day since Mar 7, \u{2212}1730 kcal", "Breakfast, two boiled eggs, +1306 kcal", "Running, 5 km, \u{2212}399 kcal", "Net, 823 kcal deficit"],
      "and what is read of each")
check(tied("5.2 km · 9.1 kg pack · hard") == "5.2\u{A0}km\u{A0}· 9.1\u{A0}kg pack\u{A0}· hard", "no line begins with a dot or a unit")
func ends(_ layout: FlowLayout, _ step: Flow.Step) -> [Double] { [layout.ends(step).top, layout.ends(step).bottom].map { $0.rounded() } }
func step(_ kcal: Double) -> Flow.Step {
    .init(kind: "exercise", title: "Other", icon: "other", detail: "garden work", kcal: kcal, from: 0, to: kcal)
}
check(Flow(low: 0, high: 249, steps: [step(249)]).net == nil, "no net")

// What the server answers for a day that the person marked, and for the same one before.
let fastTargets = """
  {"name": "kcal", "unit": "kcal", "rule": "le", "target": 1340, "extra": 0, "budget": 1340, "eaten": 0, "pct": 0, "left": 1340, "over": 0, "level": 1},
  {"name": "protein_g", "unit": "g", "rule": "ge", "target": 130, "extra": 0, "budget": 130, "eaten": 0, "pct": 0, "left": 130, "over": 0, "level": 0}
"""
func fast(_ marked: Bool, targets: String = fastTargets) throws -> DayRecords {
    let steps = marked ? """
      {"kind": "base", "title": "Base burn", "icon": "base", "detail": "1740 a day since Nov 30", "kcal": -1740, "from": 0, "to": -1740},
      {"kind": "nothing", "title": "Nothing eaten", "icon": null, "detail": "", "kcal": 0, "from": -1740, "to": -1740},
      {"kind": "net", "title": "Net", "icon": null, "detail": "", "figure": "1740 kcal deficit", "kcal": -1740, "from": 0, "to": -1740}
    """ : ""
    return try AgentAPI.decoder.decode(DayRecords.self, from: Data("""
      {"weight_unit": "kg", "profile_name": null, "date": "2026-12-11", "has_records": \(marked), "nothing_eaten": \(marked), "eaten_known": \(marked),
       "totals": {\(nothing)}, "split": null, "energy": {"exercise": 0, "net": \(marked ? "-1740" : "null")},
       "calories": {"whole": "budget", "total": 1340, "slices": [{"name": "left", "kcal": 1340, "pct": 100}]}, "targets": [\(targets)],
       "flow": {"low": \(marked ? -1740 : 0), "high": 0, "steps": [\(steps)]}, "food": [], "exercise": [], "weight": null, "weight_change": null, "summary": null}
    """.utf8))
}
let marked = try fast(true), unknown = try fast(false), lastDay = Day("2026-12-31")!
check(!marked.isEmpty && marked.counts.isEmpty && marked.caloriesSpoken == "Calorie budget: 0 kcal eaten, 0% of 1340 kcal, 1340 kcal left", "a day on which nothing was eaten")
check(unknown.isEmpty && unknown.caloriesSpoken == "Calorie budget of 1340 kcal, no food record"
      && unknown.nutrientTargets[0].spokenUnknown == "Protein of 130 g, no food record", "its 0 is not read where nothing is known")
check(try fast(true, targets: "").caloriesSpoken == "Calories eaten, 0 kcal" && fast(false, targets: "").caloriesSpoken == "Calories eaten, no food record", "also without a budget")
check([marked, unknown].allSatisfy { $0.takesMark(today: lastDay) && $0.takesMark(today: $0.date) } && !unknown.takesMark(today: Day("2026-12-10")!)
      && !eaten.takesMark(today: lastDay), "it can be said of a day without food up to today")
let fasted = FlowLayout(marked.flow!, width: 340)
check(marked.flow!.columns.map(\.spoken) == ["Base burn, 1740 a day since Nov 30, \u{2212}1740 kcal", "Nothing eaten, 0 kcal"]
      && marked.flow!.columns.map { ends(fasted, $0) } == [[18, 114], [113, 115]] && marked.flow?.net?.spoken == "Net, 1740 kcal deficit", "its steps, with a thin mark for nothing")

/// The steps of a day with this many columns, all the same, and a net or none.
func day(_ count: Int, net: Double? = nil) -> Flow {
    Flow(low: min(net ?? 0, 0), high: 1, steps: Array(repeating: step(1), count: count)
         + (net.map { [.init(kind: "net", title: "Net", icon: nil, detail: "", kcal: $0, from: 0, to: $0)] } ?? []))
}
/// Share, bar and plot, whether it scrolls, and the left edge of the first column, the mark's, and the right one of all.
func laid(_ width: Double, _ flow: Flow, scale: Double = 1) -> [Double] {
    let layout = FlowLayout(flow, width: width, word: flow.net == nil ? 0 : 21, scale: scale)
    return [layout.share, layout.bar, layout.plot, layout.scrolls ? 1 : 0, layout.column(0), layout.markStart, layout.end].map { $0.rounded() }
}
check([3, 5, 6].map { laid(340, day($0)) } == [[113, 70, 96, 0, 0, 340, 340], [68, 42, 96, 0, 0, 340, 340], [76, 47, 96, 1, 0, 453, 453]], "the columns of a usual card")
check([2, 4, 5].map { laid(340, day($0, net: 1)) } == [[130, 72, 96, 0, 4, 289, 336], [70, 43, 96, 0, 0, 293, 340], [76, 47, 96, 1, 0, 392, 439]], "and with a net after them")
check([2, 8].map { laid(780, day($0, net: 1)) } == [[130, 72, 120, 0, 220, 505, 560], [89, 55, 120, 0, 0, 725, 780]], "of a wide one")
check([laid(340, day(8), scale: 2), laid(340, day(2), scale: 2.5), laid(340, day(6), scale: 4.5)].map { Array($0.prefix(5)) }
      == [[136, 72, 96, 1, 0], [160, 72, 96, 0, 10], [288, 72, 96, 1, 0]], "larger columns for larger text")

// Six columns of 76 on 340: 453 in all, so 113 to scroll.
let six = FlowLayout(day(6), width: 340)
func cut(_ scrolled: Double) -> [FlowLayout.Side?] { (0..<6).map { six.cut($0, in: 340, scrolled: scrolled) } }
check(cut(0) == [nil, nil, nil, nil, .after, .after] && cut(113.3) == [.before, .before, nil, nil, nil, nil] && cut(50) == [.before, .before, nil, nil, .after, .after],
      "the columns to bring into view")
check((0..<3).allSatisfy { FlowLayout(day(3), width: 340).cut($0, in: 340, scrolled: 0) == nil }, "none where all fit")

let placed = FlowLayout(stepped.flow!, width: 340)
check(stepped.flow!.columns.map { ends(placed, $0) } == [[18, 114], [42, 114], [42, 64]], "each bar from where the one before it ended")
check(placed.foot(steps[0]) == 13 && placed.foot(steps[2]).rounded() == 37, "a value above its bar, also when that runs down")
let small = FlowLayout(Flow(low: -1000, high: 1000, steps: []), width: 340)
check(ends(small, step(1)) == [64, 66] && ends(small, step(-1)) == [66, 68] && ends(small, step(0)) == [65, 67] && small.foot(step(0)) == 60, "a small bar, and the mark of none")
check(FlowLayout(Flow(low: 0, high: 0, steps: [step(0)]), width: 340).y(0) == 66, "nothing but zero")
check([-500, -30, 0, 30, 500].map { small.word($0).rounded() } == [90, 76, 56, 56, 42], "the word beside the mark, off the zero line")

check(try stepped.counts == "1 food · 1 exercise" && quietDay("null").otherNutrients.isEmpty, "the records in the fold's row")

// Compared with the browser's color-mix in OKLCH, which the web page uses.
func colors(_ levels: [Double], dark: Bool = false) -> [Int] { levels.map { Tone.level($0, dark: dark).hex } }
check(colors([0, 1.0 / 3, 2.0 / 3, 1]) == [0xDC4A41, 0xEE8130, 0xE3B01C, 0x2FA866] && colors([-1, 2]) == colors([0, 1]), "from red to green, cut at both ends")
check(colors([0.625 / 3, 4.0 / 9, 13.0 / 18]) == [0xE96D33, 0xED901E, 0xCBB117], "evenly mixed between")
check(colors([0, 0.625 / 3, 8.0 / 9, 1], dark: true) == [0xE85F55, 0xEF7C47, 0x82BC59, 0x3CB878], "with its own tones in dark")

// The made-up week of Dec 21 to 27, 2026, as the server answers it, and the same with some of it replaced.
let calendarWeek = try Data(contentsOf: URL(fileURLWithPath: "Tests/week.json"))
func weekRecords(_ changes: [String: Any] = [:]) throws -> WeekRecords {
    let json = try JSONSerialization.jsonObject(with: calendarWeek) as! [String: Any]
    return try AgentAPI.decoder.decode(WeekRecords.self, from: JSONSerialization.data(withJSONObject: json.merging(changes) { $1 }))
}
let lastWeek = try weekRecords(), lastNet = lastWeek.calories!.net, lastChart = lastNet.chart!
check(lastWeek.title == "Last week" && lastWeek.start.iso == "2026-12-21" && lastWeek.profileName == "Test user" && !lastWeek.empty
      && lastWeek.days.map(\.state) == ["counted", "empty"] + Array(repeating: "counted", count: 5), "a week and the states of its days")
let current = try weekRecords(["next": NSNull()])
check(lastWeek.beside(-1)?.iso == "2026-12-20" && lastWeek.beside(1)?.iso == "2026-12-28" && current.beside(2) == nil, "the ranges beside it")
check(lastWeek.netSpoken == "Net calories, 1283 kcal deficit, 6 of 7 days"
      && lastWeek.weightSpoken == "Weight, from 82.8 to 82.1 kg, down 0.7 kg, Dec 20 to Dec 27", "what it came to")
func weightWords(_ weight: [String: Any?]) throws -> String { try weekRecords(["weight": weight]).weightSpoken }
let to: [String: Any] = ["value": 82.1, "date": "2026-12-27"]
check(try weightWords(["unit": "kg", "from": nil, "to": to, "change": nil, "way": nil, "detail": "Dec 27, first weigh-in"]) == "Weight, 82.1 kg, Dec 27, first weigh-in"
      && weightWords(["unit": "kg", "from": to, "to": to, "change": 0, "way": "level", "detail": "Dec 20 to Dec 27"]) == "Weight, from 82.1 to 82.1 kg, no change, Dec 20 to Dec 27"
      && weightWords(["unit": nil, "from": nil, "to": nil, "change": nil, "way": nil, "detail": nil]) == "Weight, no weigh-in", "a weight that stayed, a first one and none")
check(lastWeek.weightLine?.points.map { $0?.value } == [nil, nil, 82.4, 82.4, 81.9, 81.6, 82.1]
      && lastWeek.weightLine?.ticks.map(\.label) == ["81.5", "82.0", "82.5"], "its weigh-ins by day")

// From −700 at the top, as the goal is negative, to +200 at the bottom.
check(lastNet.headline?.note == "2 of 6 days met" && lastNet.notice == nil && lastChart.days.map(\.value) == [-157, nil, 179, -20, -665, -461, -159]
      && lastChart.days.map(\.level) == [0.3925, nil, 0, 0.05, 1, 1, 0.3975] && lastChart.ticks.map(\.goal) == [nil, true]
      && lastChart.days.map { $0.figure.map(number) } == ["157", nil, "179", "20", "665", "461", "159"] && lastChart.sides == .init(up: nil, down: "surplus")
      && lastChart.days[4].detail == "665 kcal deficit · goal 400 deficit" && lastChart.days[1].detail == "no record", "each day's net against its goal")
check([-700, 200, -250, -5000, 5610].map(lastChart.place) == [0, 1, 0.5, 0, 1], "the sign of the goal is up, and what is beyond the drawing ends at its edge")
func chart(_ up: String, _ low: Double, _ high: Double, _ ticks: String = "", sides: String = #""up": null, "down": null"#) throws -> WeekRecords.Calories.Net.Chart {
    try AgentAPI.decoder.decode(WeekRecords.Calories.Net.self, from: Data(#"{"up": "\#(up)", "low": \#(low), "high": \#(high), "ticks": [\#(ticks)], "sides": {\#(sides)}, "headline": null, "notice": null, "days": []}"#.utf8)).chart!
}
check(try [-700, 300, 50].map(chart("positive", -700, 300).place) == [1, 0, 0.25], "without a negative goal more is up")
// What stands beside the scale, from top to bottom: each word with its middle, in a drawing 150 high. The zero line is there too.
func beside(_ chart: WeekRecords.Calories.Net.Chart) -> [String] {
    let word = 13.0, marks = chart.marks(height: 150, word: word) + chart.sideMarks(word: word)
    return marks.flatMap { mark in
        mark.words.enumerated().map { ($1, chart.place(mark.value) * 150 + mark.shift + (Double($0) + 0.5 - Double(mark.words.count) / 2) * word) }
    }.sorted { $0.1 < $1.1 }.map { "\($0) \(Int($1.rounded()))" }
}
let zero = #"{"value": 0, "label": "0"}"#
check(try beside(chart("negative", -900, 100, zero + #", {"value": -400, "label": "400", "side": "deficit", "goal": true}"#, sides: #""up": null, "down": "surplus""#)) == ["goal 62", "400 75", "deficit 88", "0 135", "surplus 148"]
      && beside(chart("positive", -700, 300, zero + #", {"value": 300, "label": "300", "side": "surplus", "goal": true}"#, sides: #""up": null, "down": "deficit""#)) == ["goal -13", "300 0", "surplus 13", "0 45", "deficit 58"],
      "the goal with its side at its line, which is the upper one, and the other side below zero")
check(try beside(chart("positive", -700, 300, zero, sides: #""up": "surplus", "down": "deficit""#)) == ["surplus 32", "0 45", "deficit 58"]
      && beside(chart("negative", -700, 300, #"{"value": 0, "label": "0", "goal": true}"#, sides: #""up": "deficit", "down": "surplus""#)) == ["deficit 79", "goal 92", "0 105", "surplus 118"],
      "both sides at zero without a goal, and around one of 0")
check(try beside(chart("negative", -900, 100, zero + #", {"value": -100, "label": "100", "side": "deficit", "goal": true}"#)) == ["goal 87", "100 100", "deficit 113", "0 135"], "a goal near zero stands beyond its line")
check(try beside(chart("positive", -900, 100, zero + #", {"value": 1, "label": "1", "side": "surplus", "goal": true}"#, sides: #""up": null, "down": "deficit""#)) == ["goal -25", "1 -12", "surplus 1", "0 15", "deficit 28"],
      "and clear of the zero when its line is almost there")
let atTop = try chart("negative", -400, 100), words = [Mark(words: ["goal", "400", "deficit"], value: -400, shift: 0), Mark(words: ["surplus"], value: 0, shift: 13)]
let free = atTop.inset(height: 178, word: 13, over: 4, under: 6) { _ in words }
check(free.top == 15.5 && free.bottom == 0 && atTop.inset(height: 178, word: 13, over: 4, under: 6) { _ in [] } == (0, 0), "a drawing begins lower for words at its edge")
let shallow = try chart("negative", -950, 50).inset(height: 178, word: 13, over: 4, under: 6) { _ in [words[1]] }
check(shallow.top == 0 && abs((178 - shallow.bottom) * 0.95 + 19.5 - 184) < 0.1, "and ends higher")
// A figure 10 high at the end of its bar, in a drawing 150 high with the zero line at 135 and a goal of −400 at 75: its edges.
func edges(_ up: String, _ low: Double, _ high: Double, _ value: Double, _ goal: Double?, turned: Bool = false) throws -> [Double] {
    let middle = try chart(up, low, high).middle(of: .init(value: value, goal: goal, high: 10, turned: turned), height: 150)
    return [middle - 5, middle + 5].map { ($0 * 10).rounded() / 10 }
}
check(try edges("negative", -900, 100, -800, -400) == [3, 13] && edges("negative", -900, 100, 80, -400) == [149, 159] && edges("negative", -900, 100, -3000, -400) == [-12, -2]
      && edges("positive", -900, 100, -200, nil) == [47, 57], "over a bar that goes up, also over one that is cut, and under one that goes down")
check(try edges("negative", -900, 100, 0, -400) == [121, 131] && edges("negative", -900, 100, -2, -400) == [121, 131], "clear of the zero line also without a bar to speak of")
check(try edges("negative", -900, 100, -400, -400) == [63, 73] && edges("negative", -900, 100, -380, -400) == [63, 73] && edges("negative", -900, 100, -320, -400) == [63, 73]
      && edges("negative", -900, 100, -290, -400) == [79.5, 89.5], "a goal's line that it would meet goes under it")
check(try edges("negative", -900, 100, -340, -400, turned: true) == [72, 82], "but behind one that stands on its end")
let ends = try chart("negative", -900, 100).inset(height: 170, word: 13, over: 4, under: 30, figures: [-900, 100].map { .init(value: $0, goal: nil, high: 10) }) { _ in [] }
check(abs(ends.top - 12) < 0.1 && abs(ends.bottom - 12) < 0.1, "the drawing leaves room for the figures at its ends")
func room(_ up: String, _ low: Double, _ high: Double, _ goal: Double?) throws -> [Double] { let room = try chart(up, low, high).room(goal: goal, height: 150); return [room.from, room.to, room.hangs ? 1 : 0] }
check(try room("negative", -900, 100, -450) == [67.5, 135, 0] && room("negative", -900, 100, -60) == [0, 126, 0] && room("positive", -300, 200, nil) == [0, 60, 0],
      "the words of a day without a bar stand on the zero line, and its goal does not cross them")
check(try room("positive", -700, 0, nil) == [0, 150, 1] && room("negative", -100, 900, -50) == [15, 150, 1], "they hang from it when there is no room above")
// Dec 25 to 31 with +300 and then −390, and a range without a base burn.
let changed = try AgentAPI.decoder.decode(WeekRecords.Calories.Net.self, from: Data(#"{"up": "negative", "low": -900, "high": 300, "ticks": [], "sides": {"up": null, "down": "surplus"}, "headline": null, "notice": null, "goals": {"caption": "Goal: 300 surplus to Dec 27 · 390 deficit from Dec 28", "starts": [3]}, "days": []}"#.utf8))
check(changed.goals == .init(caption: "Goal: 300 surplus to Dec 27 · 390 deficit from Dec 28", starts: [3]) && lastNet.goals == nil && lastWeek.trackers[0].goals == nil, "which goal held when, only where it changes")
let noNet = try AgentAPI.decoder.decode(WeekRecords.Calories.Net.self, from: Data(#"{"up": null, "low": null, "high": null, "ticks": [], "headline": null, "notice": "No base burn set. You can set it in chat.", "days": null}"#.utf8))
check(noNet.chart == nil && noNet.notice == "No base burn set. You can set it in chat.", "no net without a base burn, and why")
check(["today", "empty", "counted", "future"].map { WeekRecords.Entry(date: Day("2026-12-31")!, state: $0, label: nil).without } == ["open", "no record", nil, nil], "the words of a day of a week without a bar")
if let calories = lastWeek.calories {
    check(calories.high == 2113 && calories.days[0].burned?.parts.map(\.detail) == ["Base burn, 1740 kcal", "Swimming, 269 kcal"]
          && calories.days[0].eaten?.parts.map(\.type) == ["breakfast", "lunch", "dinner", "snack"] && calories.days[1].eaten == nil
          && calories.days[1].note == "no record" && calories.days[2].line == "Eaten 1919 · Burned 1740 · 179 kcal surplus", "the parts of a day")
}
check(lastWeek.trackers.map(\.title) == ["Protein", "Fat", "Carbs", "Fiber"] && lastWeek.trackers.map(\.average) == [100.9, 62.5, 180.2, 20.8]
      && lastWeek.trackers.map { $0.target?.label } == ["≥ 130 g", "≤ 60 g", "≤ 180 g", "≥ 28 g"]
      && lastWeek.trackers[0].days[2].detail == "95.8 g · 74% of 130 g" && lastWeek.trackers[0].days[2].level == 0.7369, "its nutrients and their goals")
check([0, 90, 180, 400].map(WeekRecords.Tracker(name: "", title: "", unit: "g", average: nil, target: nil, goals: nil, high: 180, days: []).height) == [0, 0.5, 1, 1], "a bar is never higher than the drawing")
check(lastWeek.foodTypes.rows.map(\.pct) == [38, 36, 19, 5, 2] && lastWeek.exercise.count == 3 && lastWeek.exercise.rows.map(\.detail) == ["60 min", "5 km"], "its types")
let firstDay = try weekRecords(["weight_line": NSNull(), "calories": NSNull(), "profile_name": NSNull(), "trackers": [],
                                "net": ["value": nil, "unit": "kcal", "figure": nil, "days": 0, "detail": "No finished day is counted yet"] as [String: Any?]])
check(firstDay.netSpoken == "Net calories, No finished day is counted yet" && firstDay.weightLine == nil && firstDay.calories == nil && firstDay.profileName == nil, "a week with little in it")
check(steps([nil, 0.5, 0.8, nil, 0.8]) == [[CGPoint(x: 1, y: 0.5), CGPoint(x: 2, y: 0.5), CGPoint(x: 2, y: 0.8), CGPoint(x: 3, y: 0.8)],
                                           [CGPoint(x: 4, y: 0.8), CGPoint(x: 5, y: 0.8)]], "a goal that changes is a step, and one that is missing a gap")
let stacked = try AgentAPI.decoder.decode(WeekRecords.Calories.Bar.self, from: Data("""
{"kcal": 800, "parts": [{"type": "lunch", "title": "Lunch", "icon": "lunch", "kcal": 600, "detail": ""}, {"type": "drink", "title": "Drink", "icon": null, "kcal": 0, "detail": ""},
                        {"type": "snack", "title": "Snack", "icon": null, "kcal": 200, "detail": ""}]}
""".utf8)).places(high: 1000, height: 100)
check(stacked.map(\.part) == [0, 2] && stacked.map(\.bottom) == [0, 60] && stacked.map(\.height) == [60, 20], "parts stand on each other, and one without calories nowhere")

// Month is the same with more days: some of the made-up December, and its last days as they were on the 30th.
let december = try weekRecords(["kind": "month", "start": "2026-12-01", "end": "2026-12-31", "title": "Last month",
                                "days": (1...31).map { ["date": String(format: "2026-12-%02d", $0), "state": $0 < 30 ? "counted" : $0 == 30 ? "today" : "future",
                                                        "label": $0 % 7 == 1 ? "\($0)" : nil] as [String: Any?] }])
check(december.kind == .month && december.days.isMonth && !lastWeek.days.isMonth && december.kind.dates(from: december.start, to: december.end, seen: Day("2027-01-05")!) == "December 2026"
      && lastWeek.kind.dates(from: lastWeek.start, to: lastWeek.end, seen: Day("2026-12-31")!) == "Dec 21 – 27", "a calendar month has its name for its dates")
check(december.days.compactMap(\.label) == ["1", "8", "15", "22", "29"] && lastWeek.days.allSatisfy { $0.label == nil } && december.days.reached == 30, "the labels under it, and the days up to today")
check((WeekKind.weeks + WeekKind.months).map(\.rawValue) == ["week", "last7", "month", "past-month"]
      && (WeekKind.weeks + WeekKind.months).map(\.name) == ["Mon–Sun", "Past 7 days", "Calendar month", "Past month"]
      && WeekKind.week.current == "This week" && WeekKind.pastMonth.current == "Past month" && WeekKind.pastMonth.isMonth && !WeekKind.last7.isMonth, "the ways to choose the days")
// Dec 1, 22, 23 and 29.
let monthly = try AgentAPI.decoder.decode(WeekRecords.Calories.self, from: Data("""
{"high": 2000, "net": {"up": "negative", "low": -900, "high": 200, "ticks": [], "sides": {"up": null, "down": null}, "headline": null, "notice": null, "days": [
          {"value": -446, "figure": "446 kcal deficit", "cut": false}, {"value": null, "figure": null, "cut": false},
          {"value": 179, "figure": "179 kcal surplus so far", "cut": false}, {"value": -857, "figure": "857 kcal deficit", "cut": false}]},
 "days": [{"net": -446, "note": null, "burned": {"kcal": 2127, "parts": [{"type": "base", "title": "Base burn", "icon": "base", "kcal": 1740, "detail": ""}]}, "eaten": null, "line": null},
          {"net": null, "note": "no record", "burned": null, "eaten": null, "line": null}, {"net": 179, "note": null, "burned": null, "eaten": null, "line": null},
          {"net": -857, "note": null, "burned": null, "eaten": null, "line": null}],
 "rows": [{"name": "eaten", "title": "Eaten", "figure": "1658 kcal a day", "up": "positive", "low": 0, "high": 2000, "ticks": [{"value": 2000, "label": "2000"}], "values": [1681, null, 1919, 1275]},
          {"name": "exercise", "title": "Exercise", "figure": "5873 kcal", "up": "positive", "low": 0, "high": 500, "ticks": [{"value": 500, "label": "500"}], "values": [387, null, null, 402]},
          {"name": "net", "title": "Net", "figure": "8127 kcal deficit", "up": "negative", "low": -900, "high": 200,
           "ticks": [{"value": 0, "label": "0"}, {"value": -900, "label": "900", "side": "deficit"}], "values": [-446, null, 179, -857]}]}
""".utf8))
let rows = monthly.rows ?? []
check(lastWeek.calories?.rows == nil && rows.map(\.figure) == ["1658 kcal a day", "5873 kcal", "8127 kcal deficit"]
      && rows[2].marks(height: 32, word: 13, under: 6) == [.init(words: ["0"], value: 0, shift: 0), .init(words: ["900", "deficit"], value: -900, shift: 0)], "the rows of a month's breakdown")
func lowMarks(_ low: Double, _ high: Double) throws -> [Mark] {
    try AgentAPI.decoder.decode(WeekRecords.Calories.Row.self, from: Data(#"{"name": "net", "title": "Net", "figure": null, "up": "positive", "low": \#(low), "high": \#(high), "ticks": [{"value": 0, "label": "0"}, {"value": \#(low), "label": "900", "side": "deficit"}], "values": []}"#.utf8)).marks(height: 30, word: 12, under: 6)
}
check(try lowMarks(-900, 300).map(\.shift) == [-6, -1.5] && lowMarks(-900, 900).map(\.shift) == [-6, -9], "words at the lower end stay over the days, and the zero over them")
check(rows[0].place(500) == 0.75 && rows[1].place(0) == 1 && [-900, 200, -1411].map(rows[2].place) == [0, 1, 0], "each on its own scale, the net with the same sign upward as in Net")
// December seen on the 3rd: its two finished days end the scale at zero, and today is beyond it on the other side.
func early(_ up: String, _ low: Double, _ high: Double) throws -> WeekRecords.Calories.Row {
    try AgentAPI.decoder.decode(WeekRecords.Calories.Row.self, from: Data(#"{"name": "net", "title": "Net", "figure": null, "up": "\#(up)", "low": \#(low), "high": \#(high), "ticks": [], "values": []}"#.utf8))
}
func netBars(_ row: WeekRecords.Calories.Row, _ values: [Double]) -> [[Double]] {
    values.map { row.bar($0, height: 50) }.map { [$0.long.rounded(), $0.down ? 1 : 0, $0.cut ? 1 : 0] }
}
check(try netBars(early("negative", -500, 0), [-446, -256, 46, -600, 0]) == [[45, 0, 0], [26, 0, 0], [4, 1, 1], [50, 0, 1], [2, 0, 0]], "a bar goes the way of its sign, also where the scale has no room for it")
check(try netBars(early("positive", 0, 500), [446, 256, -46, 600, 0]) == [[45, 0, 0], [26, 0, 0], [4, 1, 1], [50, 0, 1], [2, 0, 0]], "and with a goal above zero")
func overRows(_ day: Int, isToday: Bool = false) -> [String] { rows.map { monthly.words(of: $0, on: day, isToday: isToday) } }
check(overRows(0) == ["1681 kcal", "387 kcal", "446 kcal deficit\u{a0}· base\u{a0}burn\u{a0}1740"] && overRows(1) == ["no record", "none", "—"]
      && overRows(2, isToday: true) == ["1919 kcal so far", "none", "179 kcal surplus so far"] && overRows(1, isToday: true) == ["no record so far", "none", "—"], "a chosen day over them")
let wide = Columns(margin: 34, width: 349, count: 7), thin = Columns(margin: 34, width: 344, count: 31)
check(thin.each == 10 && thin.middle(0) == 39 && thin.middle(30) == 339 && [43.9, 44, 343.9].map(thin.day) == [0, 1, 30], "the columns of a month")
check([45.0, 60].map { Columns(margin: $0, width: 349, count: 7).word } == [13, 17.875], "words in the margin that grow with it")
check(wide.each == 45 && wide.middle(0) == 56.5 && wide.middle(6) == 326.5 && [33.9, 34, 78.9, 79, 348.9, 349].map(wide.day) == [nil, 0, 0, 1, 6, nil], "the day under a finger")
// Tuesday's base burn without food, and Wednesday's with a low part on its food.
let bars = [CGRect(x: 83.5, y: 26, width: 17.5, height: 124), CGRect(x: 128.5, y: 26, width: 17.5, height: 124),
            CGRect(x: 147, y: 50, width: 17.5, height: 100), CGRect(x: 147, y: 46, width: 17.5, height: 4)]
func tapped(_ x: Double, _ y: Double) -> Int? { nearest(CGPoint(x: x, y: y), in: bars, of: wide) }
check(tapped(118, 145) == nil && tapped(100, 145) == 0 && tapped(125, 145) == 1, "a tap means a part of its own day, and nothing beside an only bar")
check(tapped(155, 48) == 3 && tapped(155, 30) == 3 && tapped(155, 80) == 2 && tapped(155, 20) == nil && nearest(.zero, in: [], of: wide) == nil, "the part it is on or next to")
check(try lastWeek.days.reached == 7 && weekRecords(["days": [["date": "2026-12-28", "state": "today"], ["date": "2026-12-29", "state": "future"]]]).days.reached == 1
      && [WeekRecords.Entry]().reached == 0, "the days up to today")
check(unbroken("665 kcal deficit · goal 400 deficit") == "665\u{a0}kcal\u{a0}deficit\u{a0}· goal\u{a0}400\u{a0}deficit", "where the words of a day may break")
func dates(_ start: String, seen: String) -> String { let day = Day(start)!; return day.text(to: day.adding(6), seen: Day(seen)!) }
check(dates("2026-12-21", seen: "2026-12-31") == "Dec 21 – 27" && dates("2026-12-28", seen: "2026-12-31") == "Dec 28 – Jan 3"
      && dates("2026-12-28", seen: "2027-01-05") == "Dec 28 – Jan 3" && dates("2026-12-19", seen: "2027-01-05") == "Dec 19 – 25, 2026"
      && dates("2026-11-30", seen: "2027-01-05") == "Nov 30 – Dec 6, 2026" && dates("2026-12-28", seen: "2028-01-05") == "Dec 28, 2026 – Jan 3, 2027",
      "a week's dates, with the year in another one")
func range(_ kind: WeekKind, _ day: String, today: String) -> [String] { let range = kind.range(with: Day(day)!, today: Day(today)!); return [range.start.iso, range.end.iso] }
check(["2026-12-21", "2026-12-27"].allSatisfy { range(.week, $0, today: "2027-01-01") == ["2026-12-21", "2026-12-27"] }
      && range(.week, "2027-01-01", today: "2027-01-01") == ["2026-12-28", "2027-01-03"], "the days of a week that the server could not name")
check(["2026-12-26", "2027-01-01"].allSatisfy { range(.last7, $0, today: "2027-01-01") == ["2026-12-26", "2027-01-01"] }
      && ["2026-12-19", "2026-12-25"].allSatisfy { range(.last7, $0, today: "2027-01-01") == ["2026-12-19", "2026-12-25"] }, "and of 7 days before the past 7")
check(range(.month, "2026-12-31", today: "2027-01-05") == ["2026-12-01", "2026-12-31"] && range(.month, "2028-02-10", today: "2028-03-05") == ["2028-02-01", "2028-02-29"]
      && ["2026-12-06", "2027-01-05"].allSatisfy { range(.pastMonth, $0, today: "2027-01-05") == ["2026-12-06", "2027-01-05"] }
      && range(.pastMonth, "2027-03-31", today: "2027-03-31") == ["2027-03-01", "2027-03-31"] && range(.pastMonth, "2027-02-28", today: "2027-03-31") == ["2027-02-01", "2027-02-28"],
      "and of a month")
func beside(_ kind: WeekKind, _ way: Int, _ day: String, today: String) -> String? { kind.beside(way, Day(day)!, today: Day(today)!)?.iso }
check(beside(.week, -1, "2027-01-01", today: "2027-01-01") == "2026-12-27" && beside(.week, 1, "2026-12-15", today: "2027-01-01") == "2026-12-21"
      && beside(.week, 1, "2026-12-27", today: "2027-01-01") == nil && beside(.last7, 1, "2026-12-15", today: "2027-01-01") == "2026-12-19"
      && beside(.month, -1, "2026-12-27", today: "2027-01-01") == "2026-11-30" && beside(.month, 1, "2026-12-27", today: "2027-01-01") == nil
      && beside(.pastMonth, 1, "2026-11-20", today: "2027-01-05") == nil && beside(.pastMonth, 1, "2026-10-20", today: "2027-01-05") == "2026-11-06",
      "a day of the range beside one that the server could not name, or the range with today")
check(unbroken("Nov 30 – Dec 6, 2026", at: "–") == "Nov\u{a0}30\u{a0}– Dec\u{a0}6,\u{a0}2026", "where two dates may break")

let scans = try AgentAPI.decoder.decode(ScanRecords.self, from: Data("""
{"weight_unit": "kg", "unit": "kg", "scans": [
  {"id": "s1", "date": "2025-12-10", "method": null, "total_mass": null, "body_fat_pct": 24.8, "fat_mass": null, "lean_mass": null,
   "bone_mineral_content": null, "visceral_fat": null, "note": "at the gym"},
  {"id": "s2", "date": "2026-03-07", "method": "DEXA", "total_mass": 82.8, "body_fat_pct": 23.1, "fat_mass": 19.1, "lean_mass": 60.6,
   "bone_mineral_content": 3.1, "visceral_fat": 0.7, "note": null}],
 "change": {"from": "2025-12-10", "to": "2026-03-07", "total_mass": null, "body_fat_pct": -1.7, "fat_mass": null, "lean_mass": null,
            "bone_mineral_content": null, "visceral_fat": null}}
""".utf8))
check(scans.points(\.bodyFatPct).map(\.value) == [24.8, 23.1] && scans.points(\.fatMass).map(\.date.iso) == ["2026-03-07"], "a scan without a measure has no point for it")
check(scans.scans[0].measures.list("kg").map(\.text) == ["24.8%"] && scans.scans[1].measures.list("kg").map(\.text) == ["23.1%", "19.1 kg", "60.6 kg", "82.8 kg", "3.1 kg", "0.7 kg"], "a scan's measures")
check(scans.change?.from.iso == "2025-12-10" && scans.change?.measures.list("kg").map(\.name) == ["Body fat"], "the change of what both scans measured")
let unscanned = try AgentAPI.decoder.decode(ScanRecords.self, from: Data(#"{"weight_unit": "kg", "unit": null, "scans": [], "change": null}"#.utf8))
check(unscanned.scans.isEmpty && unscanned.change == nil && unscanned.unit == nil && unscanned.weightUnit == "kg", "no scans, but the unit that is set")

print(failures == 0 ? "All checks passed." : "\(failures) failed.")
exit(failures == 0 ? 0 : 1)

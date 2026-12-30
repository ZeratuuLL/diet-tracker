// Checks of the pieces that need no device: event parsing, a live turn, decoding, addresses, model
// ranking, Markdown blocks and a draft. Run by test.sh as a plain macOS program.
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
let refusal = AgentAPI(server: AgentAPI.address("my-mac.example.ts.net")!)
    .refusal(403, Data(#"{"error": {"code": "host_not_allowed", "message": "no"}}"#.utf8))
check(refusal.refused && refusal.message.contains("--allow-host my-mac.example.ts.net"), "a refused host name says how to allow it")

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

print(failures == 0 ? "All checks passed." : "\(failures) failed.")
exit(failures == 0 ? 0 : 1)

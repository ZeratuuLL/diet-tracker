"""The model's thinking: read from each backend, placed in the reply, streamed and saved."""
import copy
import json
import shutil
import unittest
from pathlib import Path

from packages.agent import store as storage
from packages.agent.runner import Turns, _Turn, summary
from packages.agent.runtimes.base import Text, Thinking, ToolCall, ToolResult, TurnContext
from packages.agent.runtimes.claude_code_local import ClaudeCodeLocal
from packages.agent.runtimes.codex_local import CodexLocal
from packages.testing import scratch

OK = {"status": "ok"}
BREAK = "\n\n"


def example():
    """The items of a reply with thinking before its calls and after them."""
    return [Text("🙂"), *(Thinking(piece) for piece in (BREAK, "AB", "C", "D")),
            ToolCall("a", "log_food", {}), ToolResult("a", OK), ToolCall("b", "log_food", {}), ToolResult("b", OK),
            Thinking(BREAK), Thinking("EF"), Text("Done.")]


def block(text, at, after):
    return {"text": text, "at": at, "after": after}


def piece(index, at, after, text):
    return "thinking", {"turn": 1, "index": index, "at": at, "after": after, "text": text}


def started(call_id):
    return "call_started", {"turn": 1, "call_id": call_id, "tool": "Log food", "at": 2}


def ended(call_id):
    return "call_ended", {"turn": 1, "call_id": call_id, "outcome": "completed"}


def said(words):
    return "text", {"turn": 1, "text": words}


class ChatCase(unittest.TestCase):
    def setUp(self):
        root = scratch()
        self.addCleanup(shutil.rmtree, root)
        self.store = storage.Store(root)

    def turn(self):
        """A running reply, and the driver that takes its items."""
        turn = _Turn(self.store.create("claude-code-local", "m", "low")["id"], 1)
        user = self.store.append(turn.conversation_id, 1, "user", text="Hello")
        turn.events.put(("turn_started", {"seq": user["seq"], "turn": 1}))
        return Turns(self.store, "", None), turn


class PlaceTests(ChatCase):
    def feed(self, items):
        turns, turn = self.turn()
        for item in items:
            turns._event(turn, item)
        return self.store.records(turn.conversation_id), turn.events.after(0, 0)[0]

    def test_the_example_is_streamed_saved_and_read(self):
        records, events = self.feed(example())
        self.assertEqual(events[1:], [
            said("🙂"), piece(0, 2, 0, "AB"), piece(0, 2, 0, "C"), piece(0, 2, 0, "D"),
            started("a"), ended("a"), started("b"), ended("b"), piece(1, 2, 2, "EF"), said("Done.")])
        self.assertEqual([(row["type"], row.get("text") or row.get("call_id")) for row in records[1:]], [
            ("assistant_fragment", "🙂"), ("thinking", "ABCD"),
            ("tool_call", "a"), ("tool_result", "a"), ("tool_call", "b"), ("tool_result", "b"),
            ("thinking", "EF"), ("assistant_fragment", "Done.")])
        self.assertEqual(storage.thinking(records), {1: [block("ABCD", 2, 0), block("EF", 2, 2)]})
        self.assertEqual([call["at"] for call in storage.calls(records)[1]], [2, 2])

    def test_a_client_that_joins_gets_each_block_so_far_once(self):
        _, events = self.feed(example())
        kept = copy.deepcopy(events)
        self.assertEqual(summary(events[:4]), [events[0], said("🙂"), piece(0, 2, 0, "ABC")])
        self.assertEqual(summary(events), [events[0], said("🙂Done."), piece(0, 2, 0, "ABCD"), started("a"),
                                           ended("a"), started("b"), ended("b"), piece(1, 2, 2, "EF")])
        self.assertEqual(events, kept)

    def test_white_space_alone_starts_no_block(self):
        records, events = self.feed([Thinking(BREAK), Thinking(" "), Text("Hi"), Thinking("\n")])
        self.assertEqual(storage.thinking(records), {})
        self.assertEqual(events[1:], [said("Hi")])

    def test_everything_but_the_thinking_reads_the_same_without_it(self):
        records, _ = self.feed(example())
        plain = [row for row in records if row["type"] != "thinking"]
        for read in (storage.messages, storage.calls, storage.next_actor):
            self.assertEqual(read(records), read(plain))


class ParserTests(unittest.TestCase):
    def test_claude_code_gives_each_piece_once(self):
        reader = ClaudeCodeLocal()
        lines = [{"type": "stream_event", "event": event} for event in (
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "First "}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "look."}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "s"}})]
        lines.append({"type": "assistant", "message": {"id": "m", "content": [
            {"type": "thinking", "thinking": "First look.", "signature": "s"}]}})
        self.assertEqual([item for line in lines for item in reader.parse(json.dumps(line))],
                         [Thinking(BREAK), Thinking("First "), Thinking("look.")])

    def test_codex_gives_its_headings(self):
        def read(**item):
            return CodexLocal().parse(json.dumps({"type": "item.completed", "item": {"id": "item_1", **item}}))
        self.assertEqual(read(type="reasoning", text="**One**\n**Two**"), [Thinking(BREAK), Thinking("**One**\n**Two**")])
        self.assertEqual(read(type="reasoning", text=None), [])

class AskedForTests(unittest.TestCase):
    def test_both_command_line_backends_ask_for_it_in_new_and_resumed_chats(self):
        root = scratch()
        self.addCleanup(shutil.rmtree, root)
        context = TurnContext("c", 1, Path(__file__).resolve().parents[3], root)
        for native in ({}, {"session_id": "saved"}):
            argv = ClaudeCodeLocal().launch("model", "low", native, context).argv
            self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), {"showThinkingSummaries": True})
        for native in ({}, {"thread_id": "saved"}):
            self.assertIn('model_reasoning_summary="auto"', CodexLocal().launch("model", "low", native, context).argv)


if __name__ == "__main__":
    unittest.main()

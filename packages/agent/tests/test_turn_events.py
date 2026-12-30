"""A running turn's events: what a joining client gets first, that it then misses and repeats nothing,
and which tool calls and answers of a turn are saved."""
import shutil
import unittest

from packages.agent.runner import Events, Turns, _Turn
from packages.agent.runtimes.base import Text, ToolCall, ToolResult
from packages.agent.store import Store
from packages.testing import scratch

STARTED = ("turn_started", {"seq": 1, "turn": 3})


def text(words):
    return "text", {"turn": 3, "text": words}


def running(*events):
    turn = Events()
    turn.put(STARTED, *events)
    return turn


class TurnEventsTests(unittest.TestCase):
    def test_a_join_before_the_first_text_gets_the_start_and_then_all_text(self):
        turn = running()
        opening, position = turn.join()
        self.assertEqual(opening, [STARTED])
        turn.put(text("Hello"))
        self.assertEqual(turn.after(position, 0), ([text("Hello")], False))

    def test_text_right_after_the_summary_arrives_once(self):
        turn = running(text("one "), text("two "))
        opening, position = turn.join()
        turn.put(text("three"))
        self.assertEqual(opening, [STARTED, text("one two ")])
        self.assertEqual(turn.after(position, 0), ([text("three")], False))

    def test_a_join_at_the_end_gets_the_final_event_or_is_refused(self):
        turn, final = running(text("all")), ("turn_completed", {"seq": 2, "turn": 3})
        _, position = turn.join()
        self.assertEqual(turn.after(position, 0), ([], False))
        turn.end(final)
        self.assertEqual(turn.after(position, 0), ([final], True))
        self.assertIsNone(turn.join())

    def test_a_server_stop_ends_without_a_final_event(self):
        turn = running(text("part"))
        _, position = turn.join()
        turn.end()
        self.assertEqual(turn.after(position, 0), ([], True))

    def test_the_summary_repeats_every_call_in_order_after_the_whole_text(self):
        def call(kind, call_id, **fields):
            return f"call_{kind}", {"turn": 3, "call_id": call_id, **fields}

        first, ended = call("started", "a", tool="Log food", at=4), call("ended", "a", outcome="completed")
        second = call("started", "b", tool="Log food", at=6)
        turn = running(text("ab🙂"), first, ended,
                       text("cd"), second)
        self.assertEqual(turn.join()[0], [STARTED, text("ab🙂cd"), first, ended, second])

    def test_readers_do_not_take_events_from_each_other(self):
        turn = running(text("one"), text("two"))
        self.assertEqual(turn.after(0, 0), turn.after(0, 0))
        self.assertEqual(turn.after(0, 0), ([STARTED, text("one"), text("two")], False))


class SavedCallsTests(unittest.TestCase):
    """Items of a CLI turn through the turn driver into a real chat log."""

    def setUp(self):
        root = scratch()
        self.addCleanup(shutil.rmtree, root)
        self.store = Store(root)
        self.turns = Turns(self.store, "", None)
        self.turn = _Turn(self.store.create("codex-local", "m", "low")["id"], 1)

    def feed(self, *items):
        """The records and stream events these items add."""
        saved, streamed = len(self.store.records(self.turn.conversation_id)), len(self.turn.events.after(0, 0)[0])
        for item in items:
            self.turns._event(self.turn, item)
        return (self.store.records(self.turn.conversation_id)[saved:], self.turn.events.after(streamed, 0)[0])

    def test_after_stop_a_late_call_and_answer_are_saved_but_not_streamed(self):
        self.feed(ToolCall("c1", "log_food", {"date": "2026-01-01"}))
        self.turn.stop = "cancelled"
        body = {"status": "ok", "data": {"hours": []}}
        records, streamed = self.feed(ToolResult("c1", None, "uncertain"),
                                      ToolCall("c2", "log_food", {"date": "2026-01-02"}),
                                      ToolResult("c2", body), Text("late"))
        self.assertEqual([{key: row[key] for key in row if key not in ("seq", "turn")} for row in records], [
            {"type": "tool_call", "call_id": "c2", "name": "log_food", "arguments": {"date": "2026-01-02"}},
            {"type": "tool_result", "call_id": "c2", "result": body, "outcome": "completed"}])
        self.assertEqual(self.turn.pending, {"c1"})
        self.assertEqual(streamed, [])

    def test_every_answer_stays_with_its_call(self):
        first, second = {"status": "ok", "data": {"for": "a"}}, {"status": "rejected", "error": "invalid_parameter"}
        half_emoji = {"name": "\ud83d"}  # not text a file can hold as it is, and no reason to lose the reply
        records, streamed = self.feed(ToolCall("a", "log_food", {"day": 1}), ToolCall("b", "log_food", half_emoji),
                                      ToolResult("b", second, "failed"), ToolResult("a", first))
        self.assertEqual([row["arguments"] for row in records if row["type"] == "tool_call"], [{"day": 1}, half_emoji])
        self.assertEqual([(row["call_id"], row["result"], row["outcome"]) for row in records if row["type"] == "tool_result"],
                         [("b", second, "failed"), ("a", first, "completed")])
        self.assertEqual([(data["call_id"], data["outcome"]) for name, data in streamed if name == "call_ended"],
                         [("b", "failed"), ("a", "completed")])


if __name__ == "__main__":
    unittest.main()

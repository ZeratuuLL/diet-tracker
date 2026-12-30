"""Model families, names, and which models a chat can be moved to."""
import shutil
import unittest
from types import SimpleNamespace

from packages.agent.model_catalog import Catalogs, _answer, _clean, _offered, family
from packages.agent.runtimes.base import CatalogModel
from packages.agent.server import _Reply, _model_name, _selection
from packages.agent.store import Store, turns
from packages.testing import scratch


class FamilyTests(unittest.TestCase):
    def test_family_follows_the_canonical_id_never_the_label(self):
        for model, resolved, expected in (("gpt-6.2-sol", None, "gpt"), ("gpt-6.3-astra", None, "gpt"),
                ("sonnet", "claude-sonnet-5-5", "claude"), ("opus", "claude-opus-5-5", "claude"),
                ("opus", "claude-opus-5-6", "claude"),
                ("gpt-6.4-example", None, "gpt"), ("sonnet", "custom-deployment", None), ("sonnet", None, None),
                ("o3", None, None), ("custom", None, None)):
            with self.subTest(model=model, resolved=resolved):
                row = _clean([CatalogModel(model, label="claude-sonnet-5-5", resolved_id=resolved)])[0]
                self.assertEqual((row["resolved_id"], row["family"]), (resolved, expected))


    def test_every_family_saved_by_an_earlier_release_is_still_recognized(self):
        # Saved chats carry these pairs; the runner refuses a turn when the family no longer matches.
        for model, expected in (("gpt-6.2-sol", "gpt"), ("claude-sonnet-5-5", "claude"), ("claude-opus-5-5", "claude"),
                ("claude-haiku-5-5", "claude"), ("claude-fable-5-2", "claude"), ("claude-fable-5-1", "claude"),
                ("claude-fable-5", "claude")):
            self.assertEqual(family(model), expected)

    def test_a_chat_saved_without_its_family_can_change_model_only_within_it(self):
        root = scratch()
        self.addCleanup(shutil.rmtree, root)
        store = Store(root)
        chat = store.create("codex-local", "gpt-6-sol", "medium", model_identity="gpt-6-sol")["id"]
        with self.assertRaisesRegex(ValueError, "model_family_fixed"):
            store.set_settings(chat, "opus", "high", model_family="claude", model_identity="claude-opus-5-5")
        self.assertEqual(store.meta(chat)["model"], "gpt-6-sol")
        store.set_settings(chat, "gpt-6.3-astra", "high", model_family="gpt", model_identity="gpt-6.3-astra")
        saved = store.meta(chat)
        self.assertEqual((saved["model"], saved["model_identity"], saved["model_family"]),
                         ("gpt-6.3-astra", "gpt-6.3-astra", "gpt"))
        # What a plain name stood for was never recorded here, so its family stays unknown.
        old = store.create("claude-code-local", "opus", "medium")["id"]
        with self.assertRaisesRegex(ValueError, "model_family_unknown"):
            store.set_settings(old, "sonnet", "high", model_family="claude", model_identity="claude-sonnet-5-5")


class NameTests(unittest.TestCase):
    def test_a_saved_model_is_shown_by_name_without_a_catalog(self):
        for model, identity, expected in (
                ("opus", "claude-opus-5-5", "Opus 5.5"),
                ("opus", None, "Opus"),
                ("claude-haiku-4-5-20251001", None, "Haiku 4.5"),
                ("claude-sonnet-5", "claude-sonnet-5", "Sonnet 5"),
                ("claude-sonnet-4-20250514", None, "Sonnet 4"),
                ("gpt-6.3-astra", "gpt-6.3-astra", "GPT-6.3-Astra"),
                ("gpt-5.6-luna", None, "GPT-5.6-Luna"),
                ("gpt-7", None, "GPT-7"),
                ("o3", None, "o3")):
            with self.subTest(model=model):
                self.assertEqual(_model_name(model, identity), expected)

    def test_a_catalog_names_a_model_as_a_saved_chat_does(self):
        for model, label, resolved, expected in (
                ("opus", "Opus", "claude-opus-5-5", "Opus 5.5"),
                ("gpt-6.1-terra", "GPT-6.1 Terra", None, "GPT-6.1-Terra"),
                ("claude-haiku-5-5", None, "claude-haiku-5-5", "Haiku 5.5"),
                ("o3", "O3 mini", None, "O3 mini"), ("o3", None, None, "o3")):
            with self.subTest(model=model, label=label):
                self.assertEqual(_clean([CatalogModel(model, label=label, resolved_id=resolved)])[0]["label"], expected)

    def test_a_turn_keeps_the_model_its_plain_name_stood_for(self):
        root = scratch()
        self.addCleanup(shutil.rmtree, root)
        store = Store(root)
        chat = store.create("claude-code-local", "opus", "low", model_family="claude", model_identity="claude-opus-5-5")["id"]
        store.append(chat, 1, "user", text="hi", runtime="claude-code-local", model="opus", effort="low")
        store.set_settings(chat, "opus", "high", model_family="claude", model_identity="claude-opus-5-6")
        store.append(chat, 2, "user", text="hi", runtime="claude-code-local", model="opus", effort="high")
        unrecorded = {"turn": 3, "type": "user", "text": "hi", "model": "opus", "effort": "high"}
        self.assertEqual([_model_name(turn["model"], turn["model_identity"])
                          for turn in turns([*store.records(chat), unrecorded])], ["Opus 5.5", "Opus 5.6", "Opus"])


class OfferTests(unittest.TestCase):
    def test_minimum_version_compares_numbers_and_judges_an_alias_by_what_it_resolves_to(self):
        for model, resolved, expected in (
                ("gpt-6.3-astra", None, True), ("gpt-6.4-example", None, True), ("gpt-6.10-sol", None, True), ("gpt-7", None, True),
                ("gpt-6.2-sol", None, True), ("gpt-6.1-sol", None, False), ("gpt-6-luna", None, False), ("gpt-5.6-luna", None, False),
                ("opus", "claude-opus-5-5", True), ("claude-sonnet-5", None, True),
                ("claude-opus-10-1", None, True), ("opus", "claude-opus-4-8", False),
                ("claude-haiku-4-5-20251001", None, False), ("claude-sonnet-4-20250514", None, False),
                ("opus", None, False), ("gpt-oss-120b", None, False), ("custom", None, False)):
            with self.subTest(model=model, resolved=resolved):
                rows = _clean([CatalogModel(model, label="Opus 5.6", resolved_id=resolved)])
                self.assertEqual(_offered(rows[0]), expected)
                answer = _answer("codex-local", "ok", models=rows)
                self.assertEqual((answer["models"], answer["older"]), (rows, []) if expected else ([], rows))

    def test_an_older_model_is_accepted_only_for_the_chat_already_on_it(self):
        runtime = SimpleNamespace(name="codex-local", catalog=tuple(
            CatalogModel(model, efforts=("low", "high")) for model in ("gpt-6.3-astra", "gpt-6-sol", "gpt-6-astra")))
        catalogs = Catalogs({"codex-local": runtime}.get, ".")
        body = {"model": "gpt-6-sol", "effort": "high"}
        self.assertEqual(_selection(catalogs, runtime, body, "gpt-6-sol"),
                         {**body, "model_family": "gpt", "model_identity": "gpt-6-sol"})
        for current, effort, code in ((None, "high", "model_not_in_catalog"), ("gpt-6-astra", "high", "model_not_in_catalog"),
                                      ("gpt-6-sol", "max", "effort_invalid")):
            with self.subTest(current=current, effort=effort), self.assertRaises(_Reply) as refused:
                _selection(catalogs, runtime, {"model": "gpt-6-sol", "effort": effort}, current)
            self.assertEqual(refused.exception.code, code)


if __name__ == "__main__":
    unittest.main()

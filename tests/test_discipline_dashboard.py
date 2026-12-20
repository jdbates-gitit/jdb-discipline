import datetime
import json
import sys
import types
import unittest
import tempfile
from pathlib import Path
from html.parser import HTMLParser
from unittest.mock import patch

sys.modules.setdefault("anthropic", types.SimpleNamespace())

import discipline_dashboard as discipline


class DisciplineGeneratorTests(unittest.TestCase):
    def test_all_seven_voices_are_eligible_for_every_role(self):
        sources = [source for source in discipline.READING_SOURCES if source["lead"]]
        self.assertEqual(len(sources), 7)
        self.assertTrue(all(s[role] for s in sources for role in ("lead", "companion", "echo")))

    def test_recent_reading_is_excluded_when_unused_options_exist(self):
        today = datetime.date(2026, 9, 20)
        state = {
            "history": [
                {"date": today.isoformat(), "lead": "tao:1", "companion": "", "echo": ""}
            ]
        }
        tao = next(source for source in discipline.READING_SOURCES if source["id"] == "tao")
        _, available = discipline.available_passage_ids(tao, state, today)
        self.assertNotIn("1", available)

    def test_brother_lawrence_library_has_all_conversations_and_letters(self):
        source = {"id": "brother_lawrence", "file": discipline.HERE / "sources/brother_lawrence.json"}
        readings = json.loads(source["file"].read_text(encoding="utf-8"))
        self.assertEqual(len(readings), 19)
        self.assertIn("conversation_4", readings)
        self.assertIn("letter_15", readings)

    def test_psalms_library_is_complete_and_preserves_known_reading(self):
        source = {"id": "psalms", "file": discipline.HERE / "sources/psalms.json"}
        readings = discipline.load_source(source)
        self.assertEqual(set(readings), {str(number) for number in range(1, 151)})
        self.assertEqual(sum(len(entry["verses"]) for entry in readings.values()), 2461)
        self.assertEqual(len(readings["119"]["verses"]), 176)
        self.assertEqual(readings["23"]["verses"][0]["text"], "The LORD is my shepherd; I shall not want.")
        self.assertEqual(len(readings["23"]["verses"]), 6)
        self.assertNotIn("Project Gutenberg", readings["150"]["text"])

    def test_new_rotation_balances_seven_leads_and_has_no_retired_sources(self):
        start = datetime.date(2026, 10, 3)
        state = {"history": []}
        leads, companions = [], []
        for offset in range(56):
            day = start + datetime.timedelta(days=offset)
            lead = discipline.pick_lead(state, day)
            companion = discipline.pick_companion(lead, state, day)
            leads.append(lead["source"]["id"])
            self.assertNotEqual(lead["source"]["id"], companion["source"]["id"])
            companions.append(companion["source"]["id"])
            candidates = discipline.pick_echo_candidates(lead, companion, state, day)
            for reading in (lead, companion, *candidates):
                self.assertNotIn(reading["source"]["id"], {"psalms", "brother_lawrence"})
            self.assertTrue(all(c["source"]["id"] not in {lead["source"]["id"], companion["source"]["id"]} for c in candidates))
            state["history"].append(discipline.history_entry(lead, companion, candidates[0], day=day, state=state))
        for source in discipline.READING_SOURCES:
            self.assertEqual(leads.count(source["id"]), 8)
        self.assertEqual(set(companions), {source["id"] for source in discipline.READING_SOURCES})
        self.assertLess(max(companions.count(source) for source in set(companions)), 28)

    def test_psalms_excerpts_preserve_complete_consecutive_verses(self):
        source = {"id": "psalms", "file": discipline.HERE / "sources/psalms.json"}
        readings = discipline.load_source(source)
        for target in (discipline.EXCERPT_TARGET_CHARS, discipline.ECHO_TARGET_CHARS):
            for entry in readings.values():
                with patch.object(discipline.random, "choice", side_effect=lambda groups: groups[-1]) as choose:
                    excerpt, title = discipline.psalm_excerpt(entry, target)
                groups = choose.call_args.args[0]
                self.assertEqual([verse for group in groups for verse in group], entry["verses"])
                self.assertEqual(excerpt, "\n\n".join(verse["text"] for verse in groups[-1]))
                if len(groups) > 1:
                    self.assertIn("· excerpt", title)
                    self.assertIn(str(groups[-1][0]["number"]), title)
                else:
                    self.assertEqual(title, entry["title"])

    def test_editorial_validation_requires_questions_and_known_echo(self):
        echo = {
            "selection_key": "heraclitus:10",
            "source": {"label": "Heraclitus"},
        }
        result = {
            "daily_question": "What becomes possible when I meet this moment with trust?",
            "lead_lens": "The passage asks us to notice how we judge. It brings that habit into view.",
            "daily_action": "I will notice one quick judgment and take a breath.",
            "evening_question": "What did I notice after waiting a moment?",
            "echo_key": "heraclitus:10",
            "echo_note": "A useful echo.",
            "confluence": "A confluence that preserves difference.",
            "carry_question": "What is the next honest and loving action available to me?",
        }
        validated, selected = discipline.validate_editorial(result, [echo])
        self.assertEqual(validated, result)
        self.assertEqual(selected, echo)

    def test_incomplete_editorial_sequence_is_rejected_as_a_unit(self):
        echo = {"selection_key": "heraclitus:10"}
        valid = {
            "daily_question": "What honest step can I take into this unfolding day?",
            "lead_lens": "The passage asks us to notice how we judge. It brings that habit into view.",
            "echo_key": echo["selection_key"],
            "confluence": "A confluence.",
            "daily_action": "I will notice one quick judgment and take a breath.",
            "evening_question": "What did I notice after waiting a moment?",
        }
        for field, value in (
            ("lead_lens", "A summary without two sentences."),
            ("daily_question", "What do I see? What else am I missing?"),
            ("daily_action", None),
            ("daily_action", "word " * 70),
            ("evening_question", "This is not a question even with enough words"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                discipline.validate_editorial({**valid, field: value}, [echo])

    def test_seven_day_trail_deduplicates_reruns_and_omits_future_and_old_dates(self):
        day = datetime.date(2026, 10, 3)
        history = [{"date": (day - datetime.timedelta(days=offset)).isoformat(), "lead": f"tao:{offset}"} for offset in range(10)]
        history.extend([{"date": day.isoformat(), "lead": "psalms:46"}, {"date": "2026-10-04"}, {"date": "bad"}])
        trail = discipline.seven_day_trail(history, day)
        self.assertEqual(len(trail), 7)
        self.assertEqual(trail[0]["lead"], "psalms:46")
        self.assertEqual(trail[-1]["date"], "2026-09-27")

    def test_history_saves_public_practice_fields_and_preserves_selection_history(self):
        source = next(source for source in discipline.READING_SOURCES if source["id"] == "tao")
        reading = {"source": source, "selection_key": "tao:1", "passage_title": "Chapter 1"}
        editorial = {"daily_question": "A question?", "carry_question": "A notice question?", **discipline.PRACTICE_DEFAULTS}
        state = {"history": [{"date": "2026-10-03", "lead": "psalms:46"}]}
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(discipline, "STATE_FILE", Path(temporary) / "state.json"):
                discipline.record_history(state, reading, reading, reading, editorial, datetime.date(2026, 10, 3))
        self.assertEqual(len(state["history"]), 2)
        self.assertEqual(state["history"][-1]["daily_action"], editorial["daily_action"])
        self.assertEqual(state["history"][-1]["lead_title"], "Chapter 1")
        self.assertNotIn("note", state["history"][-1])

    def test_render_discloses_sources_rotation_and_ai_role(self):
        source = next(source for source in discipline.READING_SOURCES if source["id"] == "tao")
        reading = {
            "source": source,
            "passage_id": "1",
            "selection_key": "tao:1",
            "passage_title": "Chapter 1",
            "passage_text": "A source reading.",
        }
        editorial = {
            "daily_question": "What honest step can I take into this unfolding day?",
            "lead_lens": "A brief lead lens.",
            "companion_note": "A brief companion note.",
            "echo_key": "tao:1",
            "echo_note": "A brief echo note.",
            "confluence": "A confluence that names both meeting and difference.",
            "carry_question": "What loving action is available in the next moment?",
        }
        rendered = discipline.build_html(reading, reading, reading, editorial)
        self.assertIn("about 14.3%", rendered)
        self.assertIn("All seven voices can lead", rendered)
        self.assertIn("Montaigne", rendered)
        self.assertNotIn("Psalms is the companion every other day", rendered)
        self.assertIn("Dhammapada", rendered)
        self.assertIn("Walt Whitman", rendered)
        self.assertIn("40 possible lenses", rendered)
        self.assertIn("conditionally licensed", rendered)
        self.assertIn("©1985 Buddhist Publication Society", rendered)
        self.assertIn("Anthropic Claude Haiku 4.5", rendered)
        self.assertIn("The original readings come from the credited editions.", rendered)
        self.assertIn("Into the Day", rendered)
        self.assertIn("Return Tonight", rendered)
        self.assertIn("Seven-Day Trail", rendered)
        self.assertIn("Surrender", rendered)
        for label in ("In brief.", "Reflect.", "Try today.", "Read deeper", "About the readings"):
            self.assertIn(label, rendered)
        self.assertEqual(rendered.count('class="card-link"'), 3)
        self.assertIn('src="practice.js"', rendered)
        self.assertIn("Return Tonight saves notes only in this browser.", rendered)

        class IdParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []
            def handle_starttag(self, tag, attrs):
                self.ids.extend(value for key, value in attrs if key == "id")
        parser = IdParser()
        parser.feed(rendered)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))

    def test_trail_escapes_editorial_text_and_shows_legacy_selections_honestly(self):
        day = datetime.date(2026, 10, 3)
        entries = [{"date": "2026-10-02", "lead": "tao:1"}, {
            "date": "2026-10-03", "lead": "psalms:46",
            "daily_question": '<script>alert("test")</script>',
            "carry_question": "A question?", **discipline.PRACTICE_DEFAULTS,
        }]
        rendered = discipline.build_trail_html(entries, day)
        self.assertNotIn('<script>alert', rendered)
        self.assertIn('&lt;script&gt;', rendered)
        self.assertIn("Practice prompts were not saved before this update", rendered)


if __name__ == "__main__":
    unittest.main()

"""Query/rest-feedback regressions; no microphone, TTS, model or Max required.

Run: .venv/bin/python -m unittest discover -s camera -p test_voice_queries.py -v
"""

import threading
import unittest
from unittest.mock import MagicMock, call, patch

import numpy as np

import voice_queries
from voice_mvp import Controller, SAMPLE_RATE
from voice_parser import parse_command, split_numbered_part_request
from voice_queries import answer_query, rest_feedback


def stems(start, end, *tracks):
    return {"cmd": "play_stems", "start": start, "end": end, "tracks": list(tracks)}


class QueryTests(unittest.TestCase):
    def test_measure_questions(self):
        for text in ["Which measure am I pointing to?", "What measure am I on?",
                     "What's my current measure?", "Where am I?",
                     "Can you tell me the current measure?"]:
            with self.subTest(text=text):
                self.assertEqual(answer_query(text, 7), "Your selected measure is 7.")

    def test_no_selected_measure(self):
        self.assertIn("No measure is selected", answer_query("Where am I?", None))

    def test_inventory_comes_from_score_parts(self):
        for text in ["What instruments are available?", "Which instruments can I play?",
                     "List the instruments", "What instruments can I choose?",
                     "Can you tell me what instruments are available?"]:
            with self.subTest(text=text):
                answer = answer_query(text, None)
                self.assertIn("Flute 1, Flute 2", answer)
                self.assertIn("Horn 4", answer)
                self.assertIn("Cello", answer)
                self.assertIn("Double Bass", answer)
                self.assertNotIn("effect", answer)

    def test_commands_and_transport_questions_are_not_intercepted(self):
        for text in ["play flute one", "play measures five through eight",
                     "play full mix", "stop", "both", "play both for me",
                     "Which measure is playing?", "What instruments are playing?"]:
            with self.subTest(text=text):
                self.assertIsNone(answer_query(text, 7))

    def test_instrument_activity_comes_from_the_selected_measure(self):
        self.assertEqual(answer_query("Is horn four playing in this measure?", 13),
                         "Horn 4 rests in measure 13.")
        self.assertEqual(answer_query("Does French horn 3 play here?", 15),
                         "Horn 3 plays in measure 15.")
        self.assertIn("No measure is selected", answer_query("Does horn four play here?", None))

    def test_only_unqualified_numbered_parts_need_clarification(self):
        self.assertIsNotNone(split_numbered_part_request("Play cello and trombone from measure 13."))
        for text in ["Play cello and trombone two", "Play both trombones",
                     "Play everything except horn and trombone",
                     "Play cello and trombone, actually violin one"]:
            with self.subTest(text=text):
                self.assertIsNone(split_numbered_part_request(text))

    def test_distorted_activity_questions_use_score_data(self):
        for text in ("A snare drum play in this", "It's a snare drum playing in this measure"):
            self.assertEqual(answer_query(text, 14), "Snare Drum plays in measure 14.")
        self.assertEqual(answer_query("Is flute play is measure?", 14),
                         "Flute 1 plays in measure 14. Flute 2 plays in measure 14.")

    def test_known_absent_part_and_unrecognized_name_are_distinguished(self):
        self.assertEqual(answer_query("Timpani", 14), "There is no timpani part in this score.")
        self.assertEqual(answer_query("Is timpunny playing in this measure?", 14),
                         "I didn't recognize the instrument name. Please ask again.")

    def test_position_question_can_ask_for_adjacent_measure(self):
        self.assertEqual(answer_query("One measure am I aiming", 14), "Your selected measure is 14.")
        self.assertEqual(answer_query("What is the measure before this measure?", 14),
                         "The previous measure is 13.")
        self.assertEqual(answer_query("Which bar after this bar?", 14), "The next measure is 15.")
        self.assertIn("There is no measure after", answer_query("What is the next measure?", 16))

    def test_missing_inventory_is_not_invented(self):
        with patch.object(voice_queries, "TRACKS_PATH") as path:
            path.read_text.side_effect = FileNotFoundError
            self.assertIn("can't read", answer_query("What instruments are available?", 7))


class RestFeedbackTests(unittest.TestCase):
    def test_rests_at_start(self):
        self.assertEqual(rest_feedback(stems(1, 2, "fl1")),
                         "Flute 1: no notes in measure 1.")

    def test_rest_at_start_is_reported_even_if_part_enters_later(self):
        self.assertEqual(rest_feedback(stems(1, 16, "fl1")),
                         "Flute 1: no notes in measure 1.")

    def test_single_measure(self):
        self.assertEqual(rest_feedback(stems(4, 4, "fh4")), "Horn 4: no notes in measure 4.")

    def test_multi_part_reports_only_resting_part(self):
        self.assertEqual(rest_feedback(stems(1, 16, "fl1", "vc")),
                         "Flute 1: no notes in measure 1.")

    def test_sounding_and_unpitched_parts(self):
        self.assertIsNone(rest_feedback(stems(1, 16, "vc", "sn", "bd")))

    def test_effects_have_no_score_activity_claim(self):
        self.assertIsNone(rest_feedback(stems(1, 2, "room")))

    def test_full_mix_and_stop_are_untouched(self):
        self.assertIsNone(rest_feedback({"cmd": "play_all", "start": 1, "end": 2}))
        self.assertIsNone(rest_feedback({"cmd": "stop"}))

    def test_missing_score_is_unknown_activity(self):
        with patch.object(voice_queries.ET, "parse", side_effect=FileNotFoundError):
            self.assertEqual(rest_feedback(stems(1, 2, "fl1")),
                             "I can't determine the instrument activity right now.")

    def test_missing_part_or_measure_does_not_assert_silence(self):
        for xml in ['<score-partwise/>',
                    '<score-partwise><part id="P1"><measure number="2">'
                    '<note><rest/></note></measure></part></score-partwise>']:
            with self.subTest(xml=xml):
                tree = voice_queries.ET.ElementTree(voice_queries.ET.fromstring(xml))
                with patch.object(voice_queries.ET, "parse", return_value=tree):
                    self.assertIsNone(rest_feedback(stems(1, 2, "fl1")))


class ControllerQueryTests(unittest.TestCase):
    def setUp(self):
        self.ctrl = Controller(7, MagicMock(), MagicMock())
        self.ctrl._state = Controller.PROCESSING
        self.ctrl._last_start = 4
        self.audio = np.zeros(SAMPLE_RATE, dtype=np.float32)

    def run_request(self, text, anchor=7, query_anchor=7):
        with patch("voice_mvp._record_until", return_value=self.audio), \
             patch("voice_mvp._transcribe", return_value=text):
            self.ctrl._run_recording(threading.Event(), anchor, 0, 4, query_anchor)

    def test_queries_speak_without_parse_playback_or_history_changes(self):
        pending = {"anchor": 3, "question": "Flute one, flute two, or both?"}
        self.ctrl._pending = pending
        with patch("voice_mvp._llm_parse") as parse, \
             patch("voice_mvp._dispatch") as dispatch, \
             patch("voice_mvp._speak") as speak:
            self.run_request("Which measure am I pointing to?")
        speak.assert_called_once_with("Your selected measure is 7.")
        parse.assert_not_called()
        dispatch.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()
        self.assertEqual(self.ctrl._last_start, 4)
        self.assertEqual(self.ctrl._pending, pending)
        self.assertEqual(self.ctrl._state, Controller.IDLE)

    def test_query_uses_current_selection_without_changing_pending_anchor(self):
        pending = {"anchor": 3, "question": "Flute one, flute two, or both?"}
        self.ctrl._pending = pending
        with patch("voice_mvp._speak") as speak:
            self.run_request("Which measure am I pointing to?", anchor=3, query_anchor=9)
        speak.assert_called_once_with("Your selected measure is 9.")
        self.assertEqual(self.ctrl._pending, pending)

    def test_activity_question_bypasses_playback_parser_during_clarification(self):
        pending = {"anchor": 3, "question": "Flute one, flute two, or both?"}
        self.ctrl._pending = pending
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Is horn four playing in this measure?", anchor=3, query_anchor=13)
        speak.assert_called_once_with("Horn 4 rests in measure 13.")
        parse.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()
        self.assertEqual(self.ctrl._pending, pending)

    def test_logged_trombone_request_waits_and_preserves_other_parts(self):
        text = "Play bassoon one, bassoon two, horn one, horn three, horn four, and trombone"
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request(text, anchor=13, query_anchor=13)
            speak.assert_called_once_with("Trombone one, two, or both?")
            parse.assert_not_called()
            self.ctrl._client.send_message.assert_not_called()
            anchor = self.ctrl._pending["anchor"]
            parse.side_effect = lambda text, anchor, **kwargs: (parse_command(text, anchor), None)
            self.run_request("Trombone two", anchor=anchor, query_anchor=15)
        self.ctrl._client.send_message.assert_called_once_with(
            "/play_stems", [13, 4, "bsn1", "bsn2", "fh1", "fh3", "fh4", "tbn2"]
        )
        self.assertIsNone(self.ctrl._pending)

    def test_both_trombones_preserve_an_explicit_range(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            parse.side_effect = lambda text, anchor, **kwargs: (parse_command(text, anchor), None)
            self.run_request("Play cello and trombone measures three through five")
            self.ctrl._client.send_message.assert_not_called()
            self.run_request("Both")
        self.ctrl._client.send_message.assert_called_once_with(
            "/play_stems", [3, 3, "vc", "tbn1", "tbn2"]
        )

    def test_absent_current_selection_does_not_reuse_pending_anchor(self):
        self.ctrl._pending = {"anchor": 3, "question": "Flute one, flute two, or both?"}
        with patch("voice_mvp._speak") as speak:
            self.run_request("Where am I?", anchor=3, query_anchor=None)
        self.assertIn("No measure is selected", speak.call_args.args[0])

    def test_notice_precedes_unchanged_playback(self):
        command = stems(1, 16, "fl1", "vc")
        events = []

        def dispatch(cmd, client):
            events.append(cmd)
            return True

        with patch("voice_mvp._llm_parse", return_value=(command, None)), \
             patch("voice_mvp._speak", side_effect=lambda text: events.append(text)), \
             patch("voice_mvp._dispatch", side_effect=dispatch):
            self.run_request("play flute one and cello", anchor=1)
        self.assertEqual(events, ["Flute 1: no notes in measure 1.", command])
        self.assertEqual(self.ctrl._last_start, 1)

    def test_only_flute_four_is_rejected_and_horn_four_can_be_confirmed(self):
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Play flute four and horn four", anchor=13)
            speak.assert_called_once_with("I couldn't find flute four in the score. Play the remaining parts?")
            parse.assert_not_called()
            self.ctrl._client.send_message.assert_not_called()
            self.run_request("Oh yes", anchor=self.ctrl._pending["anchor"], query_anchor=15)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_stems", [13, 4, "fh4"])

    def test_logged_unavailable_parts_are_never_substituted(self):
        text = "Play flute one, trombone one, horn one, snare drum, timpani, and violin three"
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request(text, anchor=13)
            speak.assert_called_once_with(
                "I couldn't find timpani, violin three in the score. Play the remaining parts?"
            )
            parse.assert_not_called()
            self.ctrl._client.send_message.assert_not_called()
            self.run_request("Go ahead", anchor=13)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with(
            "/play_stems", [13, 4, "fl1", "tbn1", "fh1", "sn"]
        )

    def test_declining_partial_playback_clears_the_request(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            self.run_request("Play timpani and cello measures four through six")
            self.run_request("No")
        self.assertIsNone(self.ctrl._pending)
        parse.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()

    def test_replay_uses_last_successful_range_and_parts(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            parse.side_effect = [(stems(14, 16, "vln2"), None), (stems(17, 16, "vc"), None)]
            self.run_request("Play violin one from the next measure to the end", anchor=13)
            self.run_request("Play cello from measure seventeen")
            self.run_request("Play the last command again", anchor=13)
        self.assertEqual(parse.call_count, 2)
        self.assertEqual(self.ctrl._client.send_message.call_args_list,
                         [call("/play_stems", [14, 3, "vln1"])] * 2)

    def test_replay_without_history_explains_the_missing_command(self):
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Go back to my last command")
        speak.assert_called_once_with("There's no previous playback to repeat yet.")
        parse.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()

    def test_play_it_refers_to_the_part_just_queried(self):
        self.ctrl._last_playback = stems(13, 16, "fh4")
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Does flute one have notes in this measure?", query_anchor=13)
            speak.assert_called_once_with("Flute 1 plays in measure 13.")
            self.run_request("Then play it", anchor=15, query_anchor=15)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_stems", [13, 4, "fl1"])

    def test_uncertain_play_it_requires_confirmation_of_the_queried_part(self):
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Does flute one have notes in this measure?", query_anchor=13)
            for text in ("Sam play it", "They play it", "Them play it", "Somebody play that part"):
                self.run_request(text, query_anchor=15)
                self.assertEqual(speak.call_args.args[0], "Play Flute 1, measures 13 through 16?")
                self.ctrl._client.send_message.assert_not_called()
            self.run_request("Yeah, go ahead", query_anchor=15)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_stems", [13, 4, "fl1"])

    def test_natural_follow_ups_resolve_to_the_queried_part(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            for text in ("Could you play that one for me?", "Can I hear it?",
                         "I'd like to listen to that part", "And then please play it"):
                self.run_request("Does flute one have notes in this measure?", query_anchor=13)
                self.run_request(text, query_anchor=15)
            parse.assert_not_called()
        self.assertEqual(self.ctrl._client.send_message.call_args_list,
                         [call("/play_stems", [13, 4, "fl1"])] * 4)

    def test_negated_reference_does_not_create_a_confirmation_or_play(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            self.run_request("Does flute one have notes in this measure?", query_anchor=13)
            self.run_request("I don't want to hear it")
            parse.assert_not_called()
        self.assertIsNone(self.ctrl._pending)
        self.ctrl._client.send_message.assert_not_called()

    def test_uncertain_play_it_without_context_does_not_replay_old_command(self):
        self.ctrl._last_playback = stems(13, 16, "fh4")
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("They play it", query_anchor=13)
            speak.assert_called_once_with("Please name the instrument you'd like to play.")
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()

    def test_negated_or_conversational_reply_cannot_trigger_playback(self):
        pending = {"anchor": 13, "question": "Which instrument would you like to play?"}
        self.ctrl._pending = pending
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            for text in ("Thank goodness that, did not play, flute one", "Thank goodness for flute one"):
                self.run_request(text, anchor=13, query_anchor=13)
                self.assertEqual(self.ctrl._pending, pending)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_not_called()

    def test_full_mix_uses_current_selection_and_accepts_known_asr_variant(self):
        self.ctrl._last_start = 12
        self.ctrl._last_playback = stems(12, 16, "fh1")
        with patch("voice_mvp._llm_parse") as parse:
            for text in ("Play the full mix", "Play the four mix"):
                self.run_request(text, anchor=13, query_anchor=13)
            parse.assert_not_called()
        self.assertEqual(self.ctrl._client.send_message.call_args_list,
                         [call("/play_all", [13, 4])] * 2)

    def test_bare_violin_does_not_guess_part_even_with_distorted_location(self):
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("Play violin from the curve measure", anchor=14, query_anchor=14)
            speak.assert_called_once_with("Violin one, two, or both?")
            self.ctrl._client.send_message.assert_not_called()
            self.run_request("Violin two", anchor=14, query_anchor=15)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_stems", [14, 3, "vln2"])

    def test_relative_range_without_parts_plays_only_the_requested_range(self):
        with patch("voice_mvp._speak"), patch("voice_mvp._llm_parse") as parse:
            self.run_request("Play from the previous measure to the next measure", anchor=14)
            self.run_request("Play from the previous measure to the next measure", anchor=1)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_all", [13, 3])

    def test_unclear_full_mix_requires_confirmation(self):
        with patch("voice_mvp._speak") as speak, patch("voice_mvp._llm_parse") as parse:
            self.run_request("On plays of full mix", anchor=13, query_anchor=14)
            speak.assert_called_once_with("Play the full mix, measures 14 through 16?")
            self.ctrl._client.send_message.assert_not_called()
            self.run_request("Yes", query_anchor=15)
            parse.assert_not_called()
        self.ctrl._client.send_message.assert_called_once_with("/play_all", [14, 3])

    def test_sounding_command_has_no_new_tts(self):
        command = stems(3, 8, "fl1")
        with patch("voice_mvp._llm_parse", return_value=(command, "Playing flute one.")), \
             patch("voice_mvp._speak") as speak, patch("voice_mvp._dispatch") as dispatch:
            self.run_request("play flute one measures three through eight")
        speak.assert_not_called()
        dispatch.assert_called_once_with(command, self.ctrl._client)

    def test_stop_during_notice_cancels_dispatch(self):
        with patch("voice_mvp._llm_parse", return_value=(stems(1, 2, "fl1"), None)), \
             patch("voice_mvp._speak", side_effect=lambda text: self.ctrl.on_stop()), \
             patch("voice_mvp._dispatch") as dispatch:
            self.run_request("play flute one measures one through two")
        dispatch.assert_not_called()
        self.assertEqual(self.ctrl._last_start, 4)

    def test_stop_during_query_does_not_send_playback(self):
        with patch("voice_mvp._speak", side_effect=lambda text: self.ctrl.on_stop()), \
             patch("voice_mvp._dispatch") as dispatch:
            self.run_request("What instruments can I choose?")
        dispatch.assert_not_called()
        self.assertEqual(self.ctrl._state, Controller.IDLE)


if __name__ == "__main__":
    unittest.main()

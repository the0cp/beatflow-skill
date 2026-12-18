# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from beatflow_core.cli import build_parser
from beatflow_core.composer import SongBuilder, beat, chord
from beatflow_core.composition_compiler import realize_composition
from beatflow_core.composition_diagnostics import compare_compositions, diagnose_composition
from beatflow_core.composition_models import Composition
from beatflow_core.composition_validation import validate_composition
from beatflow_core.harmony_utils import parse_chord_symbol
from beatflow_core.inspect_midi import inspect_midi
from beatflow_core.renderer import render_composition


def small_composition(title: str = "Small Composition") -> Composition:
    song = SongBuilder(
        title,
        intent="Exercise exact rhythm and direct MIDI rendering.",
        bpm=112,
        tonic="C",
        mode="major",
        ppq=960,
    )
    song.track("trk_lead", "Lead", program=40, monophonic=True, low=55, center=67, high=84)
    song.track("trk_keys", "Keys", program=0, low=48, center=62, high=79)
    section = song.section("a", "A", bars=2, energy=0.55)
    section.chord_bar(1, "Cmaj7")
    section.chord_bar(2, "Am9")
    line = section.segment(
        "line",
        "Line",
        track="trk_lead",
        functions=["foreground"],
        start=beat(0),
        duration=beat(8),
    )
    line.note(beat(0), beat(2, 3), chord(1), motif="seed")
    line.note(beat(1), beat(1), chord(3), motif="seed")
    line.note(beat(4), beat(2), chord(5))
    line.end()
    keys = section.segment(
        "keys",
        "Keys",
        track="trk_keys",
        functions=["harmony"],
        start=beat(0),
        duration=beat(8),
    )
    keys.chord(beat(0), beat(2), notes=3)
    keys.chord(beat(4), beat(2), notes=4, omit_root=False)
    keys.end()
    section.end()
    song.play("a1", "a")
    return song.build()


class BeatFlowCompositionTests(unittest.TestCase):
    def test_direct_pipeline_validates_realizes_and_renders(self) -> None:
        composition = small_composition()
        self.assertTrue(validate_composition(composition).valid)
        score = realize_composition(composition)
        self.assertEqual(len(score.notes), 10)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "small.mid"
            summary = render_composition(composition, output, score=score)
            inspection = inspect_midi(output)
        self.assertEqual(summary.notes, inspection["notes"])
        self.assertEqual(inspection["musical_tracks"], 2)

    def test_realization_is_deterministic_and_exact(self) -> None:
        first = realize_composition(small_composition()).notes
        second = realize_composition(small_composition()).notes
        self.assertEqual(first, second)
        self.assertIn(3, {note.duration.denominator for note in first})

    def test_compact_chord_parser_covers_common_symbols(self) -> None:
        self.assertEqual(parse_chord_symbol("CM7").degrees[7], 11)
        self.assertEqual(parse_chord_symbol("Bb13").root_pc, 10)
        self.assertEqual(parse_chord_symbol("F#m7b5").degrees[5], 6)
        self.assertEqual(parse_chord_symbol("Cmaj7/E").bass_pc, 4)
        self.assertNotIn(7, parse_chord_symbol("Cadd9").degrees)
        with self.assertRaises(ValueError):
            parse_chord_symbol("Cwhatever")

    def test_unsupported_chord_is_a_validation_error(self) -> None:
        payload = small_composition().model_dump(mode="json")
        payload["sections"][0]["harmony"][0]["symbol"] = "Cwhatever"
        report = validate_composition(Composition.model_validate(payload))
        self.assertIn("unsupported_chord", {item.code for item in report.issues})

    def test_unrepresentable_fraction_is_rejected(self) -> None:
        payload = small_composition().model_dump(mode="json")
        payload["sections"][0]["segments"][0]["events"][0]["onset"] = {
            "numerator": 1,
            "denominator": 7,
        }
        report = validate_composition(Composition.model_validate(payload))
        self.assertIn("unrepresentable_time", {item.code for item in report.issues})

    def test_missing_chord_degree_is_rejected(self) -> None:
        payload = small_composition().model_dump(mode="json")
        line = next(
            item for item in payload["sections"][0]["segments"] if item["id"] == "line"
        )
        line["events"][0]["target"]["degree"] = 7
        payload["sections"][0]["harmony"][0]["symbol"] = "C"
        report = validate_composition(Composition.model_validate(payload))
        self.assertIn("missing_chord_degree", {item.code for item in report.issues})

    def test_declared_interaction_is_advisory(self) -> None:
        payload = small_composition().model_dump(mode="json")
        payload["interactions"] = [
            {
                "id": "avoid_lock",
                "section_id": "a",
                "source": "foreground",
                "target": "harmony",
                "maximum_overlap": 0.1,
            }
        ]
        composition = Composition.model_validate(payload)
        self.assertTrue(validate_composition(composition).valid)
        self.assertIn(
            "interaction_overlap_miss",
            {item.code for item in diagnose_composition(composition).issues},
        )

    def test_declared_silence_is_advisory(self) -> None:
        payload = small_composition().model_dump(mode="json")
        payload["sections"][0]["silences"] = [
            {
                "id": "breath",
                "onset": {"numerator": 0},
                "duration": {"numerator": 1},
                "functions": ["foreground"],
            }
        ]
        report = diagnose_composition(Composition.model_validate(payload))
        self.assertIn("declared_silence_occupied", {item.code for item in report.issues})

    def test_target_duration_is_explicitly_checked(self) -> None:
        payload = small_composition().model_dump(mode="json")
        payload["target_duration_seconds"] = 10
        report = diagnose_composition(Composition.model_validate(payload))
        self.assertIn("target_duration_miss", {item.code for item in report.issues})

    def test_candidate_comparison_has_six_dimensions(self) -> None:
        original = small_composition("Original")
        payload = original.model_dump(mode="json")
        payload["title"] = "Variant"
        payload["sections"][0]["segments"][0]["events"][1]["onset"] = {
            "numerator": 3,
            "denominator": 2,
        }
        variant = Composition.model_validate(payload)
        comparison = compare_compositions([original, variant])
        self.assertEqual(len(comparison["dimensions"]), 6)
        self.assertLess(comparison["pairs"][0]["similarity"], 1.0)

    def test_cli_exposes_the_documented_commands(self) -> None:
        parser = build_parser()
        choices = next(action.choices for action in parser._actions if action.choices)
        self.assertEqual(set(choices), {"compose", "analyze", "compare", "inspect", "audition", "revise", "self-check"})


if __name__ == "__main__":
    unittest.main()

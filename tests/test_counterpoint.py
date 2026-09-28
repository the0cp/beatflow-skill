# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import unittest

from beatflow_core.composer import SongBuilder, beat, midi
from beatflow_core.composition_compiler import realize_composition
from beatflow_core.composition_diagnostics import diagnose_composition
from beatflow_core.composition_models import Composition
from beatflow_core.composition_validation import validate_composition


def satb_composition(
    *,
    resolution_faults: bool = False,
    transpose_soprano: bool = False,
):
    song = SongBuilder(
        "SATB Contract",
        intent="Exercise explicit voices and advisory counterpoint diagnostics.",
        bpm=80,
        tonic="C",
        mode="major",
    )
    track_specs = {
        "soprano": (60, 72, 96),
        "alto": (48, 64, 84),
        "tenor": (40, 57, 76),
        "bass": (28, 48, 67),
    }
    for part, (low, center, high) in track_specs.items():
        song.track(
            f"trk_{part}",
            part.title(),
            program=52,
            monophonic=True,
            low=low,
            center=center,
            high=high,
        )
        song.voice(f"v_{part}", part.title(), part=part)

    section = song.section("sec_chorale", "Chorale", bars=2, energy=0.5)
    if resolution_faults:
        section.chord_bar(1, "G7", function="dominant")
        section.chord_bar(2, "C", function="tonic")
        pitches = {
            "soprano": (71, 69),
            "alto": (65, 67),
            "tenor": (62, 64),
            "bass": (43, 48),
        }
    else:
        section.chord_bar(1, "C", function="tonic")
        section.chord_bar(2, "C", function="tonic")
        pitches = {
            "soprano": (67, 69),
            "alto": (60, 62),
            "tenor": (55, 57),
            "bass": (48, 50),
        }

    functions = {
        "soprano": ["foreground"],
        "alto": ["harmony"],
        "tenor": ["counterline"],
        "bass": ["low"],
    }
    for part in ("soprano", "alto", "tenor", "bass"):
        segment = section.segment(
            f"seg_{part}",
            part.title(),
            track=f"trk_{part}",
            voice=f"v_{part}",
            functions=functions[part],
            start=beat(0),
            duration=beat(8),
        )
        segment.note(beat(0), beat(4), midi(pitches[part][0]))
        segment.note(beat(4), beat(4), midi(pitches[part][1]))
        segment.end()
    section.end()
    song.play("occ_chorale", "sec_chorale")
    if transpose_soprano:
        song.arrange("occ_chorale", "seg_soprano", octave=2)
    song.counterpoint(
        "cp_chorale",
        "sec_chorale",
        voices=["v_soprano", "v_alto", "v_tenor", "v_bass"],
        description="Analyze the four explicit voices as common-practice SATB.",
    )
    return song.build()


class BeatFlowCounterpointTests(unittest.TestCase):
    def test_voice_identity_survives_realization_and_compilation(self) -> None:
        composition = satb_composition()
        report = validate_composition(composition)
        self.assertTrue(report.valid, report.model_dump_json(indent=2))
        score = realize_composition(composition)
        self.assertEqual(len(score.notes), 8)
        self.assertEqual(
            {note.source.voice_id for note in score.notes},
            {"v_soprano", "v_alto", "v_tenor", "v_bass"},
        )
        self.assertTrue(all(note.source.path for note in score.notes))

    def test_parallel_fifths_are_advisory_and_source_located(self) -> None:
        composition = satb_composition()
        report = diagnose_composition(composition)
        issues = [
            issue
            for issue in report.issues
            if issue.code == "counterpoint_parallel_fifths"
        ]
        self.assertTrue(issues)
        self.assertEqual(issues[0].dimension, "counterpoint")
        self.assertTrue(issues[0].locations)
        self.assertTrue(validate_composition(composition).valid)

    def test_tendency_tone_resolution_is_diagnosed(self) -> None:
        report = diagnose_composition(
            satb_composition(resolution_faults=True)
        )
        codes = {issue.code for issue in report.issues}
        self.assertIn("counterpoint_leading_tone_resolution", codes)
        self.assertIn("counterpoint_seventh_resolution", codes)

    def test_crossing_spacing_and_leap_findings_are_separate(self) -> None:
        payload = satb_composition().model_dump(mode="json")
        by_id = {
            segment["id"]: segment
            for segment in payload["sections"][0]["segments"]
        }
        soprano = by_id["seg_soprano"]["events"]
        alto = by_id["seg_alto"]["events"]
        soprano[0]["target"]["midi"] = 60
        soprano[1]["target"]["midi"] = 81
        alto[0]["target"]["midi"] = 72
        composition = Composition.model_validate(payload)
        report = diagnose_composition(composition)
        codes = {issue.code for issue in report.issues}
        self.assertIn("counterpoint_voice_crossing", codes)
        self.assertIn("counterpoint_spacing_exceeded", codes)
        self.assertIn("counterpoint_extreme_leap", codes)

    def test_hidden_perfect_and_doubling_are_diagnosed(self) -> None:
        payload = satb_composition(
            resolution_faults=True
        ).model_dump(mode="json")
        segments = {
            segment["id"]: segment
            for segment in payload["sections"][0]["segments"]
        }
        segments["seg_soprano"]["events"][0]["target"]["midi"] = 71
        segments["seg_alto"]["events"][0]["target"]["midi"] = 67
        segments["seg_tenor"]["events"][0]["target"]["midi"] = 59
        segments["seg_bass"]["events"][0]["target"]["midi"] = 43
        composition = Composition.model_validate(payload)
        codes = {
            issue.code for issue in diagnose_composition(composition).issues
        }
        self.assertIn("counterpoint_doubled_leading_tone", codes)

        hidden_payload = satb_composition().model_dump(mode="json")
        hidden_segments = {
            segment["id"]: segment
            for segment in hidden_payload["sections"][0]["segments"]
        }
        for segment_id, pitches in {
            "seg_soprano": (64, 67),
            "seg_alto": (60, 64),
            "seg_tenor": (55, 59),
            "seg_bass": (48, 55),
        }.items():
            segment = hidden_segments[segment_id]
            segment["events"][0]["target"]["midi"] = pitches[0]
            segment["events"][1]["target"]["midi"] = pitches[1]
        hidden = Composition.model_validate(hidden_payload)
        hidden_codes = {
            issue.code for issue in diagnose_composition(hidden).issues
        }
        self.assertIn("counterpoint_hidden_perfect", hidden_codes)

    def test_closed_arrival_checks_cadential_bass(self) -> None:
        payload = satb_composition().model_dump(mode="json")
        payload["sections"][0]["phrases"] = [
            {
                "id": "phr_close",
                "onset": {"numerator": 0, "denominator": 1},
                "duration": {"numerator": 8, "denominator": 1},
            }
        ]
        payload["sections"][0]["arrivals"] = [
            {
                "id": "arr_close",
                "phrase_id": "phr_close",
                "onset": {"numerator": 4, "denominator": 1},
                "closure": "closed",
            }
        ]
        composition = Composition.model_validate(payload)
        self.assertTrue(validate_composition(composition).valid)
        self.assertIn(
            "counterpoint_cadence_bass_not_root",
            {
                issue.code
                for issue in diagnose_composition(composition).issues
            },
        )

    def test_occurrence_treatment_is_checked_against_voice_range(self) -> None:
        report = diagnose_composition(
            satb_composition(transpose_soprano=True)
        )
        self.assertIn(
            "counterpoint_voice_out_of_range",
            {issue.code for issue in report.issues},
        )

    def test_explicit_pitch_outside_voice_range_remains_diagnostic(self) -> None:
        payload = satb_composition().model_dump(mode="json")
        soprano = next(
            segment
            for segment in payload["sections"][0]["segments"]
            if segment["id"] == "seg_soprano"
        )
        soprano["events"][0]["target"]["midi"] = 90
        composition = Composition.model_validate(payload)
        self.assertTrue(validate_composition(composition).valid)
        report = diagnose_composition(composition)
        self.assertIn(
            "counterpoint_voice_out_of_range",
            {issue.code for issue in report.issues},
        )

    def test_explicit_voices_may_share_a_polyphonic_track(self) -> None:
        payload = satb_composition().model_dump(mode="json")
        payload["tracks"][0]["monophonic"] = False
        for segment in payload["sections"][0]["segments"]:
            segment["track_id"] = "trk_soprano"
        composition = Composition.model_validate(payload)
        self.assertTrue(validate_composition(composition).valid)
        self.assertEqual(
            {note.source.voice_id for note in realize_composition(composition).notes},
            {"v_soprano", "v_alto", "v_tenor", "v_bass"},
        )

    def test_satb_profile_requires_declared_voice_order(self) -> None:
        composition = satb_composition()
        payload = composition.model_dump(mode="json")
        payload["counterpoint"][0]["voice_ids"] = [
            "v_alto",
            "v_soprano",
            "v_tenor",
            "v_bass",
        ]
        invalid = type(composition).model_validate(payload)
        report = validate_composition(invalid)
        self.assertFalse(report.valid)
        self.assertIn("satb_voice_order", {issue.code for issue in report.issues})


if __name__ == "__main__":
    unittest.main()

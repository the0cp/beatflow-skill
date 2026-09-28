# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import unittest

from beatflow_core.composer import SongBuilder, beat, midi
from beatflow_core.composition_diagnostics import (
    compare_revisions,
    diagnose_composition,
)
from beatflow_core.composition_models import Composition
from beatflow_core.composition_validation import validate_composition


def thematic_composition(
    *,
    relation: str = "transposed",
    altered_target: bool = False,
):
    song = SongBuilder(
        "Thematic Contract",
        intent="Exercise literal theme sources and declared transformations.",
        bpm=100,
        tonic="C",
        mode="major",
    )
    song.track(
        "trk_line",
        "Line",
        program=0,
        monophonic=True,
        low=48,
        center=66,
        high=84,
    )

    source = song.section("sec_source", "Source", bars=1, energy=0.4)
    source_line = source.segment(
        "seg_source",
        "Theme source",
        track="trk_line",
        functions=["foreground"],
        start=beat(0),
        duration=beat(4),
    )
    for onset, pitch in enumerate((60, 62, 64, 67)):
        source_line.note(beat(onset), beat(1), midi(pitch), motif="theme_a")
    source_line.end()
    source.end()

    target = song.section("sec_target", "Target", bars=1, energy=0.6)
    target_line = target.segment(
        "seg_target",
        "Theme return",
        track="trk_line",
        functions=["foreground"],
        start=beat(0),
        duration=beat(4),
    )
    target_pitches = (62, 64, 66, 69)
    if altered_target:
        target_pitches = (62, 64, 65, 67)
    for onset, pitch in enumerate(target_pitches):
        target_line.note(beat(onset), beat(1), midi(pitch), motif="theme_a")
    target_line.end()
    target.end()

    song.play("occ_source", "sec_source", development="statement")
    song.play("occ_target", "sec_target", development="develop")
    song.theme(
        "theme_a",
        "Primary theme",
        section="sec_source",
        segment="seg_source",
        onset=beat(0),
        duration=beat(4),
    )
    song.theme_use(
        "theme_a_return",
        "theme_a",
        section="sec_target",
        segment="seg_target",
        onset=beat(0),
        duration=beat(4),
        relation=relation,
    )
    return song.build()


class BeatFlowThematicTests(unittest.TestCase):
    def test_transposed_theme_relation_is_observed(self) -> None:
        composition = thematic_composition()
        validation = validate_composition(composition)
        self.assertTrue(validation.valid, validation.model_dump_json(indent=2))
        report = diagnose_composition(composition)
        metrics = report.metrics["thematic_relations"]["theme_a_return"]
        self.assertTrue(metrics["observed"])
        self.assertEqual(metrics["constant_pitch_offset"], 2)
        self.assertNotIn(
            "thematic_relation_not_observed",
            {issue.code for issue in report.issues},
        )

    def test_incorrect_transformation_claim_is_advisory(self) -> None:
        composition = thematic_composition(altered_target=True)
        report = diagnose_composition(composition)
        issues = [
            issue
            for issue in report.issues
            if issue.code == "thematic_relation_not_observed"
        ]
        self.assertTrue(issues)
        self.assertTrue(issues[0].locations)
        self.assertTrue(validate_composition(composition).valid)

    def test_missing_theme_reference_is_structurally_invalid(self) -> None:
        payload = thematic_composition().model_dump(mode="json")
        payload["thematic_relations"][0]["theme_id"] = "missing_theme"
        invalid = Composition.model_validate(payload)
        report = validate_composition(invalid)
        self.assertFalse(report.valid)
        self.assertIn(
            "missing_relation_theme",
            {issue.code for issue in report.issues},
        )

    def test_revision_diff_reports_resolved_thematic_finding(self) -> None:
        before = thematic_composition(altered_target=True)
        after = thematic_composition()
        report = compare_revisions(before, after)
        self.assertIn(
            "thematic_relation_not_observed",
            {item["code"] for item in report["resolved"]},
        )
        self.assertNotIn(
            "thematic_relation_not_observed",
            {item["code"] for item in report["introduced"]},
        )


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-3.0-only
import json
import subprocess
import sys
import tempfile
import unittest
from array import array
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from beatflow_core.inspect_midi import midi_performance

from evaluation.listening import Ballot, preferences
from evaluation.returns import HERE, Return, describe, extension_levels, pack, prepare, verify_edit


class ReturnStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        subprocess.run(
            [sys.executable, HERE / "returns.py", "prepare", "--out", cls.out],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        cls.rows = json.loads((cls.out / "analysis.json").read_bytes())

    def test_evaluation_pages_use_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            # Render the page text and redirect without requiring audio or FFmpeg.
            (out / "analysis.json").write_text("[]", encoding="utf-8")
            pack(out)
            for page in (HERE / "report.html", out / "index.html", out / "review.html"):
                with self.subTest(page=page.name):
                    html = page.read_text(encoding="utf-8")
                    self.assertIn('<html lang="en">', html)
                    self.assertNotRegex(html, r"[\u3400-\u9fff]")

    def test_reproduces_pilot_and_retains_all_controls(self):
        originals = sorted((self.out / "originals").glob("*.mid"))
        self.assertEqual(len(originals), 12)
        # Fixed digest of the twelve original MIDI files in filename order.
        self.assertEqual(
            sha256(b"".join(p.read_bytes() for p in originals)).hexdigest(),
            "905e308a53124c710e832fd9a8f54558211384935c587b08ba8c2e55942207cd",
        )
        takes = sorted(self.out.glob("*.mid"))
        self.assertEqual(len(takes), 20)
        # Four takes per piece from the pilot before adoption of the revision engine.
        self.assertEqual(
            sha256(b"".join(p.read_bytes() for p in takes)).hexdigest(),
            "bbd17711f64d61892c47ecefd80921a6ac9d28c321685c5c5fbb39808b33a134",
        )
        edited = [row for row in self.rows if row["takes"]]
        self.assertEqual(len(edited), 5)
        for row in edited:
            with self.subTest(sample=row["id"]):
                takes = row["takes"]
                self.assertEqual(row["original_sha256"], takes["original"]["midi_sha256"])
                self.assertEqual(len({take["midi_sha256"] for take in takes.values()}), 4)
                base = row["analysis"]
                self.assertTrue(base["focus"]["identical_starts"])
                self.assertTrue(base["backing"]["identical_starts"])
                pitch = takes["pitch"]["analysis"]
                self.assertTrue(pitch["focus"]["same_gates_at_onsets"])
                self.assertFalse(pitch["focus"]["same_pitches_at_onsets"])
                self.assertTrue(pitch["backing"]["identical_starts"])
                bass = takes["bass"]["analysis"]
                self.assertTrue(bass["focus"]["identical_starts"])
                self.assertFalse(bass["backing"]["identical_starts"])
                gate = takes["gate"]["analysis"]
                self.assertTrue(gate["focus"]["same_pitches_at_onsets"])
                self.assertTrue(gate["backing"]["identical_starts"])
                self.assertLess(Fraction(gate["return"]["silent_q"]), Fraction(base["return"]["silent_q"]))

    def test_chords_held_in_notes_and_active_backing(self):
        by_id = {r["id"]: r["analysis"] for r in self.rows}
        guitar = by_id["fusion_108_guitar_trio"]["return"]
        self.assertEqual((guitar["attacks"], guitar["chord_attacks"]), (13, 2))
        self.assertEqual(by_id["fusion_116_sax_piano"]["return"]["held_in"], 1)
        trap = by_id["trap_150_pluck_reply"]["return"]
        self.assertEqual((trap["internal_gaps"], trap["gaps_with_other_attacks"]), (11, 10))
        self.assertEqual(trap["silent_q"], "23/4")
        house = by_id["house_126_piano_release"]
        self.assertTrue(house["focus"]["identical_starts"])
        self.assertFalse(house["backing"]["identical_starts"])
        self.assertEqual(house["track_changes"], [{"track": "Drums", "removed": 3, "added": 0}])
        self.assertEqual(
            by_id["lofi_84_nylon_coda"]["track_changes"], [{"track": "Guitar", "removed": 3, "added": 2}]
        )

    def test_onset_pair_preserves_notes_touch_and_backing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prepare(folder, onset=True)
            row, = json.loads((folder / "analysis.json").read_bytes())
            name = "fusion_116_sax_piano"
            first = folder / f"{name}_original.mid"
            self.assertEqual(first.read_bytes(), (self.out / first.name).read_bytes())
            self.assertEqual(set(row["takes"]), {"original", "onset"})
            take = row["takes"]["onset"]
            self.assertEqual(take["changed_notes"], 10)
            self.assertEqual(take["analysis"]["return"]["silent_q"], "5/4")
            self.assertEqual(take["analysis"]["return"]["held_into_bars"], [18, 19, 20, 21])
            old, new = midi_performance(first), midi_performance(folder / f"{name}_onset.mid")
            for track in ("1", "2", "3", "4"):
                a, b = [[n for n in p.notes if n.source.track_id == track] for p in (old, new)]
                if track != "1":
                    self.assertEqual(a, b)
                    continue
                self.assertEqual([(n.pitch, n.velocity, n.duration) for n in a],
                                 [(n.pitch, n.velocity, n.duration) for n in b])
                self.assertEqual([n for n in a if n.absolute_onset < 68 or n.absolute_end > 84],
                                 [n for n in b if n.absolute_onset < 68 or n.absolute_end > 84])
            for kind in ("gate", "pitch", "bass"):
                other = midi_performance(self.out / f"{name}_{kind}.mid")
                with self.assertRaisesRegex(ValueError, "Unexpected changes"):
                    verify_edit(old, other, "1", 18, "onset")

    def test_decisions_keep_the_same_sources_and_isolate_each_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            prepare(out, decisions=True)
            rows = json.loads((out / "analysis.json").read_bytes())
            self.assertEqual([r["track"] for r in rows], ["Sax", "Guitar"])
            for row in rows:
                name, takes = row["id"], row["takes"]
                self.assertEqual(set(takes), {"original", "onset", "accent", "gate", "pitch", "reply", "bass"})
                self.assertEqual(len({t["midi_sha256"] for t in takes.values()}), 7)
                for kind in ("original", "pitch", "gate", "bass"):
                    path = out / f"{name}_{kind}.mid"
                    self.assertEqual(path.read_bytes(), (self.out / path.name).read_bytes())
                old = row["analysis"]["return"]
                moved = takes["onset"]["analysis"]["return"]
                self.assertEqual((moved["silent_q"], moved["attacks"]), (old["silent_q"], old["attacks"]))
                self.assertLess(moved["internal_gaps"], old["internal_gaps"])
                self.assertTrue(takes["reply"]["analysis"]["focus"]["identical_starts"])
                self.assertFalse(takes["reply"]["analysis"]["backing"]["identical_starts"])
                base = midi_performance(out / f"{name}_original.mid")
                accent = midi_performance(out / f"{name}_accent.mid")
                self.assertEqual(sorted(n.velocity for n in base.notes), sorted(n.velocity for n in accent.notes))
                self.assertEqual(takes["accent"]["changed_notes"], 8)
                with self.assertRaisesRegex(ValueError, "Unexpected changes"):
                    verify_edit(base, accent, "1", old["bar"], "onset")

    def test_added_hold_uses_stereo_frames_and_the_original_attack(self):
        # The attack is left-only for 50 ms. The late spike precedes the old release.
        old = array("f", [1, 0] * 1600 + [0, 8] + [0, 0.25] * 3 + [0, 0] * 2)
        new = array("f", [0, 0] * 1601 + [0, 0.5] * 3 + [0, 0] * 2)
        result = extension_levels(old, new, [(0, 1601, 1604)])
        self.assertEqual(result["median_tail_db"], -6.0)
        self.assertEqual(result["median_difference_db"], -12.0)
        silent = extension_levels(old, old, [(0, 1604, 1606)])
        self.assertIsNone(silent["median_tail_db"])
        self.assertIsNone(silent["median_difference_db"])
        with self.assertRaisesRegex(ValueError, "truncated"):
            extension_levels(old, new, [(0, 1601, 1607)])

    def test_rejects_another_part_wrong_edit_or_wrong_window(self):
        name = "fusion_108_guitar_trio"
        base = midi_performance(self.out / (name + "_original.mid"))
        alt = midi_performance(self.out / (name + "_bass.mid"))
        for track, start, kind in [("1", 9, "pitch"), ("2", 9, "gate"), ("2", 1, "bass")]:
            with self.assertRaisesRegex(ValueError, "Unexpected changes"):
                verify_edit(base, alt, track, start, kind)
        with self.assertRaisesRegex(ValueError, "No realized"):
            verify_edit(base, base, "1", 9, "pitch")
        with self.assertRaisesRegex(ValueError, "incomplete return"):
            describe(
                base, ["Clock", "Guitar", "Bass", "Drums"], Return(id=name, first=1, second=14, focus="Guitar")
            )


class BallotTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "study": "test-only",
            "rows": [
                {
                    "id": "fixture",
                    "clips": {"original": {}, "gate": {}},
                    "takes": {
                        "original": {},
                        "gate": {
                            "analysis": {"return": {"silent_q": "1/2"}},
                            "changed_notes": 2,
                            "residual_db": -9,
                        },
                    },
                }
            ],
        }

    def ballot(self, original, **answers):
        return Ballot(
            study="test-only",
            session=uuid4(),
            trials=[
                {
                    "id": "fixture",
                    "kind": "gate",
                    "original_side": original,
                    "played": ["A", "B", "statement"],
                    "answers": answers,
                    "note": "",
                }
            ],
        )

    def test_randomized_sides_separate_ambiguous_and_unanswered(self):
        ballots = [
            self.ballot("A", preference="A", continuity="B", development="tie"),
            self.ballot("B", preference="A", continuity="A", development="unclear"),
            self.ballot("B", preference="B", continuity="tie"),
            self.ballot("A"),
        ]
        summary = preferences(self.report, ballots)
        self.assertEqual(summary["sessions"], 4)
        counts = summary["by_edit"]["gate"]
        self.assertEqual(counts["preference"], {"original": 2, "edit": 1, "skipped": 1})
        self.assertEqual(counts["development"], {"tie": 1, "unclear": 1, "skipped": 2})
        self.assertEqual(
            summary["agreement_with_preference"]["gate"]["continuity"],
            {"same_side": 1, "opposite_sides": 1, "undecided_or_skipped": 2},
        )

    def test_detection_is_separate_and_controls_never_vote(self):
        yes = self.ballot("A", preference="B")
        no = self.ballot("B", preference="B")
        yes.trials[0].difference = "yes"
        no.trials[0].difference = "no"
        with self.assertRaisesRegex(ValueError, "did not ask"):
            preferences(self.report, [yes])
        self.report["protocol"] = 2
        with self.assertRaisesRegex(ValueError, "Missing"):
            preferences(self.report, [yes])
        for form in (yes, no):
            form.trials.append(form.trials[0].model_copy(update={"kind": "same"}))
        result = preferences(self.report, [yes, no])
        self.assertEqual(result["identical_pairs"], {"fixture": {"yes": 1, "no": 1}})
        self.assertEqual(set(result["by_edit"]), {"gate"})
        self.assertEqual(len(result["comparisons"]), 1)
        gate = result["by_edit"]["gate"]
        self.assertEqual(gate["difference"], {"yes": 1, "no": 1})
        self.assertEqual(gate["preference"], {"edit": 1, "original": 1})
        self.assertEqual(gate["preference_if_heard"], {"edit": 1})
        no.trials[1].answers = {}
        no.trials[1].played = ["A", "B"]
        with self.assertRaisesRegex(ValueError, "all three"):
            preferences(self.report, [no])

    def test_rejects_stale_incomplete_and_repeated_responses(self):
        form = self.ballot("B", preference="A")
        with self.assertRaisesRegex(ValueError, "duplicate listening"):
            preferences(self.report, [form, form])
        with self.assertRaisesRegex(ValueError, "Wrong study"):
            preferences(self.report, [form.model_copy(update={"study": "other"})])
        with self.assertRaisesRegex(ValueError, "unknown comparison"):
            preferences(self.report, [form.model_copy(update={"trials": form.trials * 2})])
        form.trials[0].played = ["A"]
        with self.assertRaisesRegex(ValueError, "all three"):
            preferences(self.report, [form])

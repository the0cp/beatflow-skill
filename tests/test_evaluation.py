# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import mido
from pydantic import ValidationError

from beatflow_core import realize_composition
from beatflow_core.audition import audition
from beatflow_core.inspect_midi import midi_performance
from beatflow_core.performance import Selection
from evaluation import keyboard
from evaluation.listening import Form, aggregate
from evaluation.run import HERE, Case, Suite, audio_evidence, evaluate, match_level, midi_evidence, summarize


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.midi = self.folder / "test.mid"
        self.case = Case(
            id="test", style="Piano", brief="Two bars", question="Can you hear the pickup?",
            bpm=120, meter="4/4", bars=2, tracks=1, parts={"Keys": 4},
            windows=[{"track": "Keys", "bars": [2, 2], "expect": "silent"}],
        )

    def write_midi(self, release=1920):
        midi = mido.MidiFile(ticks_per_beat=480)
        meta = midi.add_track("Clock")
        meta.append(mido.MetaMessage("set_tempo", tempo=500000))
        meta.append(mido.Message("program_change", program=4))
        meta.append(mido.MetaMessage("end_of_track", time=3840))
        notes = midi.add_track("Keys")
        notes.append(mido.Message("note_on", note=60, time=1440))
        notes.append(mido.Message("note_off", note=60, time=release-1440))
        midi.save(self.midi)
        return midi

    def test_keyboard_example_preserves_the_right_hand(self):
        song = keyboard.build()
        score = realize_composition(song)
        draft, lighter = self.folder / "draft", self.folder / "lighter"
        for folder in (draft, lighter):
            scope = Selection(voice="right", phrase=f"theme@{folder.name}")
            cues = audition(song, score, scope, 0, folder)
            last = cues["performance"]["events"][-1]
            self.assertEqual((last["pitch"], last["event"]), (58, 18))
            self.assertAlmostEqual(last["clip_s"], 9.286, places=3)
        self.assertEqual((draft / "focus.mid").read_bytes(), (lighter / "focus.mid").read_bytes())
        first, second = [midi_performance(folder / "backing.mid").notes for folder in (draft, lighter)]
        self.assertTrue(any(n.source.channel == 0 for n in first))
        for a, b in zip(first, second, strict=True):
            self.assertEqual((a.source.channel, a.absolute_onset, a.duration, a.pitch),
                             (b.source.channel, b.absolute_onset, b.duration, b.pitch))
            if a.source.channel == 0:
                self.assertLess(b.velocity, a.velocity)
            else:
                self.assertEqual(b.velocity, a.velocity)

    def test_boundary_release_held_note_and_missing_part(self):
        self.write_midi()
        row = evaluate(self.case, self.folder, self.folder)
        self.assertEqual(row["audio"]["status"], "missing")
        self.assertEqual(row["midi"]["status"], "matched")
        self.write_midi(release=2160)
        evidence = midi_evidence(self.midi, self.case)
        self.assertEqual(evidence["status"], "mismatch")
        self.assertEqual(evidence["windows"][0]["held_in"], 1)
        self.assertEqual(evidence["windows"][0]["attacks"], 0)
        midi = self.write_midi()
        midi.tracks[1].name = "Guitar"
        midi.save(self.midi)
        self.assertEqual(midi_evidence(self.midi, self.case)["checks"][-1]["actual"], "unavailable")

    def test_tempo_change_and_overlap(self):
        midi = self.write_midi(release=2400)
        midi.tracks[0].insert(2, mido.MetaMessage("set_tempo", tempo=1000000, time=960))
        midi.tracks[0][-1].time = 2880
        notes = midi.tracks[1]
        notes.insert(2, mido.Message("note_on", note=60, time=480))
        notes[3].time = 480
        notes.append(mido.Message("note_off", note=60, time=480))
        midi.save(self.midi)
        r = midi_evidence(self.midi, self.case)
        self.assertEqual(r["checks"][0]["actual"], [60, 120])
        self.assertFalse(r["checks"][0]["match"])
        self.assertEqual(r["seconds"], 7)
        self.assertEqual(r["windows"][0]["start_s"], 3)
        self.assertEqual(r["overlaps"], [{"track": "Keys", "pitch": 60, "bar": 2, "time_s": 3}])

    def test_kick_requires_a_kick_on_every_beat(self):
        c = Case(id="test", style="House", brief="Four kicks", question="Feel the beat?",
                 bpm=120, meter="4/4", bars=1, parts={"Kit": "drums"},
                 windows=[{"track": "Kit", "bars": [1, 1], "expect": "kick4"}])
        midi = mido.MidiFile(ticks_per_beat=480)
        kit = midi.add_track("Kit")
        for i in range(4):
            kit.append(mido.Message("note_on", channel=9, note=36, time=420 if i else 0))
            kit.append(mido.Message("note_off", channel=9, note=36, time=60))
        kit.append(mido.MetaMessage("end_of_track", time=420))
        midi.save(self.midi)
        self.assertEqual(midi_evidence(self.midi, c)["status"], "matched")
        kit[3].note = kit[4].note = 38
        midi.save(self.midi)
        check = midi_evidence(self.midi, c)["checks"][-1]
        self.assertFalse(check["match"])
        self.assertEqual(check["actual"], 3)

    def test_repeats_exclude_velocity_changes_and_do_not_fail_the_brief(self):
        midi = self.write_midi()
        notes = midi.tracks[1]
        notes.append(mido.Message("note_on", note=60, time=1440))
        notes.append(mido.Message("note_off", note=60, time=480))
        midi.save(self.midi)
        case = self.case.model_copy(update={"windows": []})
        evidence = midi_evidence(self.midi, case)
        self.assertEqual(evidence["status"], "matched")
        self.assertEqual(evidence["literal_repeat"],
                         {"first": 1, "second": 2, "bars": 1, "first_s": 0, "second_s": 2})
        notes[-2].velocity = 55
        midi.save(self.midi)
        self.assertIsNone(midi_evidence(self.midi, case)["literal_repeat"])

    def test_invalid_manifest_and_incomplete_or_broken_files(self):
        with self.assertRaises(ValidationError):
            Case.model_validate({**self.case.model_dump(), "windows": [{"track": "Keys", "bars": [2, 1]}]})
        row = evaluate(self.case, self.folder, self.folder)
        self.assertEqual(row["midi"]["status"], "missing")
        self.assertEqual(summarize([row])["observed_checks"], 0)
        self.midi.write_bytes(b"broken")
        self.assertEqual(evaluate(self.case, self.folder, self.folder)["midi"]["status"], "error")

    def test_cli_reports_failed_checks_and_retains_attempts(self):
        self.write_midi(release=2160)
        manifest = Suite(name="Demo", kind="briefs", folder=".", cases=[self.case])
        spec = self.folder / "suite.json"
        spec.write_text(manifest.model_dump_json(), encoding="utf-8")
        (self.folder / "test.attempt1.json").write_text('{"ok":false,"errors":[{"code":"invalid"}]}')
        (self.folder / "test.report.json").write_text('{"ok":true}')
        run = subprocess.run([sys.executable, HERE / "run.py", spec, "--out", self.folder, "--skip-audio"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads((self.folder / "results.json").read_text(encoding="utf-8"))["suites"][0]
        self.assertEqual(report["summary"]["first_logged_exports"], 0)
        self.assertEqual(report["summary"]["total_logged_attempts"], 2)
        self.assertEqual(report["summary"]["midi_status"], {"mismatch": 1})
        self.assertNotIn("__BEATFLOW_DATA__", (self.folder / "index.html").read_text(encoding="utf-8"))

    def test_published_artifacts_and_prompt_suite(self):
        suite = Suite.model_validate_json((HERE / "examples.json").read_bytes())
        for case in suite.cases:
            with self.subTest(case=case.id):
                row = evaluate(case, HERE / suite.folder, self.folder, skip_audio=True)
                self.assertEqual(row["midi"]["status"], "matched", row["midi"].get("checks"))
                self.assertIn("audio_sha256", row)
        prompts = Suite.model_validate_json((HERE / "prompts.json").read_bytes())
        self.assertEqual(len({c.id for c in prompts.cases}), 12)

    def test_listening_forms_keep_gains_separate_and_reject_stale_audio(self):
        case = {"id": "test", "audio_sha256": "a", "listening": {"gain_db": -2}}
        report = {"suites": [{"manifest_sha256": "b", "cases": [case, {"id": "unrated"}]}]}
        rating = {"id": "test", "gain_db": -2, "audio_sha256": "a", "manifest_sha256": "b"}
        forms = [Form(ratings=[{**rating, "continuity": 4, "note": "0:34 pickup"}]),
                 Form(ratings=[{**rating, "continuity": 3, "style": 5}]),
                 Form(ratings=[{**rating, "gain_db": 0, "style": 2}])]
        result = aggregate(report, forms)
        self.assertEqual(result["unrated"], ["unrated"])
        self.assertEqual(len(result["groups"]), 2)
        self.assertEqual(result["groups"][0]["scores"]["continuity"]["median"], 3.5)
        self.assertEqual(result["groups"][0]["scores"]["style"]["n"], 1)
        self.assertEqual(result["groups"][0]["notes"], ["0:34 pickup"])
        with self.assertRaises(ValidationError):
            Form(ratings=[{**rating, "audio": 6}])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            aggregate(report, [Form(ratings=[rating, rating])])
        with self.assertRaisesRegex(ValueError, "Wrong brief"):
            aggregate(report, [Form(ratings=[{**rating, "audio_sha256": "different"}])])

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional FFmpeg unavailable")
    def test_audio_real_levels_silence_and_matching(self):
        audio = self.midi.with_suffix(".mp3")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
             "-af", "apad=pad_dur=1.5", str(audio)], check=True,
        )
        original = audio.read_bytes()
        row = evaluate(self.case, self.folder, self.folder)
        self.assertEqual(row["audio"]["status"], "measured")
        self.assertEqual(row["audio"]["silence"][0]["position"], "tail")
        self.assertLess(row["audio"]["true_dbtp"], 0)
        self.assertGreater(row["audio"]["centroid_hz"], 0)
        match_level(row, self.folder, self.folder)
        self.assertEqual(audio.read_bytes(), original)
        copy = audio_evidence(self.folder / row["listening"]["url"])
        self.assertAlmostEqual(copy["lufs"], -23, delta=.2)

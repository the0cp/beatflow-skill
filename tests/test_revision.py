# SPDX-License-Identifier: GPL-3.0-only
import io
import json
import tempfile
import unittest
import wave
from collections import Counter
from contextlib import redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest import mock

from beatflow_core import (
    Composition, compare_revisions, diagnose_composition, realize_composition, render_composition, revise,
)
from beatflow_core.cli import main
from beatflow_core.composer import SongBuilder, beat, midi, relative
from beatflow_core.inspect_midi import midi_performance
from beatflow_core.performance import Performance, Selection


def refrain():
    song = SongBuilder("Repeated phrase", intent="Keep the lower voice", bpm=104,
                       tonic="C", mode="major", meter=(6, 8))
    song.track("keys", "Piano")
    song.track("kit", "Kit", percussion=True)
    song.voice("right", "Right hand")
    song.voice("left", "Left hand")
    section = song.section("a", "Head", bars=3, energy=0.5)
    section.phrase("reply", beat(5, 2), beat(7, 2), functions=["foreground"])
    lead = section.segment("line", "Line", track="keys", voice="right", functions=["foreground"],
                           start=beat(3, 2), duration=beat(15, 2))
    for onset, pitch in [(0, 62), (2, 64), (3, 65), (5, 67)]:
        lead.note(onset, 1, midi(pitch))
    lead.end()
    bass = section.segment("bass", "Bass", track="keys", voice="left", functions=["low"],
                           start=0, duration=9)
    bass.note(0, 5, midi(48))
    bass.note(5, 4, midi(43))
    bass.end()
    kit = section.segment("drums", "Drums", track="kit", functions=["pulse"], start=0, duration=9)
    kit.drum(3, beat(1, 2), 36)
    kit.end()
    section.end()
    song.play("first", "a").play("return", "a")
    song.arrange("return", "line", transpose=2, gate=0.5, velocity=0.75)
    song.theme("idea", "Idea", section="a", segment="line", onset=2, duration=4)
    song.theme_use("answer", "idea", section="a", segment="line", occurrence="return", onset=2, duration=4)
    return song.build()


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.song = refrain()
        self.scope = Selection(voice="right", phrase="reply@return")
        self.move = {"segment": "line", "event": 1, "onset": "1/2"}

    def test_only_one_play_and_voice_change_with_exact_phrase_offset(self):
        original = self.song.model_dump_json()
        revised = revise(self.song, self.scope, [self.move])
        self.assertEqual(self.song.model_dump_json(), original)
        saved = Composition.model_validate_json(revised.model_dump_json())
        diff = compare_revisions(self.song, saved)["performance"]["pairs"][0]
        self.assertEqual((diff["removed"]["count"], diff["added"]["count"]), (1, 1))
        old, new = (diff[key]["events"][0] for key in ("removed", "added"))
        self.assertEqual((old["quarter"], new["quarter"]), ("25/2", "12"))
        self.assertEqual((new["voice"], new["occurrence"], new["pitch"]), ("right", "return", 66))
        self.assertEqual((new["duration"], new["velocity"]), ("1/2", old["velocity"]))
        self.assertEqual(saved.themes[0].source.segment_id, "line")
        self.assertEqual(saved.thematic_relations[0].target.segment_id, new["segment"])
        self.assertNotEqual(new["segment"], "line")
        self.assertEqual(len(realize_composition(saved).notes), 14)

    def test_insert_remove_and_change_with_original_indices(self):
        changes = [
            {"op": "insert", "segment": "line", "event": 1, "onset": 0, "duration": "1/2", "pitch": 60},
            {"op": "remove", "segment": "line", "event": 1},
            {"segment": "line", "event": 2, "onset": 1, "pitch": 72, "accent": 1,
             "articulation": "tenuto", "duration": "3/2"},
        ]
        selection = Selection(track="keys", voice="right", bars=(2, 2))
        changed = revise(self.song, selection, changes)
        perf = Performance.from_score(changed, realize_composition(changed))
        self.assertEqual([(n.absolute_onset, n.pitch, n.duration) for n in perf.select(selection)[1]],
                         [(3, 60, Fraction(1, 2)), (4, 72, Fraction(3, 2))])
        self.assertEqual(perf.select(selection)[1][-1].velocity, 100)
        self.assertNotEqual(changed.themes[0].source.segment_id, "line")
        self.assertEqual(changed.thematic_relations[0].target.segment_id, "line")
        kit = revise(changed, Selection(bars=(5, 5), track="kit"),
                     [{"segment": "drums", "event": 0, "velocity": 33}])
        hits = [n.velocity for n in realize_composition(kit).notes if n.event_type == "drum"]
        self.assertEqual(hits, [84, 33])

    def test_shared_expression_during_a_protected_sustain(self):
        self.song.tracks[0].performance = "sustained"
        with self.assertRaisesRegex(ValueError, "Shared MIDI controls"):
            revise(self.song, self.scope, [{"segment": "line", "event": 1, "accent": 1}])
        changed = revise(self.song, self.scope, [{"segment": "line", "event": 1, "pitch": 67}])
        self.assertEqual(compare_revisions(self.song, changed)["performance"]["pairs"][0]["added"]["count"], 1)

    def test_initial_draft_flags_a_shared_key_in_just_one_play(self):
        self.song.tracks[0].channel = 4
        self.song.timeline[1].treatments[0].transpose_semitones = -16
        report = diagnose_composition(self.song)
        self.assertTrue(report.structurally_valid)
        issue, = report.issues
        self.assertEqual((issue.code, issue.severity), ("midi_key_overlap", "warning"))
        self.assertIn("channel 4", issue.message)
        self.assertEqual([(loc.voice_id, loc.occurrence_id) for loc in issue.locations],
                         [("left", "return"), ("right", "return")])
        self.assertEqual(issue.evidence["held"]["pitch"], 48)
        self.assertEqual(issue.evidence["attack"]["event"], 1)
        self.assertEqual(issue.evidence["attack"]["bar"], 5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "repeat.mid"
            render_composition(self.song, path)
            held, new = next(midi_performance(path).key_overlaps())
            self.assertEqual((held.pitch, new.pitch, new.source.channel), (48, 48, 4))
        edited = revise(self.song, self.scope, [{"segment": "line", "event": 1, "pitch": 65}])
        self.assertEqual(compare_revisions(self.song, edited)["counts"]["resolved"], 1)

    def test_key_shared_by_two_voices_and_follow_up_revision(self):
        with self.assertRaisesRegex(ValueError, "overlapping MIDI key"):
            revise(self.song, self.scope, [{"segment": "line", "event": 1, "pitch": 46}])
        self.song.timeline[0].id = "line_rev1"
        first = revise(self.song, self.scope, [self.move])
        variant = first.thematic_relations[0].target.segment_id
        self.assertEqual(variant, "line_rev2")
        second = revise(first, self.scope, [{"segment": variant, "event": 1, "pitch": 67}])
        self.assertEqual(len(second.sections[0].segments), len(first.sections[0].segments))
        self.assertEqual(second.themes[0].source.segment_id, "line")
        self.assertEqual(compare_revisions(first, second)["performance"]["pairs"][0]["added"]["count"], 1)

    def test_invalid_or_ambiguous_edits_are_rejected(self):
        for scope in (Selection(track="keys"), Selection(bars=(2, 2)), Selection(phrase="reply", voice="right"),
                      Selection(phrase="missing", track="keys"), Selection(voice="left", phrase="reply@return"),
                      Selection(track="kit", voice="right", bars=(5, 5)), Selection(track="keys", bars=(1, 7)),
                      Selection(track="keys", bars=(1, 6)), Selection(phrase="reply@first", bars=(2, 2), track="keys")):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                revise(self.song, scope, [self.move])
        for patch in ({"event": 0}, {"event": 8}, {"occurrence": "first"}, {"onset": "1/0"},
                      {"onset": 1.1}, {"onset": "1/7"}, {"onset": 1}, {"onset": -1},
                      {"onset": "13/4"}, {"onset": 2}, {"pitch": 140}, {"velocity": 86},
                      {"op": "remove"}, {"unknown": 1}, {"duration": 0}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                revise(self.song, self.scope, [{**self.move, **patch}])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            revise(self.song, self.scope, [self.move, self.move])

    def test_rejects_changes_to_held_notes_and_indirect_pitch_dependencies(self):
        song = SongBuilder("Boundary", intent="Keep pickups", bpm=91, tonic="C", mode="major")
        song.track("solo", "Solo")
        part = song.section("part", "A", bars=3, energy=0.6)
        line = part.segment("melody", "Line", track="solo", functions=["foreground"], start=0, duration=12)
        line.note(3, 2, midi(60))
        line.note(5, 1, midi(62))
        line.note(7, 2, relative(2))
        line.end()
        part.end()
        song.play("only", "part")
        original = song.build()
        scope = Selection(track="solo", bars=(2, 2))
        for i in (0, 2):
            with self.assertRaisesRegex(ValueError, "boundary"):
                revise(original, scope, [{"segment": "melody", "event": i, "pitch": 63}])
        for patch in ({"pitch": 63}, {"onset": 4}, {"duration": 4}):
            with self.assertRaisesRegex(ValueError, "protected"):
                revise(original, scope, [{"segment": "melody", "event": 1, **patch}])

    def test_exact_phrase_with_chord_is_one_authored_edit(self):
        song = SongBuilder("Chords", intent="Move the answer", bpm=89, tonic="D", mode="minor")
        song.track("rhodes", "Rhodes")
        part = song.section("main", "Main", bars=2, energy=0.5)
        part.chord_bar(1, "Dm9")
        part.chord_bar(2, "Gm9")
        part.phrase("turn", beat(5, 2), 4)
        keys = part.segment("chords", "Keys", track="rhodes", functions=["harmony"], start=0, duration=8)
        keys.chord(1, 2, notes=3)
        keys.chord(4, 2, notes=4)
        keys.end()
        part.end()
        song.play("once", "main")
        before = song.build()
        scope = Selection(track="rhodes", phrase="turn", events=True)
        report = Performance.from_score(before, realize_composition(before)).select(scope)[0]
        self.assertEqual(report["events"][0]["offset_q"], "-3/2")
        self.assertFalse(report["events"][0]["contained"])
        self.assertEqual(report["rhythm"]["held_into_bars"], [])
        after = revise(before, scope, [{"segment": "chords", "event": 1, "onset": "7/4"}])
        self.assertEqual(compare_revisions(before, after)["performance"]["pairs"][0]["added"]["count"], 4)
        self.assertEqual(len(after.sections[0].segments), 1)
        with self.assertRaisesRegex(ValueError, "chord"):
            revise(before, scope, [{"segment": "chords", "event": 1, "pitch": 55}])

    def test_audition_splits_shared_keyboard_and_locates_played_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / "song.json", Path(tmp) / "clips"
            source.write_text(self.song.model_dump_json(), encoding="utf-8")
            args = ["audition", str(source), "--voice", "right", "--phrase", "reply@return", "--out", str(out)]
            with redirect_stdout(io.StringIO()) as log:
                self.assertEqual(main(args), 0, log.getvalue())
            self.assertFalse(json.loads(log.getvalue())["audio"])
            self.assertEqual({p.name for p in out.iterdir()}, {"focus.mid", "mix.mid", "backing.mid", "cues.json"})
            cues = json.loads((out / "cues.json").read_bytes())
            self.assertEqual(cues["selection_q"], ["23/2", "15"])
            self.assertEqual(cues["excerpt_q"], ["17/2", "18"])
            notes = cues["performance"]["events"]
            self.assertEqual([n["event"] for n in notes], [1, 2])
            self.assertEqual([n["pitch"] for n in notes], [66, 67])
            self.assertAlmostEqual(notes[0]["song_s"], 7.2115375, places=5)
            self.assertAlmostEqual(notes[0]["clip_s"], 2.307692)
            self.assertAlmostEqual(notes[0]["clip_end_s"], 2.5961535, places=5)
            clips = [midi_performance(out / f"{name}.mid") for name in ("mix", "focus", "backing")]
            self.assertEqual({clip.length for clip in clips}, {Fraction(19, 2)})
            mix, focus, backing = [
                Counter((n.source.channel, n.pitch, n.absolute_onset, n.duration, n.velocity) for n in clip.notes)
                for clip in clips
            ]
            self.assertEqual(focus + backing, mix)
            self.assertEqual([key[1] for key in focus], [64, 66, 67, 69])
            self.assertIn(36, [key[1] for key in backing])
            self.assertIn(48, [key[1] for key in backing])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(args), 2)
            self.assertEqual(source.read_text(encoding="utf-8"), self.song.model_dump_json())

    def test_audition_held_entry_cues_and_bad_selections(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / "source.json", Path(tmp) / "take"
            source.write_text(self.song.model_dump_json(), encoding="utf-8")
            args = ["audition", str(source), "--out", str(out)]
            for opts in ([], ["--voice", "right", "--phrase", "reply"], ["--voice", "left", "--context", "-1"],
                         ["--track", "kit", "--bars", "1:1"], ["--track", "keys", "--bars", "5:7"],
                         ["--track", "keys", "--synth-gain", "nan"], ["--track", "keys", "--synth-gain", "0"],
                         ["--track", "kit", "--soundfont", str(Path(tmp) / "missing.sf2")]):
                with self.subTest(opts=opts), redirect_stdout(io.StringIO()) as log:
                    self.assertEqual(main(args + opts), 2)
                    self.assertFalse(json.loads(log.getvalue())["ok"])
                    self.assertFalse(out.exists())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(args + ["--voice", "left", "--context", "0", "--bars", "2:2"]), 0)
            cues = json.loads((out / "cues.json").read_bytes())
            held, crossing = cues["performance"]["events"]
            self.assertEqual((held["song_s"], held["clip_s"], held["contained"]), (0, 0, False))
            self.assertEqual((crossing["clip_s"], crossing["clip_end_s"]), (1.153846, 1.730769))
            self.assertFalse(crossing["contained"])
            focus = midi_performance(out / "focus.mid")
            self.assertEqual([(n.absolute_onset, n.duration) for n in focus.notes], [(0, 2), (2, 1)])

    def test_audition_checks_vlc_output_before_marking_a_take_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, bank = Path(tmp) / "source.json", Path(tmp) / "bank.sf2"
            source.write_text(self.song.model_dump_json(), encoding="utf-8")
            bank.touch()
            args = ["audition", str(source), "--voice", "right", "--soundfont", str(bank), "--synth-gain", "0.125"]

            def vlc(command, *, cwd, **kwargs):
                self.assertIn("--synth-gain=0.125", command)
                if sample is None:
                    return
                with wave.open(str(Path(cwd) / "take.wav"), "wb") as wav:
                    wav.setparams((2, 2, 44100, 0, "NONE", ""))
                    wav.writeframes(sample.to_bytes(2, "little", signed=True) * 2 * frames)

            for sample, problem in [(None, "No usable WAV"), (0, "silence"), (-32768, "full scale"),
                                    (32767, "full scale"), (1, "before the end"), (42, None)]:
                out = Path(tmp) / str(sample)
                frames = 1 if sample == 1 else 44100 * 12
                with self.subTest(sample=sample), redirect_stdout(io.StringIO()) as log:
                    with mock.patch("beatflow_core.audition.subprocess.run", side_effect=vlc):
                        result = main(args + ["--out", str(out)])
                    if problem:
                        self.assertEqual(result, 2)
                        self.assertIn(problem, json.loads(log.getvalue())["error"])
                        self.assertFalse((out / "cues.json").exists())
                        self.assertFalse((out / "mix.wav").exists())
                        continue
                    self.assertEqual(result, 0, log.getvalue())
                    self.assertEqual({p.stem for p in out.glob("*.wav")}, {"mix", "focus", "backing"})
                    self.assertEqual(json.loads((out / "cues.json").read_bytes())["synth_gain"], 0.125)

    def test_cli_clips_keep_context_other_parts_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, edits, out = root / "base.json", root / "patch.json", root / "take"
            source.write_text(self.song.model_dump_json(), encoding="utf-8")
            edits.write_text(json.dumps([self.move]), encoding="utf-8")
            options = ["--voice", "right", "--phrase", "reply@return"]
            args = ["revise", str(source), str(edits), *options, "--out", str(out)]

            def invoke(argv, expected=0):
                buffer = io.StringIO()
                with redirect_stdout(buffer):
                    self.assertEqual(main(argv), expected, buffer.getvalue())
                return json.loads(buffer.getvalue())

            event = invoke(["inspect", str(source), *options, "--events"])["performance"]["events"][0]
            self.assertEqual((event["segment"], event["event"], event["occurrence"]), ("line", 1, "return"))
            self.assertEqual((event["offset_q"], event["contained"]), ("1", True))
            report = invoke(args)
            self.assertEqual(report["excerpt_q"], ["17/2", "18"])
            self.assertEqual(report["selection_q"], ["23/2", "15"])
            self.assertEqual(report["protected_notes_changed"], 0)
            self.assertEqual(report["protected_notes"], 12)
            preview = midi_performance(out / "after.clip.mid")
            self.assertEqual(preview.length, Fraction(19, 2))
            self.assertIn((0, 43, Fraction(1, 2)), [(n.absolute_onset, n.pitch, n.duration) for n in preview.notes])
            self.assertIn(36, [n.pitch for n in preview.notes])
            self.assertEqual(len(midi_performance(out / "before.clip.mid").notes), len(preview.notes))
            result = out / "revised.json"
            compare = invoke(["compare", str(source), str(result), "--revision", *options])
            self.assertEqual(compare["performance"]["pairs"][0]["added"]["count"], 1)
            render_composition(Composition.model_validate_json(result.read_bytes()), root / "again.mid")
            self.assertEqual((root / "again.mid").read_bytes(), (out / "revised.mid").read_bytes())
            saved = result.read_bytes()
            self.assertFalse(invoke(["revise", str(result), *args[2:]], 2)["ok"])
            self.assertFalse(invoke([*args, "--context", "-1"], 2)["ok"])
            edits.write_text(json.dumps([{**self.move, "onset": 2}]), encoding="utf-8")
            error = invoke(args, 2)
            self.assertEqual(error["errors"][0]["code"], "monophonic_overlap")
            edits.write_text(json.dumps([self.move]), encoding="utf-8")
            self.assertEqual(saved, result.read_bytes())
            self.assertEqual(source.read_text(encoding="utf-8"), self.song.model_dump_json())
            invoke([*args, "--context", "0"])
            clip = midi_performance(out / "after.clip.mid")
            self.assertEqual(clip.length, Fraction(7, 2))
            self.assertTrue(all(n.absolute_end <= clip.length for n in clip.notes))

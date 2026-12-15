# SPDX-License-Identifier: GPL-3.0-only

import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, MidiTrack

from beatflow_core.cli import main
from beatflow_core.composer import SongBuilder, beat, chord, midi, next_chord
from beatflow_core.composition_compiler import realize_composition
from beatflow_core.composition_diagnostics import compare_compositions, compare_revisions, diagnose_composition
from beatflow_core.inspect_midi import midi_performance
from beatflow_core.performance import Selection
from beatflow_core.renderer import render_composition


def offset_song():
    song = SongBuilder("Offset", intent="Late entrance", bpm=100, tonic="C", mode="major")
    song.track("lead", "Piano", low=55, center=65, high=80, volume=0.8)
    song.track("keys", "Keys", low=48, center=63, high=78)
    song.track("kit", "Kit", percussion=True)
    section = song.section("a", "A", bars=3, energy=0.5)
    for bar, symbol in enumerate(["C", "F", "G"], 1):
        section.chord_bar(bar, symbol)
    timing = dict(start=beat(4), duration=beat(8))
    line = section.segment("line", "Line", track="lead", functions=["foreground", "support"], **timing)
    line.note(beat(0), beat(1), chord(1))
    line.note(beat(1), beat(1), next_chord(3))
    line.note(beat(4), beat(2), chord(1))
    line.end()
    keys = section.segment("pad", "Pad", track="keys", functions=["harmony"], **timing)
    keys.chord(beat(0), beat(3), notes=3, omit_root=False, top_target=chord(3))
    keys.end()
    kit = section.segment("drums", "Drums", track="kit", functions=["pulse"], **timing)
    kit.drum(beat(1, 2), beat(1, 4), 36)
    kit.end()
    section.phrase("p", 0, 12, functions=["foreground", "support"], attention="foreground")
    section.phrase_stage("s", "p", 4, 3, min_connected_ratio=1, entry_anchor="bar_downbeat")
    section.phrase_stage("stab", "p", 4, 3, functions=["harmony"], max_attacks=1)
    section.arrival("a_end", "p", 8, closure="closed", min_hold=2, harmonic_stability="resolved")
    section.end()
    for name in ["once", "twice", "muted"]:
        song.play(name, "a")
    song.arrange("twice", "line", gate=0.5)
    song.arrange("muted", "line", enabled=False)
    return song.build()


def pickup_song():
    song = SongBuilder("Pickup", intent="Let the bass answer", meter=(6, 8),
                       bpm=122, tonic="C", mode="major")
    song.track("piano", "Piano")
    song.track("bass", "Bass", low=30, center=40, high=55)
    song.voice("right", "Right hand")
    for i in range(2):
        section = song.section(f"part{i}", "Verse", bars=2, energy=0.5)
        section.chord_bar(1, "C")
        section.chord_bar(2, "Am")
        functions = ["foreground"]
        line = section.segment(f"line{i}", "Right hand", track="piano", functions=functions,
                               voice="right", start=beat(5, 2), duration=beat(7, 2))
        line.note(0, beat(1, 2), midi(67))
        line.note(beat(1, 2), beat(1, 2), midi(69))
        line.note(beat(1), beat(3, 2), midi(72))
        line.end()
        bass = section.segment(f"echo{i}", "Answer", track="bass", start=5, duration=1, functions=["low"])
        bass.note(0, beat(1, 2), midi(45))
        bass.end()
        section.phrase(f"p{i}", 0, 6, attention="foreground")
        section.phrase_stage(f"stage{i}", f"p{i}", 2, 3, functions=functions,
                             metric_role="pickup", entry_anchor="division", min_connected_ratio=1)
        section.arrival(f"arrival{i}", f"p{i}", song.at(2, 2), functions=functions,
                        min_hold=beat(1, 2), closure="elided", harmonic_stability="resolved")
        section.end()
        song.play(f"play{i}", f"part{i}")
    return song.build()


class PhraseTests(unittest.TestCase):
    def test_rhythm_follows_attacks_even_when_the_line_never_releases_early(self):
        song = SongBuilder("Dance", intent="Keep the repeated rhythm", bpm=112, tonic="C", mode="major")
        song.track("solo", "Piano")
        song.track("kit", "Kit", percussion=True)
        section = song.section("a", "A", bars=3, energy=0.6)
        lead = section.segment("line", "Line", track="solo", functions=["foreground"], start=0, duration=12)
        kit = section.segment("drums", "Kit", track="kit", functions=["pulse"], start=0, duration=12)
        for i in range(3):
            section.chord_bar(i + 1, "C")
            for key in (36, 42):
                kit.drum(i * 4, beat(1, 4), key)
        for i in range(2):
            for offset, duration, pitch in [(0, 1, 67), (1, 6, 69), (7, 1, 71), (8, 4, 72), (12, 4, 74)]:
                lead.note(4 * i + Fraction(offset, 4), beat(duration, 4), midi(pitch - i))
        kit.drum(1, beat(1, 4), 38)
        kit.drum(1, beat(1, 4), 42)
        lead.note(0, beat(1, 4), midi(62))
        lead.end()
        kit.end()
        section.end()
        song.play("take", "a")
        source = song.build()
        self.assertEqual(diagnose_composition(source).warnings, 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dance.mid"
            render_composition(source, path)
            performance = midi_performance(path)
        self.assertNotIn("rhythm", performance.select(Selection())[0])
        summary, _ = performance.select(Selection(track="1", window_bars=1))
        first = summary["windows"][0]
        self.assertIsNone(first["longest_internal_gap"])
        self.assertEqual(first["fast_run_end"]["quarter"], "1/4")
        rhythm = summary["rhythm"]
        self.assertNotIn("transitions", rhythm)
        self.assertEqual(rhythm["downbeat_bars"], [1, 2])
        self.assertEqual(rhythm["other_tracks_on_downbeats"], {"2": 2})
        self.assertEqual(rhythm["same_rhythm_as_previous_bar"], [2])
        self.assertEqual(rhythm["held_into_bars"], [])
        span = rhythm["longest_onset_interval"]
        self.assertEqual((span["previous_quarters"], span["quarters"], span["next_quarters"]),
                         ("1/4", "3/2", "1/4"))
        self.assertEqual([span[key]["pitch"] for key in ("before", "after")], [69, 71])
        self.assertEqual(span["intervening_attacks"], {"2": 1})
        links = performance.select(Selection(track="1", events=True))[0]["rhythm"]["transitions"]
        self.assertIsNone(links[0]["semitones"])
        self.assertIsNone(links[0]["velocity_delta"])
        self.assertEqual((links[1]["spacing_q"], links[1]["gap_q"], links[1]["in_gap"]), ("3/2", "0", []))
        self.assertEqual(links[4]["together"], ["2"])
        empty, _ = performance.select(Selection(track="1", bars=(3, 3)))
        self.assertIsNone(empty["rhythm"]["longest_onset_interval"])

    def test_offset_harmony_treatments_and_drum_round_trip(self):
        song = offset_song()
        score = realize_composition(song)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "performance.mid"
            render_composition(song, path)
            tracks = MidiFile(path).tracks
        events = []
        for track in tracks[1:]:
            tick = 0
            attacks = []
            for message in track:
                tick += message.time
                if message.type in ("note_on", "note_off"):
                    attacks.append((Fraction(tick, song.ppq), message.note, message.velocity))
            events.append(attacks)
        self.assertEqual([n[0] for n in events[0]], [4, 5, 5, 6, 8, 10, 16, 16.5, 17, 17.5, 20, 21])
        self.assertEqual([n[1] % 12 for n in events[0][::2]], [5, 11, 7] * 2)
        lead = [note for note in score.notes if note.source.track_id == "lead"]
        self.assertEqual(events[0][0][2], lead[0].velocity)
        self.assertEqual({p % 12 for t, p, _ in events[1] if t == 4}, {5, 9, 0})
        self.assertEqual(max(p for t, p, _ in events[1] if t == 4) % 12, 9)
        self.assertEqual([n[0] for n in events[2][::2]], [4.5, 16.5, 28.5])
        self.assertEqual(lead[3].local_onset, 4)
        self.assertEqual(realize_composition(song), score)

    def test_plays_keep_separate_attack_counts_holds_and_issue_locations(self):
        song = offset_song()
        report = diagnose_composition(song)
        metrics = report.metrics["contracts"]
        self.assertEqual([v["hold_beats"] for v in metrics["arrivals"].values()], [2, 1, 0])
        stage = metrics["phrase_stages"]["stab@once"]
        self.assertEqual((stage["attacks"], stage["notes"], stage["polyphonic_attacks"]), (1, 3, 1))
        self.assertEqual(metrics["phrase_stages"]["s@twice"]["connected_ratio"], 0)
        self.assertEqual(metrics["performance"][0]["next_attack"]["occurrence"], "twice")
        self.assertIsNone(metrics["performance"][2]["last_attack"])
        findings = [(i.code, i.locations[0].occurrence_id) for i in report.issues]
        self.assertIn(("phrase_stage_connection_miss", "twice"), findings)
        self.assertIn(("arrival_hold_too_short", "muted"), findings)
        self.assertNotIn(("arrival_hold_too_short", "once"), findings)
        self.assertFalse(any(code == "phrase_stage_attack_budget_miss" for code, _ in findings))
        fixed = song.model_copy(deep=True)
        fixed.timeline[1].treatments.clear()
        revision = compare_revisions(song, fixed)
        self.assertEqual({v["occurrence_id"] for v in revision["resolved"]}, {"twice"})
        self.assertEqual({v["occurrence_id"] for v in revision["persistent"]}, {"muted"})

    def test_weak_pickup_sustain_bass_reply_and_next_occurrence(self):
        report = diagnose_composition(pickup_song())
        self.assertEqual(report.warnings, 0)
        metrics = report.metrics["contracts"]
        first, second = metrics["performance"]
        self.assertEqual(first["last_attack"]["tactus"], "4/3")
        self.assertEqual(first["release"]["quarter"], "5")
        self.assertEqual(first["gap_quarters"], "7/2")
        self.assertEqual(first["possible_replies"][0]["track"], "bass")
        self.assertEqual(first["next_attack"]["bar"], 3)
        self.assertTrue(second["same_final_offset"])
        self.assertEqual(second["previous_attack"]["voice"], "right")
        self.assertEqual(metrics["arrivals"]["arrival0"]["hold_beats"], 0.5)
        self.assertEqual(metrics["phrase_stages"]["stage0"]["off_tactus_bridge_ratio"], 0.5)

    def test_stage_and_arrival_checks_require_specific_intent(self):
        song = pickup_song()
        s = song.sections[0]
        stage = s.phrase_stages[0]
        stage.entry_anchor = "bar_downbeat"
        stage.max_off_tactus_bridge_ratio = 0.25
        stage.min_tactus_attack_ratio = 0.75
        stage.max_gesture_beats = beat(1)
        arrival = s.arrivals[0]
        arrival.min_hold = None
        arrival.closure = "closed"
        arrival.onset = beat(11, 2)
        codes = {issue.code for issue in diagnose_composition(song).issues}
        self.assertEqual(codes, {"arrival_missing", "phrase_stage_entry_anchor_miss",
                                 "phrase_stage_gesture_too_long", "phrase_stage_tactus_ratio_miss",
                                 "phrase_stage_bridge_ratio_miss"})
        arrival.onset = beat(9, 2)
        song.timeline[0].treatments = [dict(segment_id="line0", transpose_semitones=1)]
        report = diagnose_composition(song)
        self.assertIn("arrival_harmonic_stability_miss", {i.code for i in report.issues})

    def test_realized_overlap_and_silence_include_gate_tail_from_previous_play(self):
        song = pickup_song()
        song.timeline[0].treatments = [dict(segment_id="line0", gate_scale=2)]
        song.sections[1].silences = [dict(id="early", onset=beat(0), duration=beat(1), functions=["foreground"])]
        song.interactions = [dict(id="match", section_id="part0", source="foreground", target="low",
                                  minimum_overlap=1)]
        report = diagnose_composition(song)
        self.assertEqual([i.code for i in report.issues], ["declared_silence_occupied"])
        self.assertEqual(report.issues[0].evidence["violations"][0]["occurrence"], "play0")
        song.timeline[0].treatments.clear()
        self.assertEqual([i.code for i in diagnose_composition(song).issues], ["interaction_overlap_miss"])

    def test_unchanged_phrase_declarations_can_sound_different(self):
        before = pickup_song()
        after = before.model_copy(deep=True)
        after.timeline[1].treatments = [dict(segment_id="line1", velocity_scale=0.5, gate_scale=0.333)]
        comparison = compare_compositions([before, after], Selection(bars=(3, 3), voice="right"))
        self.assertEqual(comparison["pairs"][0]["dimension_similarity"]["phrasing"], 1)
        pair = comparison["performance"]["pairs"][0]
        self.assertEqual(pair["added"]["count"], 1)
        change = pair["added"]["events"][0]
        self.assertEqual((change["bar"], change["voice"], change["duration"]), (3, "right", "1/6"))
        self.assertLess(change["velocity"], pair["removed"]["events"][0]["velocity"])
        self.assertIn("events[0]", change["path"])
        self.assertIsNone(comparison["quality_score"])

    def test_cli_local_midi_and_composition_selections(self):
        song = pickup_song()
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            out = tmp / "report.json"
            source = tmp / "song.json"
            source.write_text(song.model_dump_json(), encoding="utf-8")

            def invoke(*args, status=0):
                self.assertEqual(main([*map(str, args), "--output", str(out)]), status)
                return json.loads(out.read_text(encoding="utf-8"))

            a, b = tmp / "a.mid", tmp / "b.mid"
            render_composition(song, a)
            song.timeline[0].treatments = [dict(segment_id="line0", transpose_semitones=1)]
            render_composition(song, b)
            opts = ["--bars", "1:2", "--window-bars", "1", "--pitch-range", "67:80", "--events"]
            score = invoke("inspect", source, "--voice", "right", *opts)["performance"]
            midi_report = invoke("inspect", a, "--track", 1, *opts)["performance"]
            self.assertEqual(score["notes"], 3)
            self.assertEqual(midi_report["tactus_quarters"], "3/2")
            self.assertEqual(score["rhythm"]["downbeat_bars"], [2])
            self.assertEqual(midi_report["rhythm"]["downbeat_bars"], [2])
            links = score["rhythm"]["transitions"]
            self.assertEqual(links, midi_report["rhythm"]["transitions"])
            self.assertEqual([t["semitones"] for t in links], [2, 3])
            self.assertEqual([t["offset_q"] for t in links], ["3", "7/2"])
            self.assertEqual(midi_report["windows"][1]["next_attack"]["bar"], 3)
            self.assertEqual(midi_report["windows"][0]["last_attack"]["quarter"], "5/2")
            pair = invoke("compare", a, b, "--track", 1, *opts)["performance"]["pairs"][0]
            self.assertEqual(pair["removed"]["count"], 3)
            self.assertEqual([n["pitch"] for n in pair["added"]["events"]], [68, 70, 73])
            for args in [("inspect", a, "--bars", "2:1"), ("inspect", a, "--pitch-range", "60:128"),
                         ("inspect", a, "--window-bars", 0), ("inspect", a, "--voice", "right"),
                         ("compare", a, source), ("compare", a, b, "--revision")]:
                self.assertFalse(invoke(*args, status=2)["ok"])

    def test_midi_overlapping_keys_and_running_meter(self):
        midi = MidiFile(ticks_per_beat=480)
        track = MidiTrack()
        midi.tracks.append(track)
        track.append(Message("note_on", note=70, velocity=97, time=0))
        track.append(Message("note_on", note=70, velocity=57, time=120))
        track.append(Message("note_on", note=70, velocity=0, time=360))
        track.append(Message("note_off", note=70, time=120))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tied.mid"
            midi.save(path)
            result = midi_performance(path).select(Selection(events=True))[0]
            self.assertEqual([n["duration"] for n in result["events"]], ["1", "1"])
            self.assertEqual(result["windows"][0]["longest_fast_run"], 2)
            track.append(MetaMessage("time_signature", numerator=3, denominator=4, time=480))
            midi.save(path)
            with self.assertRaisesRegex(ValueError, "constant meter"):
                midi_performance(path)

    def test_transitions_count_held_keys_and_distinguish_replies_from_shared_attacks(self):
        midi = MidiFile(ticks_per_beat=480)
        lead, bass = MidiTrack(), MidiTrack()
        midi.tracks.extend([lead, bass])
        # The pickup holds over two short notes. Its release starts the real gap.
        for delay, pitch, velocity in [(1440, 60, 72), (480, 64, 80), (120, 64, 0), (120, 65, 67),
                                       (120, 65, 0), (120, 60, 0), (480, 67, 81), (480, 67, 0)]:
            lead.append(Message("note_on", note=pitch, velocity=velocity, time=delay))
        for delay in (2400, 360):
            bass.append(Message("note_on", note=40, velocity=75, time=delay))
            bass.append(Message("note_off", note=40, time=120))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "held.mid"
            midi.save(path)
            performance = midi_performance(path)
        scope = Selection(track="0", bars=(2, 2), events=True)
        entry, mid, last = performance.select(scope)[0]["rhythm"]["transitions"]
        self.assertEqual((entry["offset_q"], entry["spacing_q"], entry["gap_q"]), ("0", None, "-1"))
        self.assertIsNone(entry["semitones"])
        self.assertEqual((mid["gap_q"], mid["velocity_delta"], mid["in_gap"]), ("-1/2", -13, []))
        self.assertEqual(last, {"offset_q": "2", "spacing_q": "3/2", "gap_q": "1", "semitones": 2,
                                "velocity_delta": 14, "in_gap": ["1"], "together": ["1"]})

    def test_shared_keys_track_top_line_and_manual_correction(self):
        midi = MidiFile(ticks_per_beat=480)
        track = MidiTrack()
        midi.tracks.append(track)
        for shift, pitches in [(0, [60, 72, 79]), (120, [67, 77]), (1320, [76])]:
            for i, pitch in enumerate(pitches):
                track.append(Message("note_on", note=pitch, velocity=82, time=shift if i == 0 else 0))
            for i, pitch in enumerate(pitches):
                track.append(Message("note_off", note=pitch, time=240 if i == 0 else 0))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "piano.mid"
            midi.save(path)
            performance = midi_performance(path)
        top, _ = performance.select(Selection(top=True, events=True))
        self.assertEqual([n["pitch"] for n in top["events"]], [79, 77, 76])
        corrected, _ = performance.select(Selection(top=True, events=True, exclude=("tracks[0][2]",)))
        self.assertEqual([n["pitch"] for n in corrected["events"]], [72, 77, 76])
        gap = corrected["windows"][0]["longest_internal_gap"]
        self.assertEqual(gap["quarters"], "11/4")
        self.assertEqual([gap["before"]["pitch"], gap["after"]["pitch"]], [77, 76])

    def test_local_change_includes_held_note_and_excludes_unrelated_attacks(self):
        before = pickup_song()
        before.timeline[0].treatments = [dict(segment_id="line0", gate_scale=1.25)]
        after = before.model_copy(deep=True)
        after.timeline[0].treatments = [dict(segment_id="line0", gate_scale=0.5)]
        selection = Selection(bars=(2, 2), voice="right")
        result = compare_compositions([before, after], selection)["performance"]
        left = result["candidates"][0]
        self.assertEqual(left["notes"], 3)
        self.assertEqual(left["windows"][0]["held_in"], 1)
        self.assertEqual(left["rhythm"]["held_into_bars"], [2])
        self.assertEqual(result["candidates"][1]["rhythm"]["held_into_bars"], [])
        self.assertEqual(left["windows"][0]["attacks"], 2)
        self.assertEqual(result["pairs"][0]["removed"]["count"], 3)
        self.assertEqual(result["pairs"][0]["added"]["count"], 2)

    def test_absent_roles_and_free_silence_do_not_create_style_warnings(self):
        song = pickup_song()
        for section in song.sections:
            section.phrases.clear()
            section.arrivals.clear()
            section.phrase_stages.clear()
        report = diagnose_composition(song)
        windows = report.metrics["contracts"]["performance"]
        self.assertEqual(report.warnings, 0)
        self.assertEqual(windows[0]["basis"], "section_window")
        self.assertTrue(windows[1]["same_final_tactus"])
        with self.assertRaisesRegex(ValueError, "Unknown voice"):
            compare_compositions([song, song], Selection(voice="typo"))

# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo

from beatflow_core.audition import create_audition_pack
from beatflow_core.inspect_midi import inspect_midi
from beatflow_core.midi_profile import benchmark_midi, profile_midi, profile_midis


def _musical_track(
    name: str,
    events: list[tuple[int, int, int, int, int]],
    *,
    program: int | None = None,
) -> MidiTrack:
    track = MidiTrack([MetaMessage("track_name", name=name, time=0)])
    if program is not None:
        track.append(Message("program_change", program=program, channel=events[0][4], time=0))
    messages: list[tuple[int, int, Message]] = []
    for start, duration, pitch, velocity, channel in events:
        messages.append(
            (
                start,
                1,
                Message("note_on", note=pitch, velocity=velocity, channel=channel),
            )
        )
        messages.append(
            (
                start + duration,
                0,
                Message("note_off", note=pitch, velocity=0, channel=channel),
            )
        )
    absolute = 0
    for tick, _, message in sorted(messages, key=lambda item: (item[0], item[1])):
        track.append(message.copy(time=tick - absolute))
        absolute = tick
    track.append(MetaMessage("end_of_track", time=0))
    return track


def write_fixture(path: Path) -> None:
    midi = MidiFile(type=1, ticks_per_beat=480)
    midi.tracks.append(
        MidiTrack(
            [
                MetaMessage("track_name", name="Fixture", time=0),
                MetaMessage("copyright", text="Test fixture", time=0),
                MetaMessage("set_tempo", tempo=bpm2tempo(100), time=0),
                MetaMessage(
                    "time_signature",
                    numerator=4,
                    denominator=4,
                    time=0,
                ),
                MetaMessage("end_of_track", time=3840),
            ]
        )
    )
    midi.tracks.append(
        _musical_track(
            "Lead",
            [
                (0, 360, 67, 88, 0),
                (480, 240, 67, 84, 0),
                (720, 240, 72, 86, 0),
                (960, 480, 69, 82, 0),
                (1920, 360, 67, 88, 0),
                (2400, 240, 70, 84, 0),
                (2640, 240, 72, 86, 0),
                (2880, 720, 74, 90, 0),
            ],
            program=65,
        )
    )
    midi.tracks.append(
        _musical_track(
            "Bass",
            [
                (index * 480, 420, 40 + index % 3, 78, 1)
                for index in range(8)
            ],
            program=33,
        )
    )
    midi.tracks.append(
        _musical_track(
            "Drums",
            [
                (index * 240, 60, 42 if index % 2 else 36, 72, 9)
                for index in range(16)
            ],
        )
    )
    midi.save(path)


class MidiEvaluationTests(unittest.TestCase):
    def test_profile_infers_roles_and_describes_foreground(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "fixture.mid"
            write_fixture(source)
            profile = profile_midi(source)
        self.assertTrue(profile["quality_gate"]["arrangement_reference_usable"])
        self.assertEqual(profile["suggested_tracks"]["foreground"], 1)
        self.assertEqual(profile["suggested_tracks"]["bass"], 2)
        self.assertEqual(profile["suggested_tracks"]["drums"], 3)
        lead = profile["tracks"][1]
        self.assertEqual(lead["attacks"], 8)
        self.assertEqual(lead["monophonic_attack_ratio"], 1.0)
        self.assertGreater(lead["breathing"]["gaps_at_least_half_tactus"], 0)
        self.assertEqual(lead["contour"]["same_pitch_ratio"], 0.1429)
        self.assertEqual(lead["contour"]["pitch_change_ratio"], 0.8571)

    def test_profile_collection_and_self_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "fixture.mid"
            write_fixture(source)
            collection = profile_midis([source])
            benchmark = benchmark_midi(
                source,
                [source],
                target_foreground_track=1,
                target_bass_track=2,
                target_drums_track=3,
            )
        self.assertEqual(collection["aggregate"]["arrangement_references"], 1)
        self.assertTrue(benchmark["comparisons"])
        self.assertTrue(
            all(
                item["position"] == "within_reference_range"
                for item in benchmark["comparisons"].values()
            )
        )

    def test_audition_pack_isolates_causal_layers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "fixture.mid"
            output = Path(temporary) / "audition"
            write_fixture(source)
            manifest = create_audition_pack(source, output)
            foreground = inspect_midi(output / "01-foreground-solo.mid")
            rhythm = inspect_midi(output / "02-foreground-rhythm-one-pitch.mid")
            without = inspect_midi(output / "03-without-foreground.mid")
            section = inspect_midi(output / "04-rhythm-section.mid")
        self.assertEqual(manifest["selected_tracks"]["foreground"], 1)
        self.assertEqual(foreground["notes"], 8)
        self.assertEqual(rhythm["notes"], 8)
        self.assertEqual(rhythm["pitched_pitch_range"], [72, 72])
        self.assertEqual(without["notes"], 24)
        self.assertEqual(section["notes"], 24)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-3.0-only
"""Generate MIDI-only isolation packs for causal listening checks."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
import json
import shutil
from pathlib import Path
from typing import Any

from mido import Message, MetaMessage, MidiFile, MidiTrack

from .midi_profile import profile_midi


def _filter_notes(
    source: Path,
    destination: Path,
    *,
    keep_tracks: set[int],
) -> None:
    midi = MidiFile(source)
    output = MidiFile(type=midi.type, ticks_per_beat=midi.ticks_per_beat)
    for track_index, track in enumerate(midi.tracks):
        filtered = MidiTrack()
        pending_time = 0
        for message in track:
            is_note = message.type in {"note_on", "note_off"}
            if is_note and track_index not in keep_tracks:
                pending_time += message.time
                continue
            filtered.append(message.copy(time=message.time + pending_time))
            pending_time = 0
        output.tracks.append(filtered)
    destination.parent.mkdir(parents=True, exist_ok=True)
    output.save(destination)


def _one_pitch_reduction(
    source: Path,
    destination: Path,
    *,
    track_index: int,
    pitch: int,
) -> None:
    midi = MidiFile(source)
    output = MidiFile(type=midi.type, ticks_per_beat=midi.ticks_per_beat)
    for index, track in enumerate(midi.tracks):
        if index != track_index:
            filtered = MidiTrack()
            pending_time = 0
            for message in track:
                if message.type in {"note_on", "note_off"}:
                    pending_time += message.time
                    continue
                filtered.append(message.copy(time=message.time + pending_time))
                pending_time = 0
            output.tracks.append(filtered)
            continue

        absolute = 0
        active: dict[tuple[int, int], deque[tuple[int, int]]] = defaultdict(deque)
        channels: Counter[int] = Counter()
        non_notes: list[tuple[int, int, Any]] = []
        attacks: dict[int, list[int]] = defaultdict(list)
        for order, message in enumerate(track):
            absolute += message.time
            if message.type == "note_on" and message.velocity > 0:
                active[(message.channel, message.note)].append(
                    (absolute, message.velocity)
                )
                channels[message.channel] += 1
            elif message.type in {"note_off", "note_on"}:
                queue = active[(message.channel, message.note)]
                if queue:
                    start, _ = queue.popleft()
                    attacks[start].append(max(start + 1, absolute))
            elif message.type != "end_of_track":
                non_notes.append((absolute, order, message.copy(time=0)))
        channel = channels.most_common(1)[0][0] if channels else 0
        starts = sorted(attacks)
        note_events: list[tuple[int, int, Any]] = []
        for position, start in enumerate(starts):
            end = max(attacks[start])
            if position + 1 < len(starts):
                end = min(end, starts[position + 1])
            end = max(start + 1, end)
            note_events.append(
                (
                    start,
                    1,
                    Message(
                        "note_on",
                        channel=channel,
                        note=pitch,
                        velocity=88,
                        time=0,
                    ),
                )
            )
            note_events.append(
                (
                    end,
                    0,
                    Message(
                        "note_off",
                        channel=channel,
                        note=pitch,
                        velocity=0,
                        time=0,
                    ),
                )
            )
        rebuilt = MidiTrack()
        previous = 0
        combined = [*non_notes, *note_events]
        for tick, order, message in sorted(combined, key=lambda item: (item[0], item[1])):
            rebuilt.append(message.copy(time=tick - previous))
            previous = tick
        rebuilt.append(MetaMessage("end_of_track", time=0))
        output.tracks.append(rebuilt)
    destination.parent.mkdir(parents=True, exist_ok=True)
    output.save(destination)


def _track(profile: dict[str, Any], index: int | None) -> dict[str, Any] | None:
    if index is None:
        return None
    return next(
        (track for track in profile["tracks"] if track["index"] == index),
        None,
    )


def _listening_sheet(
    source: Path,
    foreground: dict[str, Any],
    bass: dict[str, Any] | None,
    drums: dict[str, Any] | None,
) -> str:
    bass_label = f'{bass["index"]}: {bass["name"]}' if bass else "not selected"
    drums_label = f'{drums["index"]}: {drums["name"]}' if drums else "not selected"
    return f"""# BeatFlow Audition Pack

Source: `{source.name}`

- Foreground: {foreground["index"]}: {foreground["name"]}
- Bass: {bass_label}
- Drums: {drums_label}

Listen through one renderer and SoundFont at matched volume. Do not score the
files as independent songs; use them to locate the causal layer.

## Passes

1. `00-full.mid`: mark the first timestamp that feels wrong or loses attention.
2. `01-foreground-solo.mid`: test phrase continuity, identity, contour, and arrival.
3. `02-foreground-rhythm-one-pitch.mid`: test shared clock and rhythm without pitch.
4. `03-without-foreground.mid`: test whether the accompaniment already feels complete.
5. `04-rhythm-section.mid`: test pulse, bass coordination, and groove stability.

## Questions

- Can the tactus be tapped without restarting?
- Does the one-pitch foreground still hesitate or overrun?
- Does the foreground make a complete statement when heard alone?
- Is the foreground convincing alone but mismatched in the full arrangement?
- Does removing the foreground improve clarity?
- What is the first problematic timestamp, and which layer causes it?
"""


def create_audition_pack(
    midi_path: str | Path,
    output_directory: str | Path,
    *,
    foreground_track: int | None = None,
    bass_track: int | None = None,
    drums_track: int | None = None,
    rhythm_pitch: int = 72,
) -> dict[str, Any]:
    source = Path(midi_path).expanduser().resolve()
    output = Path(output_directory).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    profile = profile_midi(source)
    suggestions = profile["suggested_tracks"]
    foreground_index = (
        foreground_track if foreground_track is not None else suggestions["foreground"]
    )
    bass_index = bass_track if bass_track is not None else suggestions["bass"]
    drums_index = drums_track if drums_track is not None else suggestions["drums"]
    foreground = _track(profile, foreground_index)
    bass = _track(profile, bass_index)
    drums = _track(profile, drums_index)
    if foreground is None or not foreground.get("notes"):
        raise ValueError("A foreground track containing notes is required.")
    musical_tracks = {
        track["index"] for track in profile["tracks"] if track.get("notes")
    }

    paths = {
        "full": output / "00-full.mid",
        "foreground_solo": output / "01-foreground-solo.mid",
        "foreground_rhythm": output / "02-foreground-rhythm-one-pitch.mid",
        "without_foreground": output / "03-without-foreground.mid",
        "rhythm_section": output / "04-rhythm-section.mid",
        "profile": output / "profile.json",
        "listening_sheet": output / "listening-sheet.md",
        "manifest": output / "pack.json",
    }
    shutil.copy2(source, paths["full"])
    _filter_notes(source, paths["foreground_solo"], keep_tracks={foreground_index})
    _one_pitch_reduction(
        source,
        paths["foreground_rhythm"],
        track_index=foreground_index,
        pitch=rhythm_pitch,
    )
    _filter_notes(
        source,
        paths["without_foreground"],
        keep_tracks=musical_tracks - {foreground_index},
    )
    rhythm_tracks = {
        index for index in [bass_index, drums_index] if index is not None
    }
    _filter_notes(source, paths["rhythm_section"], keep_tracks=rhythm_tracks)

    profile_payload = json.dumps(profile, indent=2, ensure_ascii=False) + "\n"
    paths["profile"].write_text(profile_payload, encoding="utf-8")
    paths["listening_sheet"].write_text(
        _listening_sheet(source, foreground, bass, drums),
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "1.0",
        "source": str(source),
        "selected_tracks": {
            "foreground": foreground_index,
            "bass": bass_index,
            "drums": drums_index,
        },
        "warnings": [],
        "files": {key: str(path) for key, path in paths.items() if key != "manifest"},
    }
    paths["manifest"].write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest

# SPDX-License-Identifier: GPL-3.0-only
"""Render a validated Composition directly to Standard MIDI."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo
from pydantic import BaseModel, ConfigDict

from .composition_compiler import realize_composition
from .composition_models import Composition
from .models import Mode
from .realized_score import RealizedScore
from .validation import ValidationReport


class RenderError(ValueError):
    def __init__(self, message: str, report: ValidationReport | None = None):
        super().__init__(message)
        self.report = report


class RenderSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str
    midi_tracks: int
    notes: int
    bars: int
    beats: float
    seconds: float
    ppq: int


@dataclass(frozen=True, slots=True)
class MaterializedNote:
    track_id: str
    channel: int
    pitch: int
    start: float
    duration: float
    velocity: int


def assign_channels(composition: Composition) -> dict[str, int]:
    reserved = {
        track.channel
        for track in composition.tracks
        if not track.percussion and track.channel is not None
    }
    available = [item for item in range(16) if item != 9 and item not in reserved]
    assignments: dict[str, int] = {}
    for track in composition.tracks:
        if track.percussion:
            assignments[track.id] = 9
        elif track.channel is not None:
            assignments[track.id] = track.channel
        elif available:
            assignments[track.id] = available.pop(0)
        else:
            raise RenderError("Not enough free MIDI channels.")
    return assignments


def materialize_notes(
    composition: Composition,
    score: RealizedScore | None = None,
) -> list[MaterializedNote]:
    score = score or realize_composition(composition)
    tracks = {track.id: track for track in composition.tracks}
    channels = assign_channels(composition)
    result: list[MaterializedNote] = []
    for note in score.notes:
        track = tracks[note.source.track_id]
        result.append(
            MaterializedNote(
                track_id=track.id,
                channel=channels[track.id],
                pitch=note.pitch,
                start=float(note.absolute_onset),
                duration=float(note.duration),
                velocity=note.velocity,
            )
        )
    return result


def sustained_controls(start: int, end: int, velocity: int, ppq: int):
    """Channel-wide expression and modulation in MIDI ticks."""
    yield start, 11, max(32, min(127, round(44 + 0.62 * velocity)))
    if end - start >= ppq:
        yield start + (end - start) // 2, 1, 10
        yield end, 1, 0


def _events_to_track(
    *,
    name: str,
    channel: int,
    program: int,
    percussion: bool,
    performance: str,
    notes: list[MaterializedNote],
    ppq: int,
) -> MidiTrack:
    track = MidiTrack()
    track.append(MetaMessage("track_name", name=name, time=0))
    if not percussion:
        track.append(Message("program_change", channel=channel, program=program, time=0))

    events: list[tuple[int, int, int, Message]] = []
    for note in notes:
        start = max(0, round(note.start * ppq))
        end = max(start + 1, round((note.start + note.duration) * ppq))
        events += [
            (
                start,
                2,
                note.pitch,
                Message(
                    "note_on",
                    channel=channel,
                    note=note.pitch,
                    velocity=note.velocity,
                    time=0,
                ),
            ),
            (
                end,
                0,
                note.pitch,
                Message(
                    "note_off",
                    channel=channel,
                    note=note.pitch,
                    velocity=0,
                    time=0,
                ),
            ),
        ]
        if performance == "sustained" and not percussion:
            for tick, cc, value in sustained_controls(start, end, note.velocity, ppq):
                message = Message("control_change", channel=channel, control=cc, value=value)
                events.append((tick, 1, cc, message))

    previous = 0
    for tick, _, _, message in sorted(events, key=lambda item: item[:3]):
        message.time = tick - previous
        track.append(message)
        previous = tick
    track.append(MetaMessage("end_of_track", time=0))
    return track


def _conductor_track(composition: Composition, clip_ticks: int | None = None) -> MidiTrack:
    track = MidiTrack()
    track.append(MetaMessage("track_name", name="BeatFlow Conductor", time=0))
    track.append(MetaMessage("set_tempo", tempo=bpm2tempo(composition.bpm), time=0))
    track.append(
        MetaMessage(
            "time_signature",
            numerator=composition.time_signature.numerator,
            denominator=composition.time_signature.denominator,
            time=0,
        )
    )
    major = {"C", "G", "D", "A", "E", "B", "F#", "C#", "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb"}
    minor = {"A", "E", "B", "F#", "C#", "G#", "D#", "A#", "D", "G", "C", "F", "Bb", "Eb", "Ab"}
    if (
        composition.key.mode == Mode.MAJOR and composition.key.tonic in major
    ) or (
        composition.key.mode == Mode.MINOR and composition.key.tonic in minor
    ):
        suffix = "m" if composition.key.mode == Mode.MINOR else ""
        track.append(MetaMessage("key_signature", key=composition.key.tonic + suffix, time=0))
    else:
        track.append(
            MetaMessage(
                "text",
                text=f"Key: {composition.key.tonic} {composition.key.mode.value}",
                time=0,
            )
        )

    if clip_ticks is not None:
        track.append(MetaMessage("marker", text="END", time=clip_ticks))
        track.append(MetaMessage("end_of_track", time=0))
        return track

    sections = {section.id: section for section in composition.sections}
    previous = 0
    beat = 0.0
    for occurrence in composition.timeline:
        section = sections[occurrence.section_id]
        tick = round(beat * composition.ppq)
        energy = occurrence.energy if occurrence.energy is not None else section.energy
        label = occurrence.label or section.name
        track.append(
            MetaMessage(
                "marker",
                text=f"{occurrence.id} | {label} | energy={energy:.2f}",
                time=tick - previous,
            )
        )
        previous = tick
        beat += section.length_bars * composition.beats_per_bar
    end = round(beat * composition.ppq)
    track.append(MetaMessage("marker", text="END", time=end - previous))
    track.append(MetaMessage("end_of_track", time=0))
    return track


def _save_midi(
    composition: Composition, output: str | Path, notes: list[MaterializedNote], clip_ticks: int | None = None
) -> Path:
    destination = Path(output).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")

    midi = MidiFile(type=1, ticks_per_beat=composition.ppq)
    midi.tracks.append(_conductor_track(composition, clip_ticks))
    by_track: defaultdict[str, list[MaterializedNote]] = defaultdict(list)
    for note in notes:
        by_track[note.track_id].append(note)
    channels = assign_channels(composition)
    for track in composition.tracks:
        midi.tracks.append(
            _events_to_track(
                name=track.name,
                channel=channels[track.id],
                program=track.program,
                percussion=track.percussion,
                performance=track.performance,
                notes=by_track[track.id],
                ppq=composition.ppq,
            )
        )
    midi.save(temporary)
    temporary.replace(destination)
    return destination


def render_excerpt(
    composition: Composition, score: RealizedScore, output: Path, start: Fraction, end: Fraction
) -> None:
    """Re-attack held entries, trim tails and preserve silent bars in a listening copy."""
    left, right = float(start), float(end)
    notes = []
    for note in materialize_notes(composition, score):
        onset, release = max(left, note.start), min(right, note.start + note.duration)
        if round(release * composition.ppq) > round(onset * composition.ppq):
            notes.append(replace(note, start=onset - left, duration=release - onset))
    _save_midi(composition, output, notes, round((end - start) * composition.ppq))


def render_composition(
    composition: Composition,
    output: str | Path,
    *,
    score: RealizedScore | None = None,
) -> RenderSummary:
    """Validate, realize, and atomically save a type-1 MIDI file."""

    score = score or realize_composition(composition)
    notes = materialize_notes(composition, score)
    destination = _save_midi(composition, output, notes)

    sections = {section.id: section for section in composition.sections}
    bars = sum(sections[item.section_id].length_bars for item in composition.timeline)
    beats = bars * composition.beats_per_bar
    return RenderSummary(
        output=str(destination),
        midi_tracks=1 + len(composition.tracks),
        notes=len(notes),
        bars=bars,
        beats=beats,
        seconds=round(beats * 60.0 / composition.bpm, 6),
        ppq=composition.ppq,
    )

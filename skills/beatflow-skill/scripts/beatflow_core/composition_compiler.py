# SPDX-License-Identifier: GPL-3.0-only
"""Realize Composition events into deterministic notes."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, product

from .composition_models import (
    ChordEvent,
    Composition,
    DrumEvent,
    PitchedEvent,
    SectionPlan,
    SegmentPlan,
    SegmentTreatment,
    TrackPlan,
    VoicePlan,
)
from .composition_validation import validate_composition
from .harmony_utils import parse_chord_symbol
from .realized_score import (
    RealizedNote,
    RealizedScore,
    RealizedSegment,
    SourceRef,
)
from .validation import ValidationReport

MODE_INTERVALS = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "locrian": [0, 1, 3, 5, 6, 8, 10],
}
TONIC_TO_PC = {
    "C": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
}
class CompositionCompileError(ValueError):
    def __init__(self, message: str, report: ValidationReport | None = None):
        super().__init__(message)
        self.report = report


@dataclass(frozen=True)
class _SegmentNote:
    pitch: int
    onset: Fraction
    duration: Fraction
    velocity: int
    event_index: int
    note_index: int
    event_type: str
    motif: str | None = None


def beat_value(value) -> Fraction:
    return value.fraction


def _active_harmony(section: SectionPlan, onset: Fraction):
    for event in section.harmony:
        start = event.onset.fraction
        if start <= onset < start + event.duration.fraction:
            return event
    raise CompositionCompileError(
        f"No harmony covers section '{section.id}' at beat {onset}."
    )


def _next_harmony(section: SectionPlan, onset: Fraction):
    for event in section.harmony:
        if event.onset.fraction > onset:
            return event
    if section.harmony:
        return section.harmony[-1]
    raise CompositionCompileError(f"Section '{section.id}' has no harmony.")


def _root_and_intervals(symbol: str) -> tuple[int, list[int], dict[int, int]]:
    chord = parse_chord_symbol(symbol)
    return chord.root_pc, list(chord.intervals), dict(chord.degrees)


def _target_pitch_class(
    composition: Composition,
    section: SectionPlan,
    onset: Fraction,
    target,
) -> int:
    if target.basis == "absolute":
        return int(target.midi) % 12
    if target.basis == "scale":
        intervals = MODE_INTERVALS[composition.key.mode.value]
        return (
            TONIC_TO_PC[composition.key.tonic]
            + intervals[(int(target.degree) - 1) % 7]
            + target.alter
        ) % 12

    harmony = (
        _next_harmony(section, onset)
        if target.basis == "next_chord"
        else _active_harmony(section, onset)
    )
    root_pc, intervals, degrees = _root_and_intervals(harmony.symbol)
    if target.basis in {"chord", "next_chord"}:
        degree = ((int(target.degree) - 1) % 7) + 1
        if degree not in degrees:
            raise CompositionCompileError(
                f"Chord '{harmony.symbol}' lacks requested degree {target.degree}."
            )
        return (root_pc + degrees[degree] + target.alter) % 12
    if target.basis == "chord_index":
        index = (int(target.degree) - 1) % len(intervals)
        return (root_pc + intervals[index] + target.alter) % 12
    raise CompositionCompileError(
        f"Target basis '{target.basis}' does not resolve through harmony."
    )


def _pitch_class(
    composition: Composition,
    section: SectionPlan,
    event: PitchedEvent,
) -> int:
    return _target_pitch_class(
        composition,
        section,
        event.onset.fraction,
        event.target,
    )


def _candidate_pitches(pc: int, low: int, high: int) -> list[int]:
    return [pitch for pitch in range(low, high + 1) if pitch % 12 == pc]


def _local_cost(
    event: PitchedEvent,
    pitch: int,
    register: TrackPlan | VoicePlan,
) -> float:
    center = (
        event.register_hint
        if event.register_hint is not None
        else register.center_pitch
    )
    weight = 0.12 + (0.24 * event.importance)
    return abs(pitch - center) * weight


def _transition_cost(
    previous: PitchedEvent,
    current: PitchedEvent,
    previous_pitch: int,
    pitch: int,
) -> float:
    interval = pitch - previous_pitch
    distance = abs(interval)
    cost = distance * 0.18
    if distance > 7:
        cost += (distance - 7) * 0.9
    if distance >= 12:
        cost += 5.0
    if (
        (current.contour == "up" and interval <= 0)
        or (current.contour == "down" and interval >= 0)
        or (current.contour == "hold" and distance > 2)
    ):
        cost += 3.0
    if previous.motif and previous.motif == current.motif and distance > 9:
        cost += 1.5
    return cost


def _fixed_candidates(
    composition: Composition,
    section: SectionPlan,
    event: PitchedEvent,
    register: TrackPlan | VoicePlan,
) -> list[int]:
    if event.target.basis == "absolute":
        pitch = int(event.target.midi)
        if isinstance(register, VoicePlan):
            return [pitch]
        return (
            [pitch]
            if register.register_low <= pitch <= register.register_high
            else []
        )
    if event.target.basis == "relative":
        raise CompositionCompileError("Relative targets require a previous pitch.")
    pc = _pitch_class(composition, section, event)
    return _candidate_pitches(pc, register.register_low, register.register_high)


def _realize_pitched_events(
    composition: Composition,
    section: SectionPlan,
    segment: SegmentPlan,
    register: TrackPlan | VoicePlan,
    events: list[PitchedEvent],
) -> list[int]:
    if not events:
        return []
    if events[0].target.basis == "relative":
        raise CompositionCompileError(
            f"Segment '{segment.id}' begins with a relative pitch target."
        )

    first_candidates = _fixed_candidates(
        composition, section, events[0], register
    )
    if not first_candidates:
        raise CompositionCompileError(
            f"No pitch candidate for segment '{segment.id}' event 0."
        )
    costs: list[dict[int, tuple[float, int | None]]] = [
        {
            pitch: (_local_cost(events[0], pitch, register), None)
            for pitch in first_candidates
        }
    ]

    for index in range(1, len(events)):
        event = events[index]
        layer: dict[int, tuple[float, int | None]] = {}
        if event.target.basis == "relative":
            semitones = int(event.target.semitones)
            pairs = [
                (previous_pitch, previous_pitch + semitones)
                for previous_pitch in costs[index - 1]
                if register.register_low
                <= previous_pitch + semitones
                <= register.register_high
            ]
        else:
            candidates = _fixed_candidates(
                composition, section, event, register
            )
            pairs = [
                (previous_pitch, pitch)
                for previous_pitch in costs[index - 1]
                for pitch in candidates
            ]
        for previous_pitch, pitch in pairs:
            previous_cost = costs[index - 1][previous_pitch][0]
            candidate = (
                previous_cost
                + _local_cost(event, pitch, register)
                + _transition_cost(
                    events[index - 1],
                    event,
                    previous_pitch,
                    pitch,
                ),
                previous_pitch,
            )
            if pitch not in layer or candidate[0] < layer[pitch][0]:
                layer[pitch] = candidate
        if not layer:
            raise CompositionCompileError(
                f"No pitch path for segment '{segment.id}' event {index}."
            )
        costs.append(layer)

    cursor = min(costs[-1], key=lambda pitch: costs[-1][pitch][0])
    result = [cursor]
    for index in range(len(costs) - 1, 0, -1):
        previous = costs[index][cursor][1]
        assert previous is not None
        result.append(previous)
        cursor = previous
    return list(reversed(result))


def _voice_chord(
    symbol: str,
    *,
    low: int,
    high: int,
    count: int,
    omit_root: bool,
    previous: list[int] | None,
    top_pc: int | None = None,
    top_pitch: int | None = None,
) -> list[int]:
    chord = parse_chord_symbol(symbol)
    root_pc, intervals = chord.root_pc, list(chord.intervals)
    pcs = [(root_pc + interval) % 12 for interval in intervals]
    if omit_root and len(pcs) > 1:
        pcs = [pc for pc in pcs if pc != root_pc]
    if top_pc is not None and top_pc not in pcs:
        pcs.append(top_pc)
    if chord.bass_pc is not None and chord.bass_pc not in pcs:
        pcs.append(chord.bass_pc)
    count = min(count, len(pcs))
    if count <= 0:
        raise CompositionCompileError(f"Chord '{symbol}' has no usable pitches.")

    best: tuple[float, list[int]] | None = None
    for subset in combinations(pcs, count):
        if top_pc is not None and top_pc not in subset:
            continue
        choices = [_candidate_pitches(pc, low, high) for pc in subset]
        if any(not values for values in choices):
            continue
        for candidate in product(*choices):
            pitches = sorted(candidate)
            if len(set(pitches)) != len(pitches):
                continue
            if top_pc is not None and pitches[-1] % 12 != top_pc:
                continue
            if chord.bass_pc is not None and pitches[0] % 12 != chord.bass_pc:
                continue
            if top_pitch is not None and pitches[-1] != top_pitch:
                continue
            span = pitches[-1] - pitches[0] if len(pitches) > 1 else 0
            if span > 24:
                continue
            center = sum(pitches) / len(pitches)
            cost = abs(center - ((low + high) / 2)) * 0.12
            if len(pitches) > 1:
                cost += max(0, 4 - span) * 0.4
            if previous:
                cost += sum(
                    min(abs(pitch - old) for old in previous)
                    for pitch in pitches
                )
                cost += abs(len(previous) - len(pitches)) * 0.35
                if top_pc is not None:
                    top_motion = abs(pitches[-1] - previous[-1])
                    cost += top_motion * 1.4
                    if top_motion > 7:
                        cost += (top_motion - 7) * 2.0
            elif not omit_root and root_pc in subset:
                cost -= 0.25
            if best is None or cost < best[0]:
                best = (cost, pitches)
    if best is None:
        raise CompositionCompileError(
            f"Cannot voice chord '{symbol}' in range {low}-{high}."
        )
    return best[1]


def _compile_segment(
    composition: Composition,
    section: SectionPlan,
    segment: SegmentPlan,
    track: TrackPlan,
    register: TrackPlan | VoicePlan,
) -> list[_SegmentNote]:
    pitched_events = [
        event for event in segment.events if isinstance(event, PitchedEvent)
    ]
    pitched_pitches = _realize_pitched_events(
        composition,
        section,
        segment,
        register,
        pitched_events,
    )
    pitch_cursor = 0
    previous_voicing: list[int] | None = None
    notes: list[_SegmentNote] = []

    for event_index, event in enumerate(segment.events):
        start = event.onset.fraction
        duration = event.duration.fraction
        if isinstance(event, DrumEvent):
            notes.append(
                _SegmentNote(
                    pitch=event.pitch,
                    onset=start,
                    duration=duration,
                    velocity=event.velocity,
                    event_index=event_index,
                    note_index=0,
                    event_type=event.type,
                )
            )
        elif isinstance(event, PitchedEvent):
            pitch = pitched_pitches[pitch_cursor]
            pitch_cursor += 1
            notes.append(
                _SegmentNote(
                    pitch=pitch,
                    onset=start,
                    duration=duration,
                    velocity=max(1, min(127, round(62 + 38 * event.accent))),
                    event_index=event_index,
                    note_index=0,
                    event_type=event.type,
                    motif=event.motif,
                )
            )
        elif isinstance(event, ChordEvent):
            harmony = _active_harmony(section, event.onset.fraction)
            low = event.low if event.low is not None else register.register_low
            high = event.high if event.high is not None else register.register_high
            top_pc = (
                _target_pitch_class(
                    composition,
                    section,
                    event.onset.fraction,
                    event.top_target,
                )
                if event.top_target is not None
                else None
            )
            top_pitch = (
                int(event.top_target.midi)
                if event.top_target is not None
                and event.top_target.basis == "absolute"
                else None
            )
            pitches = _voice_chord(
                harmony.symbol,
                low=low,
                high=high,
                count=event.notes,
                omit_root=event.omit_root,
                previous=previous_voicing,
                top_pc=top_pc,
                top_pitch=top_pitch,
            )
            previous_voicing = pitches
            for note_index, pitch in enumerate(pitches):
                notes.append(
                    _SegmentNote(
                        pitch=pitch,
                        onset=start,
                        duration=duration,
                        velocity=max(1, min(127, round(54 + 38 * event.accent))),
                        event_index=event_index,
                        note_index=note_index,
                        event_type=event.type,
                    )
                )
    return notes


def _apply_treatment(
    notes: list[_SegmentNote],
    track: TrackPlan,
    treatment: SegmentTreatment | None,
) -> list[_SegmentNote]:
    if treatment is None:
        return notes
    pitch_shift = treatment.transpose_semitones + (12 * treatment.octave_shift)
    transformed: list[_SegmentNote] = []
    for note in notes:
        pitch = note.pitch if track.percussion else note.pitch + pitch_shift
        if not 0 <= pitch <= 127:
            raise CompositionCompileError(
                f"Treatment for segment '{treatment.segment_id}' moves pitch "
                f"{note.pitch} outside MIDI range."
            )
        transformed.append(
            _SegmentNote(
                pitch=pitch,
                onset=note.onset,
                duration=(
                    note.duration * Fraction(str(treatment.gate_scale))
                ),
                velocity=max(
                    1,
                    min(127, round(note.velocity * treatment.velocity_scale)),
                ),
                event_index=note.event_index,
                note_index=note.note_index,
                event_type=note.event_type,
                motif=note.motif,
            )
        )
    return transformed


def realize_composition(
    composition: Composition,
    *,
    _validated: bool = False,
) -> RealizedScore:
    """Realize pitches and treatments while preserving authored identities."""

    if not _validated:
        report = validate_composition(composition)
        if not report.valid:
            raise CompositionCompileError(
                "Composition has validation errors.", report
            )

    tracks = {item.id: item for item in composition.tracks}
    voices = {item.id: item for item in composition.voices}
    sections = {item.id: item for item in composition.sections}
    section_indexes = {
        section.id: index for index, section in enumerate(composition.sections)
    }
    realized_segments: list[RealizedSegment] = []
    absolute_offset = Fraction(0)

    for occurrence_index, occurrence in enumerate(composition.timeline):
        section = sections[occurrence.section_id]
        treatments = {
            item.segment_id: item for item in occurrence.treatments
        }
        segment_indexes = {
            segment.id: index for index, segment in enumerate(section.segments)
        }
        for segment in section.segments:
            treatment = treatments.get(segment.id)
            enabled = (
                treatment.enabled
                if treatment is not None and treatment.enabled is not None
                else segment.default_enabled
            )
            if not enabled:
                continue
            track = tracks[segment.track_id]
            register = (
                voices[segment.voice_id]
                if segment.voice_id is not None
                else track
            )
            local_notes = _apply_treatment(
                _compile_segment(
                    composition,
                    section,
                    segment,
                    track,
                    register,
                ),
                track,
                treatment,
            )
            notes = tuple(
                RealizedNote(
                    source=SourceRef(
                        occurrence_id=occurrence.id,
                        section_id=section.id,
                        segment_id=segment.id,
                        track_id=track.id,
                        voice_id=segment.voice_id,
                        event_index=note.event_index,
                        note_index=note.note_index,
                        path=(
                            f"sections[{section_indexes[section.id]}].segments"
                            f"[{segment_indexes[segment.id]}].events"
                            f"[{note.event_index}]"
                        ),
                    ),
                    pitch=note.pitch,
                    local_onset=note.onset,
                    absolute_onset=absolute_offset + note.onset,
                    duration=note.duration,
                    velocity=note.velocity,
                    event_type=note.event_type,
                    functions=tuple(segment.functions),
                    motif=note.motif,
                )
                for note in local_notes
            )
            realized_segments.append(
                RealizedSegment(
                    occurrence_id=occurrence.id,
                    occurrence_index=occurrence_index,
                    section_id=section.id,
                    segment_id=segment.id,
                    track_id=track.id,
                    voice_id=segment.voice_id,
                    functions=tuple(segment.functions),
                    notes=notes,
                )
            )
        absolute_offset += (
            composition.beats_per_bar_fraction * section.length_bars
        )

    return RealizedScore(segments=tuple(realized_segments))

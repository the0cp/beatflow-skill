# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in, evidence-first diagnostics for explicit contrapuntal voices."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, pairwise
from typing import Any

from .composition_models import Composition
from .diagnostic_models import DiagnosticIssue, DiagnosticLocation
from .harmony_utils import parse_chord_symbol
from .meter import meter_profile
from .realized_score import RealizedNote, RealizedScore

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


@dataclass(frozen=True)
class CounterpointAnalysis:
    issues: tuple[DiagnosticIssue, ...]
    metrics: dict[str, Any]


MESSAGES = {
    "counterpoint_incomplete_texture": (
        "The declared counterpoint texture omits one or more voices.",
        "Restore the declared voice or narrow the counterpoint scope for "
        "this occurrence.",
    ),
    "counterpoint_voice_out_of_range": (
        "A realized voice leaves its declared range.",
        "Revise the pitch, occurrence transposition, or the explicit voice contract.",
    ),
    "counterpoint_extreme_leap": (
        "A voice exceeds its declared maximum melodic leap.",
        "Revoice the line or make the exceptional leap a deliberate, "
        "documented choice.",
    ),
    "counterpoint_voice_crossing": (
        "Two ordered voices cross.",
        "Restore the declared vertical order or remove this passage from "
        "the SATB scope.",
    ),
    "counterpoint_spacing_exceeded": (
        "Adjacent voices exceed the spacing expected by the SATB profile.",
        "Revoice the sonority while preserving the intended harmony and "
        "line direction.",
    ),
    "counterpoint_parallel_fifths": (
        "Two voices move in similar motion between perfect fifths.",
        "Change one line's destination, preparation, or rhythmic arrival.",
    ),
    "counterpoint_parallel_octaves": (
        "Two voices move in similar motion between unisons or octaves.",
        "Give one voice an independent destination or delay its arrival.",
    ),
    "counterpoint_hidden_perfect": (
        "The outer voices approach a perfect interval in similar motion "
        "with an upper-voice leap.",
        "Use contrary motion, a stepwise soprano arrival, or a different voicing.",
    ),
    "counterpoint_leading_tone_resolution": (
        "A leading tone over dominant harmony does not resolve upward by semitone.",
        "Inspect the local harmonic function and revise the responsible "
        "voice if closure is intended.",
    ),
    "counterpoint_seventh_resolution": (
        "A chordal seventh does not resolve downward by step.",
        "Resolve the seventh in the same voice or document the suspension or transfer.",
    ),
    "counterpoint_doubled_leading_tone": (
        "A dominant sonority doubles the leading tone.",
        "Prefer a more stable doubling unless the duplicated tendency tone "
        "is intentional.",
    ),
    "counterpoint_doubled_chordal_seventh": (
        "A seventh chord doubles its chordal seventh.",
        "Revoice one copy toward a stable chord member.",
    ),
    "counterpoint_closed_arrival_off_tonic": (
        "A closed arrival is not supported by tonic harmony.",
        "Change the closure claim or align the arrival with the intended "
        "tonic support.",
    ),
    "counterpoint_cadence_bass_not_root": (
        "A closed tonic arrival lacks the harmonic root in the bass voice.",
        "Revoice the bass or use a closure description that matches the inversion.",
    ),
}


def _fraction_text(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _location(note: RealizedNote) -> DiagnosticLocation:
    return DiagnosticLocation(
        path=note.source.path,
        occurrence_id=note.source.occurrence_id,
        section_id=note.source.section_id,
        segment_id=note.source.segment_id,
        voice_id=note.source.voice_id,
        onset=_fraction_text(note.local_onset),
    )


def _harmony_at(section, onset: Fraction):
    for harmony in section.harmony:
        start = harmony.onset.fraction
        if start <= onset < start + harmony.duration.fraction:
            return harmony
    return None


def _root_pc(symbol: str) -> int | None:
    return parse_chord_symbol(symbol).root_pc


def _seventh_pc(symbol: str) -> int | None:
    chord = parse_chord_symbol(symbol)
    interval = chord.degrees.get(7)
    return None if interval is None else (chord.root_pc + interval) % 12


def _active_note(notes: list[RealizedNote], onset: Fraction) -> RealizedNote | None:
    active = [
        note
        for note in notes
        if note.local_onset <= onset < note.local_end
    ]
    return max(active, key=lambda note: note.local_onset, default=None)


def _snapshot(
    voice_notes: dict[str, list[RealizedNote]],
    voice_ids: list[str],
    onset: Fraction,
) -> dict[str, RealizedNote]:
    return {
        voice_id: note
        for voice_id in voice_ids
        if (note := _active_note(voice_notes[voice_id], onset)) is not None
    }


def analyze_counterpoint(
    composition: Composition,
    score: RealizedScore,
) -> CounterpointAnalysis:
    """Analyze only explicitly declared counterpoint scopes."""

    if not composition.counterpoint:
        return CounterpointAnalysis(issues=(), metrics={})

    voices = {voice.id: voice for voice in composition.voices}
    sections = {section.id: section for section in composition.sections}
    occurrences_by_section: defaultdict[str, list] = defaultdict(list)
    for occurrence in composition.timeline:
        occurrences_by_section[occurrence.section_id].append(occurrence)

    issues: list[DiagnosticIssue] = []
    metrics: dict[str, Any] = {}

    for scope in composition.counterpoint:
        section = sections[scope.section_id]
        scope_metrics: dict[str, Any] = {
            "profile": scope.profile,
            "voice_ids": scope.voice_ids,
            "occurrences": {},
        }
        for occurrence in occurrences_by_section[scope.section_id]:
            voice_notes: dict[str, list[RealizedNote]] = {
                voice_id: sorted(
                    [
                        note
                        for segment in score.occurrence_segments(occurrence.id)
                        if segment.voice_id == voice_id
                        for note in segment.notes
                    ],
                    key=lambda note: (note.local_onset, note.pitch),
                )
                for voice_id in scope.voice_ids
            }
            findings: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
            finding_notes: defaultdict[str, list[RealizedNote]] = defaultdict(list)

            def record(
                code: str,
                evidence: dict[str, Any],
                *notes: RealizedNote,
            ) -> None:
                findings[code].append(evidence)
                finding_notes[code].extend(notes)

            missing = [
                voice_id for voice_id, notes in voice_notes.items() if not notes
            ]
            if missing:
                record(
                    "counterpoint_incomplete_texture",
                    {"missing_voice_ids": missing},
                )

            for voice_id, notes in voice_notes.items():
                voice = voices[voice_id]
                for note in notes:
                    if not voice.register_low <= note.pitch <= voice.register_high:
                        record(
                            "counterpoint_voice_out_of_range",
                            {
                                "voice_id": voice_id,
                                "onset": _fraction_text(note.local_onset),
                                "pitch": note.pitch,
                                "range": [
                                    voice.register_low,
                                    voice.register_high,
                                ],
                            },
                            note,
                        )
                for previous, current in pairwise(notes):
                    leap = current.pitch - previous.pitch
                    if abs(leap) > voice.max_leap_semitones:
                        record(
                            "counterpoint_extreme_leap",
                            {
                                "voice_id": voice_id,
                                "from_onset": _fraction_text(
                                    previous.local_onset
                                ),
                                "to_onset": _fraction_text(current.local_onset),
                                "from_pitch": previous.pitch,
                                "to_pitch": current.pitch,
                                "semitones": leap,
                                "maximum": voice.max_leap_semitones,
                            },
                            previous,
                            current,
                        )

            onsets = sorted(
                {
                    note.local_onset
                    for notes in voice_notes.values()
                    for note in notes
                }
            )
            snapshots = [
                (onset, _snapshot(voice_notes, scope.voice_ids, onset))
                for onset in onsets
            ]

            for onset, snapshot in snapshots:
                for upper_id, lower_id in pairwise(scope.voice_ids):
                    if upper_id not in snapshot or lower_id not in snapshot:
                        continue
                    upper = snapshot[upper_id]
                    lower = snapshot[lower_id]
                    distance = upper.pitch - lower.pitch
                    if distance < 0:
                        record(
                            "counterpoint_voice_crossing",
                            {
                                "onset": _fraction_text(onset),
                                "upper_voice": upper_id,
                                "lower_voice": lower_id,
                                "upper_pitch": upper.pitch,
                                "lower_pitch": lower.pitch,
                            },
                            upper,
                            lower,
                        )
                    maximum = 24 if voices[lower_id].part == "bass" else 12
                    if distance > maximum:
                        record(
                            "counterpoint_spacing_exceeded",
                            {
                                "onset": _fraction_text(onset),
                                "upper_voice": upper_id,
                                "lower_voice": lower_id,
                                "semitones": distance,
                                "maximum": maximum,
                            },
                            upper,
                            lower,
                        )

                if len(snapshot) == len(scope.voice_ids):
                    harmony = _harmony_at(section, onset)
                    if harmony is not None:
                        root_pc = _root_pc(harmony.symbol)
                        seventh_pc = _seventh_pc(harmony.symbol)
                        pitch_classes = [
                            snapshot[voice_id].pitch % 12
                            for voice_id in scope.voice_ids
                        ]
                        tonic_pc = TONIC_TO_PC[composition.key.tonic]
                        leading_pc = (tonic_pc - 1) % 12
                        if (
                            root_pc == (tonic_pc + 7) % 12
                            and pitch_classes.count(leading_pc) > 1
                        ):
                            doubled = [
                                snapshot[voice_id]
                                for voice_id in scope.voice_ids
                                if snapshot[voice_id].pitch % 12 == leading_pc
                            ]
                            record(
                                "counterpoint_doubled_leading_tone",
                                {
                                    "onset": _fraction_text(onset),
                                    "voices": [
                                        note.source.voice_id for note in doubled
                                    ],
                                    "pitch_class": leading_pc,
                                },
                                *doubled,
                            )
                        if (
                            seventh_pc is not None
                            and pitch_classes.count(seventh_pc) > 1
                        ):
                            doubled = [
                                snapshot[voice_id]
                                for voice_id in scope.voice_ids
                                if snapshot[voice_id].pitch % 12 == seventh_pc
                            ]
                            record(
                                "counterpoint_doubled_chordal_seventh",
                                {
                                    "onset": _fraction_text(onset),
                                    "voices": [
                                        note.source.voice_id for note in doubled
                                    ],
                                    "pitch_class": seventh_pc,
                                },
                                *doubled,
                            )

            for (previous_onset, previous), (onset, current) in pairwise(
                snapshots
            ):
                for left_id, right_id in combinations(scope.voice_ids, 2):
                    if not {
                        left_id,
                        right_id,
                    }.issubset(previous) or not {
                        left_id,
                        right_id,
                    }.issubset(current):
                        continue
                    previous_left = previous[left_id]
                    previous_right = previous[right_id]
                    current_left = current[left_id]
                    current_right = current[right_id]
                    if (
                        previous_left.source == current_left.source
                        or previous_right.source == current_right.source
                    ):
                        continue
                    left_motion = current_left.pitch - previous_left.pitch
                    right_motion = current_right.pitch - previous_right.pitch
                    if not left_motion or not right_motion:
                        continue
                    similar = (left_motion > 0) == (right_motion > 0)
                    if not similar:
                        continue
                    previous_interval = (
                        abs(previous_left.pitch - previous_right.pitch) % 12
                    )
                    current_interval = (
                        abs(current_left.pitch - current_right.pitch) % 12
                    )
                    if previous_interval == current_interval == 7:
                        code = "counterpoint_parallel_fifths"
                    elif previous_interval == current_interval == 0:
                        code = "counterpoint_parallel_octaves"
                    else:
                        code = ""
                    if code:
                        record(
                            code,
                            {
                                "from_onset": _fraction_text(previous_onset),
                                "to_onset": _fraction_text(onset),
                                "voices": [left_id, right_id],
                                "from_pitches": [
                                    previous_left.pitch,
                                    previous_right.pitch,
                                ],
                                "to_pitches": [
                                    current_left.pitch,
                                    current_right.pitch,
                                ],
                            },
                            previous_left,
                            previous_right,
                            current_left,
                            current_right,
                        )

                outer_ids = (scope.voice_ids[0], scope.voice_ids[-1])
                if set(outer_ids).issubset(previous) and set(
                    outer_ids
                ).issubset(current):
                    previous_upper = previous[outer_ids[0]]
                    previous_lower = previous[outer_ids[1]]
                    current_upper = current[outer_ids[0]]
                    current_lower = current[outer_ids[1]]
                    if (
                        previous_upper.source != current_upper.source
                        and previous_lower.source != current_lower.source
                    ):
                        upper_motion = current_upper.pitch - previous_upper.pitch
                        lower_motion = current_lower.pitch - previous_lower.pitch
                        previous_interval = (
                            abs(previous_upper.pitch - previous_lower.pitch) % 12
                        )
                        current_interval = (
                            abs(current_upper.pitch - current_lower.pitch) % 12
                        )
                        if (
                            upper_motion
                            and lower_motion
                            and (upper_motion > 0) == (lower_motion > 0)
                            and previous_interval not in {0, 7}
                            and current_interval in {0, 7}
                            and abs(upper_motion) > 2
                        ):
                            record(
                                "counterpoint_hidden_perfect",
                                {
                                    "from_onset": _fraction_text(
                                        previous_onset
                                    ),
                                    "to_onset": _fraction_text(onset),
                                    "voices": list(outer_ids),
                                    "target_interval_class": current_interval,
                                    "upper_motion": upper_motion,
                                    "lower_motion": lower_motion,
                                },
                                previous_upper,
                                previous_lower,
                                current_upper,
                                current_lower,
                            )

            tonic_pc = TONIC_TO_PC[composition.key.tonic]
            leading_pc = (tonic_pc - 1) % 12
            dominant_pc = (tonic_pc + 7) % 12
            resolution_gap = meter_profile(
                composition.time_signature
            ).tactus
            for voice_id, notes in voice_notes.items():
                for current, following in pairwise(notes):
                    if following.local_onset > current.local_end + resolution_gap:
                        continue
                    harmony = _harmony_at(section, current.local_onset)
                    if harmony is None:
                        continue
                    root_pc = _root_pc(harmony.symbol)
                    if (
                        root_pc == dominant_pc
                        and current.pitch % 12 == leading_pc
                        and following.pitch - current.pitch != 1
                    ):
                        record(
                            "counterpoint_leading_tone_resolution",
                            {
                                "voice_id": voice_id,
                                "onset": _fraction_text(current.local_onset),
                                "from_pitch": current.pitch,
                                "to_pitch": following.pitch,
                            },
                            current,
                            following,
                        )
                    seventh_pc = _seventh_pc(harmony.symbol)
                    if (
                        seventh_pc is not None
                        and current.pitch % 12 == seventh_pc
                        and following.pitch - current.pitch not in {-1, -2}
                    ):
                        record(
                            "counterpoint_seventh_resolution",
                            {
                                "voice_id": voice_id,
                                "onset": _fraction_text(current.local_onset),
                                "from_pitch": current.pitch,
                                "to_pitch": following.pitch,
                            },
                            current,
                            following,
                        )

            closed_arrivals = [
                arrival
                for arrival in section.arrivals
                if arrival.closure == "closed"
            ]
            for arrival in closed_arrivals:
                snapshot = _snapshot(
                    voice_notes,
                    scope.voice_ids,
                    arrival.onset.fraction,
                )
                harmony = _harmony_at(section, arrival.onset.fraction)
                if harmony is None or not snapshot:
                    continue
                root_pc = _root_pc(harmony.symbol)
                arrival_notes = tuple(snapshot.values())
                if root_pc != tonic_pc:
                    record(
                        "counterpoint_closed_arrival_off_tonic",
                        {
                            "arrival_id": arrival.id,
                            "onset": _fraction_text(arrival.onset.fraction),
                            "harmony": harmony.symbol,
                        },
                        *arrival_notes,
                    )
                else:
                    bass_id = scope.voice_ids[-1]
                    bass = snapshot.get(bass_id)
                    if bass is not None and bass.pitch % 12 != root_pc:
                        record(
                            "counterpoint_cadence_bass_not_root",
                            {
                                "arrival_id": arrival.id,
                                "onset": _fraction_text(
                                    arrival.onset.fraction
                                ),
                                "bass_voice": bass_id,
                                "bass_pitch": bass.pitch,
                                "root_pitch_class": root_pc,
                            },
                            bass,
                        )

            occurrence_metrics = {
                "voice_note_counts": {
                    voice_id: len(notes)
                    for voice_id, notes in voice_notes.items()
                },
                "vertical_snapshots": len(snapshots),
                "closed_arrivals": len(closed_arrivals),
                "finding_counts": {
                    code: len(instances)
                    for code, instances in sorted(findings.items())
                },
            }
            scope_metrics["occurrences"][occurrence.id] = occurrence_metrics

            for code, instances in sorted(findings.items()):
                message, suggestion = MESSAGES[code]
                unique_locations = []
                seen_locations = set()
                for note in finding_notes[code]:
                    location = _location(note)
                    identity = (
                        location.path,
                        location.occurrence_id,
                        location.voice_id,
                    )
                    if identity in seen_locations:
                        continue
                    seen_locations.add(identity)
                    unique_locations.append(location)
                    if len(unique_locations) >= 12:
                        break
                issues.append(
                    DiagnosticIssue(
                        severity="warning",
                        dimension="counterpoint",
                        code=code,
                        message=(
                            f"Counterpoint scope '{scope.id}' in occurrence "
                            f"'{occurrence.id}': {message}"
                        ),
                        evidence={
                            "scope_id": scope.id,
                            "occurrence_id": occurrence.id,
                            "count": len(instances),
                            "instances": instances[:16],
                        },
                        suggestion=suggestion,
                        locations=unique_locations,
                    )
                )
        metrics[scope.id] = scope_metrics

    return CounterpointAnalysis(issues=tuple(issues), metrics=metrics)

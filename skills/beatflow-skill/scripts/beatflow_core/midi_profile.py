# SPDX-License-Identifier: GPL-3.0-only
"""Descriptive, style-neutral profiles for generated and reference MIDI."""

from __future__ import annotations

import heapq
import math
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean, median, pstdev
from typing import Any, Iterable, Sequence

from mido import MidiFile, merge_tracks, tempo2bpm

from .inspect_midi import inspect_midi


@dataclass(frozen=True)
class ParsedNote:
    channel: int
    pitch: int
    start: int
    end: int
    velocity: int


@dataclass
class ParsedTrack:
    index: int
    name: str
    notes: list[ParsedNote]
    channels: set[int]
    programs: dict[int, int]
    metadata: list[str]
    unmatched_note_ons: int = 0


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _quantile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _numeric_summary(values: Iterable[float]) -> dict[str, float | int] | None:
    materialized = [float(value) for value in values]
    if not materialized:
        return None
    return {
        "count": len(materialized),
        "min": _round(min(materialized)),
        "p25": _round(_quantile(materialized, 0.25)),
        "median": _round(median(materialized)),
        "p75": _round(_quantile(materialized, 0.75)),
        "max": _round(max(materialized)),
        "mean": _round(fmean(materialized)),
    }


def _meta_text(message: Any) -> str | None:
    if message.type == "track_name":
        return message.name.strip()
    if message.type == "instrument_name":
        return message.name.strip()
    if message.type in {"copyright", "text", "marker", "cue_marker"}:
        return message.text.strip()
    return None


def _parse_tracks(midi: MidiFile) -> tuple[list[ParsedTrack], list[str]]:
    parsed: list[ParsedTrack] = []
    metadata: list[str] = []
    for track_index, track in enumerate(midi.tracks):
        absolute = 0
        active: dict[tuple[int, int], deque[tuple[int, int]]] = defaultdict(deque)
        notes: list[ParsedNote] = []
        channels: set[int] = set()
        programs: dict[int, int] = {}
        track_metadata: list[str] = []
        name = f"Track {track_index}"
        for message in track:
            absolute += message.time
            text = _meta_text(message)
            if text:
                track_metadata.append(text)
                metadata.append(text)
                if message.type == "track_name":
                    name = text
            if message.type == "program_change":
                channels.add(message.channel)
                programs[message.channel] = message.program
            elif message.type == "note_on" and message.velocity > 0:
                channels.add(message.channel)
                active[(message.channel, message.note)].append(
                    (absolute, message.velocity)
                )
            elif message.type in {"note_off", "note_on"}:
                key = (message.channel, message.note)
                if active[key]:
                    start, velocity = active[key].popleft()
                    notes.append(
                        ParsedNote(
                            channel=message.channel,
                            pitch=message.note,
                            start=start,
                            end=max(start, absolute),
                            velocity=velocity,
                        )
                    )
        unmatched = sum(len(queue) for queue in active.values())
        parsed.append(
            ParsedTrack(
                index=track_index,
                name=name,
                notes=notes,
                channels=channels,
                programs=programs,
                metadata=track_metadata,
                unmatched_note_ons=unmatched,
            )
        )
    return parsed, list(dict.fromkeys(item for item in metadata if item))


def _timeline(midi: MidiFile) -> dict[str, Any]:
    absolute = 0
    tempos: list[dict[str, Any]] = []
    meters: list[dict[str, Any]] = []
    key_signatures: list[dict[str, Any]] = []
    programs: dict[int, int] = {}
    for message in merge_tracks(midi.tracks):
        absolute += message.time
        if message.type == "set_tempo":
            tempos.append(
                {
                    "tick": absolute,
                    "bpm": _round(tempo2bpm(message.tempo), 3),
                }
            )
        elif message.type == "time_signature":
            meters.append(
                {
                    "tick": absolute,
                    "numerator": message.numerator,
                    "denominator": message.denominator,
                }
            )
        elif message.type == "key_signature":
            key_signatures.append({"tick": absolute, "key": message.key})
        elif message.type == "program_change":
            programs[message.channel] = message.program
    if not tempos:
        tempos = [{"tick": 0, "bpm": 120.0, "assumed": True}]
    if not meters:
        meters = [
            {
                "tick": 0,
                "numerator": 4,
                "denominator": 4,
                "assumed": True,
            }
        ]
    return {
        "tempos": tempos,
        "meters": meters,
        "key_signatures": key_signatures,
        "programs_by_channel": {str(key): value for key, value in programs.items()},
    }


def _near_grid(tick: int, grid: int, tolerance: int) -> bool:
    if grid <= 0:
        return False
    remainder = tick % grid
    return min(remainder, grid - remainder) <= tolerance


def _grid_residual(tick: int, grid: int) -> int:
    if grid <= 0:
        return 0
    remainder = tick % grid
    return min(remainder, grid - remainder)


def _duration_histogram(durations: Sequence[float]) -> dict[str, int]:
    result = {
        "up_to_1_8": 0,
        "up_to_1_4": 0,
        "up_to_1_2": 0,
        "up_to_1": 0,
        "up_to_2": 0,
        "over_2": 0,
    }
    for duration in durations:
        if duration <= 0.125:
            result["up_to_1_8"] += 1
        elif duration <= 0.25:
            result["up_to_1_4"] += 1
        elif duration <= 0.5:
            result["up_to_1_2"] += 1
        elif duration <= 1.0:
            result["up_to_1"] += 1
        elif duration <= 2.0:
            result["up_to_2"] += 1
        else:
            result["over_2"] += 1
    return result


def _motif_recurrence(
    attack_ticks: Sequence[int],
    attack_pitches: Sequence[int],
    ppq: int,
) -> dict[str, Any]:
    if len(attack_ticks) < 6:
        return {"windows": 0, "repeated_window_ratio": 0.0}
    tokens: list[tuple[int, int]] = []
    for index in range(1, len(attack_ticks)):
        ioi_sixteenths = round((attack_ticks[index] - attack_ticks[index - 1]) * 4 / ppq)
        interval = max(-24, min(24, attack_pitches[index] - attack_pitches[index - 1]))
        tokens.append((ioi_sixteenths, interval))
    windows = [tuple(tokens[index : index + 4]) for index in range(len(tokens) - 3)]
    counts = Counter(windows)
    repeated = sum(1 for window in windows if counts[window] > 1)
    return {
        "windows": len(windows),
        "unique_windows": len(counts),
        "repeated_window_ratio": _round(repeated / len(windows)) if windows else 0.0,
    }


def _track_profile(
    track: ParsedTrack,
    *,
    ppq: int,
    bar_ticks: int,
    tactus_ticks: int,
    total_ticks: int,
    global_programs: dict[str, int],
) -> dict[str, Any]:
    notes = track.notes
    if not notes:
        return {
            "index": track.index,
            "name": track.name,
            "notes": 0,
            "attacks": 0,
            "channels": sorted(track.channels),
            "programs_by_channel": {
                str(channel): track.programs.get(channel, global_programs.get(str(channel)))
                for channel in sorted(track.channels)
            },
            "metadata": track.metadata,
            "unmatched_note_ons": track.unmatched_note_ons,
        }

    attacks: dict[int, list[ParsedNote]] = defaultdict(list)
    for note in notes:
        attacks[note.start].append(note)
    attack_ticks = sorted(attacks)
    attack_pitches = [max(note.pitch for note in attacks[tick]) for tick in attack_ticks]
    durations = [(note.end - note.start) / ppq for note in notes]
    velocities = [note.velocity for note in notes]
    percussion_notes = sum(note.channel == 9 for note in notes)
    is_percussion = percussion_notes / len(notes) >= 0.8
    polyphonic_attacks = sum(len(group) > 1 for group in attacks.values())
    tolerance = max(1, ppq // 48)

    active_ends: list[int] = []
    overlapping_attacks = 0
    max_polyphony = 0
    for tick in attack_ticks:
        while active_ends and active_ends[0] <= tick:
            heapq.heappop(active_ends)
        if active_ends:
            overlapping_attacks += 1
        for note in attacks[tick]:
            heapq.heappush(active_ends, note.end)
        max_polyphony = max(max_polyphony, len(active_ends))

    first_bar = attack_ticks[0] // bar_ticks
    last_bar = attack_ticks[-1] // bar_ticks
    bar_counts = Counter(tick // bar_ticks for tick in attack_ticks)
    attacks_per_bar = [bar_counts[index] for index in range(first_bar, last_bar + 1)]
    density_mean = fmean(attacks_per_bar)
    density_stdev = pstdev(attacks_per_bar) if len(attacks_per_bar) > 1 else 0.0
    phase_histogram = [0] * 16
    bar_patterns: list[tuple[int, ...]] = []
    for tick in attack_ticks:
        phase = min(15, int((tick % bar_ticks) * 16 / bar_ticks))
        phase_histogram[phase] += 1
    for bar_index in sorted(bar_counts):
        phases = tuple(
            min(15, int((tick % bar_ticks) * 16 / bar_ticks))
            for tick in attack_ticks
            if tick // bar_ticks == bar_index
        )
        bar_patterns.append(phases)
    pattern_counts = Counter(bar_patterns)
    repeated_bars = sum(1 for pattern in bar_patterns if pattern_counts[pattern] > 1)
    bars_in_file = max(1, math.ceil(total_ticks / bar_ticks))

    rest_gaps: list[float] = []
    gesture_attack_counts: list[int] = []
    current_gesture_attacks = 1
    for index in range(1, len(attack_ticks)):
        previous_end = max(note.end for note in attacks[attack_ticks[index - 1]])
        gap = max(0, attack_ticks[index] - previous_end) / ppq
        rest_gaps.append(gap)
        if gap >= (tactus_ticks / ppq) * 0.5:
            gesture_attack_counts.append(current_gesture_attacks)
            current_gesture_attacks = 1
        else:
            current_gesture_attacks += 1
    gesture_attack_counts.append(current_gesture_attacks)

    intervals = [
        attack_pitches[index] - attack_pitches[index - 1]
        for index in range(1, len(attack_pitches))
    ]
    nonzero_signs = [1 if interval > 0 else -1 for interval in intervals if interval]
    direction_changes = sum(
        nonzero_signs[index] != nonzero_signs[index - 1]
        for index in range(1, len(nonzero_signs))
    )
    residuals = [
        _grid_residual(tick, max(1, ppq // 4)) / ppq for tick in attack_ticks
    ]
    pitch_values = [note.pitch for note in notes if note.channel != 9]
    return {
        "index": track.index,
        "name": track.name,
        "notes": len(notes),
        "attacks": len(attack_ticks),
        "channels": sorted(track.channels),
        "programs_by_channel": {
            str(channel): track.programs.get(channel, global_programs.get(str(channel)))
            for channel in sorted(track.channels)
        },
        "metadata": track.metadata,
        "unmatched_note_ons": track.unmatched_note_ons,
        "is_percussion": is_percussion,
        "pitch_range": [min(pitch_values), max(pitch_values)] if pitch_values else None,
        "median_pitch": _round(median(pitch_values)) if pitch_values else None,
        "average_velocity": _round(fmean(velocities)),
        "polyphonic_attack_ratio": _round(polyphonic_attacks / len(attacks)),
        "monophonic_attack_ratio": _round(1.0 - polyphonic_attacks / len(attacks)),
        "overlapping_attack_ratio": _round(overlapping_attacks / len(attacks)),
        "max_polyphony": max_polyphony,
        "duration_beats": {
            **(_numeric_summary(durations) or {}),
            "histogram": _duration_histogram(durations),
        },
        "attacks_per_bar": {
            **(_numeric_summary(attacks_per_bar) or {}),
            "coefficient_of_variation": _round(density_stdev / density_mean)
            if density_mean
            else 0.0,
        },
        "metrical_placement": {
            "bar_downbeat_ratio": _round(
                sum(_near_grid(tick, bar_ticks, tolerance) for tick in attack_ticks)
                / len(attack_ticks)
            ),
            "tactus_ratio": _round(
                sum(_near_grid(tick, tactus_ticks, tolerance) for tick in attack_ticks)
                / len(attack_ticks)
            ),
            "phase_histogram_16": phase_histogram,
            "median_sixteenth_grid_residual_beats": _round(median(residuals)),
            "p90_sixteenth_grid_residual_beats": _round(_quantile(residuals, 0.9)),
        },
        "bar_pattern": {
            "span_bars": last_bar - first_bar + 1,
            "nonempty_bars": len(bar_counts),
            "file_bar_coverage": _round(len(bar_counts) / bars_in_file),
            "unique_patterns": len(pattern_counts),
            "repeated_bar_ratio": _round(repeated_bars / len(bar_patterns))
            if bar_patterns
            else 0.0,
        },
        "breathing": {
            "rest_gap_beats": _numeric_summary(rest_gaps),
            "gaps_at_least_half_tactus": sum(
                gap >= (tactus_ticks / ppq) * 0.5 for gap in rest_gaps
            ),
            "gaps_at_least_one_tactus": sum(
                gap >= tactus_ticks / ppq for gap in rest_gaps
            ),
            "gesture_attack_counts": _numeric_summary(gesture_attack_counts),
        },
        "contour": {
            "same_pitch_ratio": _round(
                sum(value == 0 for value in intervals) / len(intervals)
            )
            if intervals
            else 0.0,
            "pitch_change_ratio": _round(
                sum(value != 0 for value in intervals) / len(intervals)
            )
            if intervals
            else 0.0,
            "step_ratio": _round(
                sum(0 < abs(value) <= 2 for value in intervals) / len(intervals)
            )
            if intervals
            else 0.0,
            "semitone_motion_ratio": _round(
                sum(abs(value) == 1 for value in intervals) / len(intervals)
            )
            if intervals
            else 0.0,
            "leap_ratio": _round(sum(abs(value) > 5 for value in intervals) / len(intervals))
            if intervals
            else 0.0,
            "direction_change_ratio": _round(direction_changes / (len(nonzero_signs) - 1))
            if len(nonzero_signs) > 1
            else 0.0,
        },
        "motif_recurrence": _motif_recurrence(attack_ticks, attack_pitches, ppq),
        "_attack_ticks": attack_ticks,
    }


def _name_has(name: str, terms: Sequence[str]) -> bool:
    lowered = name.casefold()
    return any(term in lowered for term in terms)


def _suggest_tracks(track_profiles: Sequence[dict[str, Any]]) -> dict[str, Any]:
    foreground: list[tuple[float, int]] = []
    bass: list[tuple[float, int]] = []
    drums: list[tuple[int, int]] = []
    for track in track_profiles:
        if not track.get("notes"):
            continue
        if track.get("is_percussion"):
            drums.append((track["notes"], track["index"]))
            continue
        mono = float(track.get("monophonic_attack_ratio", 0.0))
        median_pitch = float(track.get("median_pitch") or 0.0)
        overlap = float(track.get("overlapping_attack_ratio", 0.0))
        coverage = float(track.get("bar_pattern", {}).get("file_bar_coverage", 0.0))
        attacks_per_bar = float(track.get("attacks_per_bar", {}).get("mean", 0.0))
        name = str(track.get("name", ""))
        foreground_hint = 1.0 if _name_has(
            name,
            ["melody", "lead", "solo", "sax", "trumpet", "flute", "clarinet", "vocal", "horn"],
        ) else 0.0
        bass_hint = 1.0 if _name_has(name, ["bass", "contrabass", "upright"]) else 0.0
        register = max(0.0, min(1.0, (median_pitch - 45.0) / 27.0))
        density_fit = max(0.0, 1.0 - max(0.0, attacks_per_bar - 10.0) / 10.0)
        foreground_score = (
            0.35 * mono
            + 0.2 * register
            + 0.3 * foreground_hint
            + 0.15 * coverage
            + 0.1 * density_fit
            - 0.45 * overlap
            - 0.4 * bass_hint
        )
        bass_register = max(0.0, min(1.0, (60.0 - median_pitch) / 24.0))
        bass_score = 0.55 * mono + 0.35 * bass_register + 0.4 * bass_hint
        foreground.append((foreground_score, track["index"]))
        bass.append((bass_score, track["index"]))
    foreground.sort(reverse=True)
    bass.sort(reverse=True)
    drums.sort(reverse=True)
    foreground_index = foreground[0][1] if foreground else None
    bass_index = next(
        (index for _, index in bass if index != foreground_index),
        None,
    )
    return {
        "foreground": foreground_index,
        "bass": bass_index,
        "drums": drums[0][1] if drums else None,
        "foreground_candidates": [
            {"track": index, "score": _round(score)}
            for score, index in foreground[:3]
        ],
        "bass_candidates": [
            {"track": index, "score": _round(score)} for score, index in bass[:3]
        ],
    }


def _interaction(
    foreground: dict[str, Any] | None,
    other: dict[str, Any] | None,
    ppq: int,
) -> float | None:
    if not foreground or not other:
        return None
    foreground_ticks = foreground.get("_attack_ticks", [])
    other_ticks = other.get("_attack_ticks", [])
    if not foreground_ticks or not other_ticks:
        return None
    tolerance = max(1, ppq // 48)
    shared = 0
    other_index = 0
    for tick in foreground_ticks:
        while other_index + 1 < len(other_ticks) and other_ticks[other_index] < tick - tolerance:
            other_index += 1
        candidates = other_ticks[max(0, other_index - 1) : other_index + 2]
        shared += any(abs(tick - candidate) <= tolerance for candidate in candidates)
    return _round(shared / len(foreground_ticks))


def _public_track(track: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in track.items() if not key.startswith("_")}


def profile_midi(
    path: str | Path,
    *,
    foreground_track: int | None = None,
    bass_track: int | None = None,
    drums_track: int | None = None,
) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    midi = MidiFile(source)
    inspection = inspect_midi(source)
    parsed_tracks, metadata = _parse_tracks(midi)
    timeline = _timeline(midi)
    first_meter = timeline["meters"][0]
    numerator = int(first_meter["numerator"])
    denominator = int(first_meter["denominator"])
    bar_beats = numerator * 4.0 / denominator
    bar_ticks = max(1, round(midi.ticks_per_beat * bar_beats))
    compound = numerator > 3 and numerator % 3 == 0 and denominator == 8
    tactus_beats = 1.5 if compound else 1.0
    tactus_ticks = max(1, round(midi.ticks_per_beat * tactus_beats))
    tracks = [
        _track_profile(
            track,
            ppq=midi.ticks_per_beat,
            bar_ticks=bar_ticks,
            tactus_ticks=tactus_ticks,
            total_ticks=inspection["duration_ticks"],
            global_programs=timeline["programs_by_channel"],
        )
        for track in parsed_tracks
    ]
    suggestions = _suggest_tracks(tracks)
    for role, override in [
        ("foreground", foreground_track),
        ("bass", bass_track),
        ("drums", drums_track),
    ]:
        if override is not None:
            selected = next(
                (track for track in tracks if track["index"] == override),
                None,
            )
            if selected is None or not selected.get("notes"):
                raise ValueError(f"Track {override} cannot be used as {role}.")
            if role in {"foreground", "bass"} and selected.get("is_percussion"):
                raise ValueError(f"Percussion track {override} cannot be used as {role}.")
            suggestions[role] = override
    by_index = {track["index"]: track for track in tracks}
    foreground = by_index.get(suggestions["foreground"])
    bass = by_index.get(suggestions["bass"])
    drums = by_index.get(suggestions["drums"])

    issues: list[dict[str, str]] = []
    if midi.type != 1:
        issues.append(
            {
                "severity": "warning",
                "code": "non_type_1",
                "message": "Track-level arrangement analysis is strongest with Type 1 MIDI.",
            }
        )
    if inspection["musical_tracks"] < 3:
        issues.append(
            {
                "severity": "warning",
                "code": "limited_track_separation",
                "message": (
                    "Fewer than three tracks contain notes; arrangement-role "
                    "inference may be weak."
                ),
            }
        )
    if inspection["duration_seconds"] < 30:
        issues.append(
            {
                "severity": "warning",
                "code": "short_reference",
                "message": "The file is too short for reliable long-form comparison.",
            }
        )
    if any(track.unmatched_note_ons for track in parsed_tracks):
        issues.append(
            {
                "severity": "warning",
                "code": "unmatched_note_on",
                "message": "At least one note-on event has no matching note-off event.",
            }
        )
    if first_meter.get("assumed"):
        issues.append(
            {
                "severity": "info",
                "code": "assumed_meter",
                "message": "No time signature was found; 4/4 was assumed for descriptive metrics.",
            }
        )
    if not metadata:
        issues.append(
            {
                "severity": "info",
                "code": "missing_metadata",
                "message": "No descriptive metadata was found inside the file.",
            }
        )
    structurally_usable = bool(inspection["notes"] and foreground)
    arrangement_usable = bool(
        structurally_usable and midi.type == 1 and inspection["musical_tracks"] >= 3
    )
    foreground_usable = bool(
        arrangement_usable
        and foreground
        and foreground.get("attacks", 0) >= 16
        and foreground.get("bar_pattern", {}).get("file_bar_coverage", 0.0) >= 0.2
        and foreground.get("overlapping_attack_ratio", 1.0) <= 0.3
        and foreground.get("attacks_per_bar", {}).get("mean", 100.0) <= 12.0
    )
    if arrangement_usable and not foreground_usable:
        issues.append(
            {
                "severity": "warning",
                "code": "foreground_not_isolated",
                "message": (
                    "No clean foreground line was inferred; use this file for "
                    "arrangement evidence or select a track manually."
                ),
            }
        )
    interaction = {
        "foreground_with_bass_attack_ratio": _interaction(foreground, bass, midi.ticks_per_beat),
        "foreground_with_drums_attack_ratio": _interaction(foreground, drums, midi.ticks_per_beat),
    }
    return {
        "schema_version": "1.0",
        "kind": "descriptive_midi_profile",
        "path": str(source),
        "disclaimer": "Descriptive evidence only; this is not a musical quality score.",
        "file": {
            key: inspection[key]
            for key in [
                "format",
                "tracks",
                "musical_tracks",
                "ppq",
                "duration_ticks",
                "duration_seconds",
                "notes",
            ]
        },
        "timeline": {
            **timeline,
            "primary_meter": {
                "numerator": numerator,
                "denominator": denominator,
                "bar_beats": _round(bar_beats),
                "tactus_beats": _round(tactus_beats),
            },
        },
        "metadata": metadata,
        "suggested_tracks": suggestions,
        "interaction": interaction,
        "quality_gate": {
            "structurally_usable": structurally_usable,
            "arrangement_reference_usable": arrangement_usable,
            "foreground_reference_usable": foreground_usable,
            "issues": issues,
        },
        "tracks": [_public_track(track) for track in tracks],
    }


def expand_midi_inputs(paths: Sequence[str | Path]) -> list[Path]:
    expanded: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if path.is_dir():
            expanded.extend(sorted(path.glob("*.mid")))
            expanded.extend(sorted(path.glob("*.midi")))
        else:
            expanded.append(path)
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in expanded:
        if path not in seen:
            unique.append(path)
            seen.add(path)
    return unique


def _selected_track(profile: dict[str, Any], role: str = "foreground") -> dict[str, Any] | None:
    index = profile["suggested_tracks"].get(role)
    return next((track for track in profile["tracks"] if track["index"] == index), None)


def _metric(profile: dict[str, Any], path: str) -> float | None:
    value: Any = profile
    for part in path.split("."):
        if part == "foreground":
            value = _selected_track(profile)
        elif value is None or not isinstance(value, dict):
            return None
        else:
            value = value.get(part)
    if isinstance(value, (int, float)):
        return float(value)
    return None


PROFILE_METRICS = {
    "duration_seconds": "file.duration_seconds",
    "musical_tracks": "file.musical_tracks",
    "foreground_attacks_per_bar": "foreground.attacks_per_bar.mean",
    "foreground_density_variation": "foreground.attacks_per_bar.coefficient_of_variation",
    "foreground_tactus_ratio": "foreground.metrical_placement.tactus_ratio",
    "foreground_median_duration_beats": "foreground.duration_beats.median",
    "foreground_repeated_bar_ratio": "foreground.bar_pattern.repeated_bar_ratio",
    "foreground_motif_recurrence": "foreground.motif_recurrence.repeated_window_ratio",
    "foreground_same_pitch_ratio": "foreground.contour.same_pitch_ratio",
    "foreground_pitch_change_ratio": "foreground.contour.pitch_change_ratio",
    "foreground_step_ratio": "foreground.contour.step_ratio",
    "foreground_leap_ratio": "foreground.contour.leap_ratio",
    "foreground_direction_change_ratio": "foreground.contour.direction_change_ratio",
    "foreground_with_bass_attack_ratio": "interaction.foreground_with_bass_attack_ratio",
    "foreground_with_drums_attack_ratio": "interaction.foreground_with_drums_attack_ratio",
}


def aggregate_profiles(profiles: Sequence[dict[str, Any]]) -> dict[str, Any]:
    arrangement_usable = [
        profile
        for profile in profiles
        if profile["quality_gate"]["arrangement_reference_usable"]
    ]
    foreground_usable = [
        profile
        for profile in profiles
        if profile["quality_gate"]["foreground_reference_usable"]
    ]
    metrics: dict[str, Any] = {}
    for name, path in PROFILE_METRICS.items():
        pool = (
            foreground_usable
            if path.startswith("foreground.") or path.startswith("interaction.")
            else arrangement_usable
        )
        values = [
            value for profile in pool if (value := _metric(profile, path)) is not None
        ]
        metrics[name] = _numeric_summary(values)
    return {
        "files": len(profiles),
        "arrangement_references": len(arrangement_usable),
        "foreground_references": len(foreground_usable),
        "excluded": [
            profile["path"]
            for profile in profiles
            if not profile["quality_gate"]["arrangement_reference_usable"]
        ],
        "foreground_excluded": [
            profile["path"]
            for profile in profiles
            if not profile["quality_gate"]["foreground_reference_usable"]
        ],
        "metrics": metrics,
    }


def profile_midis(paths: Sequence[str | Path]) -> dict[str, Any]:
    expanded = expand_midi_inputs(paths)
    if not expanded:
        raise ValueError("No MIDI files were found.")
    profiles = [profile_midi(path) for path in expanded]
    return {
        "schema_version": "1.0",
        "kind": "midi_profile_collection",
        "disclaimer": (
            "Reference ranges describe this collection; they do not define "
            "musical quality."
        ),
        "aggregate": aggregate_profiles(profiles),
        "profiles": profiles,
    }


def benchmark_midi(
    target: str | Path,
    references: Sequence[str | Path],
    *,
    target_foreground_track: int | None = None,
    target_bass_track: int | None = None,
    target_drums_track: int | None = None,
) -> dict[str, Any]:
    target_profile = profile_midi(
        target,
        foreground_track=target_foreground_track,
        bass_track=target_bass_track,
        drums_track=target_drums_track,
    )
    reference_paths = expand_midi_inputs(references)
    if not reference_paths:
        raise ValueError("No reference MIDI files were found.")
    reference_profiles = [profile_midi(path) for path in reference_paths]
    usable = [
        profile
        for profile in reference_profiles
        if profile["quality_gate"]["arrangement_reference_usable"]
    ]
    if not usable:
        raise ValueError("No arrangement-usable reference MIDI files were found.")
    foreground_usable = [
        profile
        for profile in reference_profiles
        if profile["quality_gate"]["foreground_reference_usable"]
    ]
    comparisons: dict[str, Any] = {}
    for name, path in PROFILE_METRICS.items():
        target_value = _metric(target_profile, path)
        pool = (
            foreground_usable
            if path.startswith("foreground.") or path.startswith("interaction.")
            else usable
        )
        reference_values = [
            value for profile in pool if (value := _metric(profile, path)) is not None
        ]
        summary = _numeric_summary(reference_values)
        if target_value is None or summary is None:
            continue
        if target_value < float(summary["min"]):
            position = "below_reference_range"
        elif target_value > float(summary["max"]):
            position = "above_reference_range"
        else:
            position = "within_reference_range"
        comparisons[name] = {
            "target": _round(target_value),
            "reference": summary,
            "position": position,
        }
    return {
        "schema_version": "1.0",
        "kind": "reference_relative_midi_benchmark",
        "target": target_profile,
        "references": {
            "provided": len(reference_profiles),
            "used": len(usable),
            "foreground_used": len(foreground_usable),
            "excluded": [
                profile["path"]
                for profile in reference_profiles
                if not profile["quality_gate"]["arrangement_reference_usable"]
            ],
        },
        "comparisons": comparisons,
        "interpretation": [
            "Treat out-of-range values as listening prompts, not defects.",
            "Confirm foreground-track inference before drawing melodic conclusions.",
            "Compare files rendered through the same SoundFont and loudness path.",
        ],
    }

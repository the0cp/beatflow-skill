# SPDX-License-Identifier: GPL-3.0-only
"""Hard-contract validation for BeatFlow compositions."""

from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from typing import Literal

from .composition_models import BeatTime, ChordEvent, Composition, DrumEvent, PitchedEvent
from .harmony_utils import parse_chord_symbol
from .validation import Issue, ValidationReport, report


def _duplicates(values: list[str]) -> set[str]:
    return {value for value, count in Counter(values).items() if count > 1}


def _representable(value: BeatTime, ppq: int) -> bool:
    return (value.numerator * ppq) % value.denominator == 0


def _active_harmony(section, onset: Fraction):
    return next(
        (
            span
            for span in section.harmony
            if span.onset.fraction <= onset < span.onset.fraction + span.duration.fraction
        ),
        None,
    )


def id_collections(composition: Composition) -> dict[str, list]:
    return {
        "tracks": composition.tracks,
        "voices": composition.voices,
        "sections": composition.sections,
        "timeline": composition.timeline,
        "interactions": composition.interactions,
        "counterpoint": composition.counterpoint,
        "themes": composition.themes,
        "thematic_relations": composition.thematic_relations,
        "segments": [s for section in composition.sections for s in section.segments],
        "phrases": [p for section in composition.sections for p in section.phrases],
        "phrase_stages": [s for section in composition.sections for s in section.phrase_stages],
        "arrivals": [a for section in composition.sections for a in section.arrivals],
        "silences": [s for section in composition.sections for s in section.silences],
    }


def validate_composition(composition: Composition) -> ValidationReport:
    """Validate only invariants needed for safe, deterministic realization."""

    issues: list[Issue] = []

    def add(
        code: str,
        path: str,
        message: str,
        hint: str | None = None,
        severity: Literal["error", "warning"] = "error",
    ) -> None:
        issues.append(
            Issue(
                severity=severity,
                code=code,
                path=path,
                message=message,
                hint=hint,
            )
        )

    tracks = {item.id: item for item in composition.tracks}
    voices = {item.id: item for item in composition.voices}
    sections = {item.id: item for item in composition.sections}
    occurrences = {item.id: item for item in composition.timeline}
    themes = {item.id: item for item in composition.themes}
    segments_by_section = {
        section.id: {segment.id: segment for segment in section.segments}
        for section in composition.sections
    }

    collections = id_collections(composition)
    all_ids: list[str] = []
    for name, items in collections.items():
        ids = [item.id for item in items]
        all_ids.extend(ids)
        for duplicate in sorted(_duplicates(ids)):
            add("duplicate_id", name, f"ID '{duplicate}' is duplicated.")
    for duplicate in sorted(_duplicates(all_ids)):
        owners = [
            name
            for name, items in collections.items()
            if duplicate in {item.id for item in items}
        ]
        if len(owners) > 1:
            add(
                "global_id_collision",
                "/",
                f"ID '{duplicate}' is reused across: {', '.join(owners)}.",
            )

    channels = [
        track.channel
        for track in composition.tracks
        if track.channel is not None and not track.percussion
    ]
    for channel in sorted(_duplicates([str(item) for item in channels])):
        add(
            "duplicate_midi_channel",
            "tracks",
            f"Non-percussion MIDI channel {channel} is assigned more than once.",
        )

    used_tracks: set[str] = set()
    used_voices: set[str] = set()
    representable: list[tuple[str, BeatTime]] = []
    monophonic: defaultdict[
        tuple[str, str, str], list[tuple[Fraction, Fraction, str]]
    ] = defaultdict(list)

    for section_index, section in enumerate(composition.sections):
        base = f"sections[{section_index}]"
        section_end = composition.beats_per_bar_fraction * section.length_bars
        harmony_end = Fraction(0)
        for index, span in enumerate(section.harmony):
            path = f"{base}.harmony[{index}]"
            representable += [
                (f"{path}.onset", span.onset),
                (f"{path}.duration", span.duration),
            ]
            start = span.onset.fraction
            end = start + span.duration.fraction
            if start != harmony_end:
                add(
                    "harmony_gap_or_overlap",
                    path,
                    f"Harmony must be contiguous; expected beat {harmony_end}, got {start}.",
                )
            if end > section_end:
                add("harmony_out_of_bounds", path, "Harmony extends beyond its section.")
            try:
                parse_chord_symbol(span.symbol)
            except ValueError as exc:
                add("unsupported_chord", f"{path}.symbol", str(exc))
            harmony_end = end
        if section.harmony and harmony_end != section_end:
            add(
                "harmony_not_full_length",
                f"{base}.harmony",
                f"Harmony ends at beat {harmony_end}; section ends at {section_end}.",
            )

        phrase_ids = {phrase.id for phrase in section.phrases}
        for kind, objects in (
            ("phrases", section.phrases),
            ("phrase_stages", section.phrase_stages),
            ("silences", section.silences),
        ):
            for index, item in enumerate(objects):
                path = f"{base}.{kind}[{index}]"
                representable += [
                    (f"{path}.onset", item.onset),
                    (f"{path}.duration", item.duration),
                ]
                if item.onset.fraction + item.duration.fraction > section_end:
                    add("intent_out_of_bounds", path, "Declared intent extends beyond its section.")
                if hasattr(item, "phrase_id") and item.phrase_id not in phrase_ids:
                    add("missing_phrase", f"{path}.phrase_id", f"Unknown phrase '{item.phrase_id}'.")
        for index, arrival in enumerate(section.arrivals):
            path = f"{base}.arrivals[{index}]"
            representable.append((f"{path}.onset", arrival.onset))
            if arrival.onset.fraction > section_end:
                add("arrival_out_of_bounds", path, "Arrival falls beyond its section.")
            if arrival.phrase_id not in phrase_ids:
                add("missing_phrase", f"{path}.phrase_id", f"Unknown phrase '{arrival.phrase_id}'.")

        for segment_index, segment in enumerate(section.segments):
            path = f"{base}.segments[{segment_index}]"
            used_tracks.add(segment.track_id)
            if segment.track_id not in tracks:
                add("missing_track", f"{path}.track_id", f"Unknown track '{segment.track_id}'.")
                continue
            track = tracks[segment.track_id]
            if segment.voice_id is not None:
                used_voices.add(segment.voice_id)
                if segment.voice_id not in voices:
                    add("missing_voice", f"{path}.voice_id", f"Unknown voice '{segment.voice_id}'.")
            if segment.voice_id is not None and track.percussion:
                add("percussion_voice", f"{path}.voice_id", "Percussion segments cannot own pitched voices.")
            start = segment.start.fraction
            end = start + segment.duration.fraction
            representable += [
                (f"{path}.start", segment.start),
                (f"{path}.duration", segment.duration),
            ]
            if end > section_end:
                add("segment_out_of_bounds", path, "Segment extends beyond its section.")

            previous_pitched = False
            for event_index, event in enumerate(segment.events):
                event_path = f"{path}.events[{event_index}]"
                event_start = start + event.onset.fraction
                event_end = event_start + event.duration.fraction
                representable += [
                    (f"{event_path}.onset", event.onset),
                    (f"{event_path}.duration", event.duration),
                ]
                if event.onset.fraction + event.duration.fraction > segment.duration.fraction:
                    add("event_out_of_bounds", event_path, "Event extends beyond its segment.")
                if isinstance(event, DrumEvent) != track.percussion:
                    add(
                        "event_track_mismatch",
                        event_path,
                        "Drum events require percussion tracks and pitched events require pitched tracks.",
                    )
                if isinstance(event, PitchedEvent):
                    if event.target.basis == "relative" and not previous_pitched:
                        add("orphan_relative_pitch", event_path, "A relative pitch needs a preceding pitched event.")
                    if event.target.basis in {"chord", "chord_index", "next_chord"}:
                        harmony = _active_harmony(section, event_start)
                        if event.target.basis == "next_chord":
                            harmony = next(
                                (item for item in section.harmony if item.onset.fraction > event_start),
                                section.harmony[-1] if section.harmony else None,
                            )
                        if harmony is None:
                            add("missing_harmony", event_path, "Functional pitch has no active harmony.")
                        elif event.target.basis in {"chord", "next_chord"}:
                            try:
                                degrees = parse_chord_symbol(harmony.symbol).degrees
                                degree = ((int(event.target.degree) - 1) % 7) + 1
                                if degree not in degrees:
                                    add(
                                        "missing_chord_degree",
                                        f"{event_path}.target.degree",
                                        f"Chord '{harmony.symbol}' has no degree {event.target.degree}.",
                                    )
                            except ValueError:
                                pass
                    previous_pitched = True
                elif isinstance(event, ChordEvent):
                    harmony = _active_harmony(section, event_start)
                    if harmony is None:
                        add("missing_harmony", event_path, "Chord event has no active harmony.")
                    target = event.top_target
                    if target is not None and target.basis in {"chord", "chord_index", "next_chord"}:
                        target_harmony = harmony
                        if target.basis == "next_chord":
                            target_harmony = next(
                                (item for item in section.harmony if item.onset.fraction > event_start),
                                section.harmony[-1] if section.harmony else None,
                            )
                        if target_harmony is None:
                            add("missing_harmony", f"{event_path}.top_target", "Chord top target has no harmony.")
                        elif target.basis in {"chord", "next_chord"}:
                            try:
                                degree = ((int(target.degree) - 1) % 7) + 1
                                if degree not in parse_chord_symbol(target_harmony.symbol).degrees:
                                    add(
                                        "missing_chord_degree",
                                        f"{event_path}.top_target.degree",
                                        f"Chord '{target_harmony.symbol}' has no degree {target.degree}.",
                                    )
                            except ValueError:
                                pass
                    low = event.low if event.low is not None else track.register_low
                    high = event.high if event.high is not None else track.register_high
                    if target is not None and target.basis == "absolute" and not low <= int(target.midi) <= high:
                        add(
                            "chord_top_out_of_range",
                            f"{event_path}.top_target.midi",
                            f"Absolute chord top {target.midi} is outside voicing range {low}-{high}.",
                        )
                    previous_pitched = False
                elif not isinstance(event, DrumEvent):
                    previous_pitched = False
                if track.monophonic or segment.voice_id is not None:
                    owner = segment.voice_id or segment.track_id
                    monophonic[(section.id, owner, segment.id)].append(
                        (event_start, event_end, event_path)
                    )

    for intervals in monophonic.values():
        for left, right in zip(sorted(intervals), sorted(intervals)[1:]):
            if right[0] < left[1]:
                add("monophonic_overlap", right[2], "Events overlap in a monophonic stream.")

    for path, value in representable:
        if not _representable(value, composition.ppq):
            add(
                "unrepresentable_time",
                path,
                f"{value.numerator}/{value.denominator} beats cannot be represented at PPQ {composition.ppq}.",
            )

    for index, occurrence in enumerate(composition.timeline):
        path = f"timeline[{index}]"
        section = sections.get(occurrence.section_id)
        if section is None:
            add("missing_section", f"{path}.section_id", f"Unknown section '{occurrence.section_id}'.")
            continue
        segment_ids = {item.id for item in section.segments}
        for treatment_index, treatment in enumerate(occurrence.treatments):
            if treatment.segment_id not in segment_ids:
                add(
                    "missing_treated_segment",
                    f"{path}.treatments[{treatment_index}].segment_id",
                    f"Section '{section.id}' has no segment '{treatment.segment_id}'.",
                )

    for index, intent in enumerate(composition.interactions):
        if intent.section_id not in sections:
            add("missing_section", f"interactions[{index}].section_id", f"Unknown section '{intent.section_id}'.")

    for index, intent in enumerate(composition.counterpoint):
        path = f"counterpoint[{index}]"
        section = sections.get(intent.section_id)
        if section is None:
            add("missing_section", f"{path}.section_id", f"Unknown section '{intent.section_id}'.")
        for voice_id in intent.voice_ids:
            if voice_id not in voices:
                add("missing_voice", f"{path}.voice_ids", f"Unknown voice '{voice_id}'.")
            elif section and voice_id not in {item.voice_id for item in section.segments}:
                add("inactive_counterpoint_voice", f"{path}.voice_ids", f"Voice '{voice_id}' has no segment in section '{section.id}'.")
        if intent.profile == "common_practice_satb_v1" and all(
            voice_id in voices for voice_id in intent.voice_ids
        ):
            parts = [voices[voice_id].part for voice_id in intent.voice_ids]
            if parts != ["soprano", "alto", "tenor", "bass"]:
                add(
                    "satb_voice_order",
                    f"{path}.voice_ids",
                    "The SATB profile requires soprano, alto, tenor, bass order.",
                )

    def validate_span(span, path: str) -> None:
        section = sections.get(span.section_id)
        if section is None:
            add("missing_material_section", f"{path}.section_id", f"Unknown section '{span.section_id}'.")
            return
        segment = segments_by_section[section.id].get(span.segment_id)
        if segment is None:
            add("missing_material_segment", f"{path}.segment_id", f"Unknown segment '{span.segment_id}'.")
            return
        if span.occurrence_id is not None:
            occurrence = occurrences.get(span.occurrence_id)
            if occurrence is None or occurrence.section_id != section.id:
                add("invalid_material_occurrence", f"{path}.occurrence_id", "Occurrence does not play the span's section.")
        representable.extend([(f"{path}.onset", span.onset), (f"{path}.duration", span.duration)])
        for suffix, value in (("onset", span.onset), ("duration", span.duration)):
            if not _representable(value, composition.ppq):
                add(
                    "unrepresentable_time",
                    f"{path}.{suffix}",
                    f"{value.numerator}/{value.denominator} beats cannot be represented at PPQ {composition.ppq}.",
                )
        if (
            span.onset.fraction < segment.start.fraction
            or span.onset.fraction + span.duration.fraction
            > segment.start.fraction + segment.duration.fraction
        ):
            add("material_span_out_of_bounds", path, "Material span falls outside its segment.")

    for index, theme in enumerate(composition.themes):
        validate_span(theme.source, f"themes[{index}].source")
    for index, relation in enumerate(composition.thematic_relations):
        if relation.theme_id not in themes:
            add("missing_relation_theme", f"thematic_relations[{index}].theme_id", f"Unknown theme '{relation.theme_id}'.")
        validate_span(relation.target, f"thematic_relations[{index}].target")

    duration_beats = sum(
        composition.beats_per_bar_fraction * sections[item.section_id].length_bars
        for item in composition.timeline
        if item.section_id in sections
    )
    return report(
        issues,
        duration_beats=float(duration_beats),
        duration_seconds=float(duration_beats) * 60.0 / composition.bpm,
        tracks=len(composition.tracks),
        voices=len(composition.voices),
        sections=len(composition.sections),
        occurrences=len(composition.timeline),
        used_tracks=len(used_tracks),
        used_voices=len(used_voices),
    )

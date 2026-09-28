# SPDX-License-Identifier: GPL-3.0-only
"""Descriptive checks for declared theme sources and transformations."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from typing import Any

from .composition_models import Composition, MaterialSpan
from .diagnostic_models import DiagnosticIssue, DiagnosticLocation
from .realized_score import RealizedNote, RealizedScore


@dataclass(frozen=True)
class ThematicAnalysis:
    issues: tuple[DiagnosticIssue, ...]
    metrics: dict[str, Any]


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


def _material_line(
    score: RealizedScore,
    span: MaterialSpan,
) -> list[RealizedNote]:
    candidates = [
        segment
        for segment in score.segments
        if segment.section_id == span.section_id
        and segment.segment_id == span.segment_id
        and (
            span.occurrence_id is None
            or segment.occurrence_id == span.occurrence_id
        )
    ]
    if not candidates:
        return []
    segment = min(candidates, key=lambda item: item.occurrence_index)
    start = span.onset.fraction
    end = start + span.duration.fraction
    by_onset: dict[Fraction, RealizedNote] = {}
    for note in segment.notes:
        if note.event_type != "pitched" or not start <= note.local_onset < end:
            continue
        current = by_onset.get(note.local_onset)
        if current is None or note.pitch > current.pitch:
            by_onset[note.local_onset] = note
    return [by_onset[onset] for onset in sorted(by_onset)]


def _intervals(notes: list[RealizedNote]) -> list[int]:
    return [
        notes[index].pitch - notes[index - 1].pitch
        for index in range(1, len(notes))
    ]


def _rhythm(notes: list[RealizedNote]) -> tuple[tuple[Fraction, Fraction], ...]:
    if not notes:
        return ()
    origin = notes[0].local_onset
    return tuple(
        (note.local_onset - origin, note.duration)
        for note in notes
    )


def _jaccard(left: set[Any], right: set[Any]) -> float:
    return round(len(left & right) / max(1, len(left | right)), 4)


def _normalized_rhythm(
    notes: list[RealizedNote],
) -> set[tuple[float, float]]:
    if not notes:
        return set()
    start = notes[0].local_onset
    end = max(note.local_end for note in notes)
    span = end - start
    if span <= 0:
        return set()
    return {
        (
            round(float((note.local_onset - start) / span), 4),
            round(float(note.duration / span), 4),
        )
        for note in notes
    }


def _time_scale(
    source: list[RealizedNote],
    target: list[RealizedNote],
) -> tuple[float | None, bool]:
    if len(source) != len(target) or not source:
        return None, False
    source_rhythm = _rhythm(source)
    target_rhythm = _rhythm(target)
    ratios: list[float] = []
    for (source_onset, source_duration), (
        target_onset,
        target_duration,
    ) in zip(source_rhythm, target_rhythm, strict=True):
        if source_onset:
            ratios.append(float(target_onset / source_onset))
        if source_duration:
            ratios.append(float(target_duration / source_duration))
    if not ratios:
        return None, False
    factor = median(ratios)
    consistent = max(abs(value - factor) for value in ratios) <= 0.05
    return round(factor, 4), consistent


def _contains_sequence(source: list[int], target: list[int]) -> bool:
    if not target or len(target) > len(source):
        return False
    width = len(target)
    return any(
        source[index : index + width] == target
        for index in range(len(source) - width + 1)
    )


def analyze_thematic_relations(
    composition: Composition,
    score: RealizedScore,
) -> ThematicAnalysis:
    if not composition.themes and not composition.thematic_relations:
        return ThematicAnalysis(issues=(), metrics={})

    themes = {theme.id: theme for theme in composition.themes}
    issues: list[DiagnosticIssue] = []
    metrics: dict[str, Any] = {}

    for relation in composition.thematic_relations:
        theme = themes[relation.theme_id]
        source = _material_line(score, theme.source)
        target = _material_line(score, relation.target)
        source_intervals = _intervals(source)
        target_intervals = _intervals(target)
        shared_intervals = min(len(source_intervals), len(target_intervals))
        interval_similarity = round(
            sum(
                source_intervals[index] == target_intervals[index]
                for index in range(shared_intervals)
            )
            / max(1, max(len(source_intervals), len(target_intervals))),
            4,
        )
        inverted_similarity = round(
            sum(
                source_intervals[index] == -target_intervals[index]
                for index in range(shared_intervals)
            )
            / max(1, max(len(source_intervals), len(target_intervals))),
            4,
        )
        rhythm_similarity = _jaccard(
            _normalized_rhythm(source),
            _normalized_rhythm(target),
        )
        rhythm_exact = _rhythm(source) == _rhythm(target)
        same_length = len(source) == len(target) and bool(source)
        pitch_offsets = (
            [target[index].pitch - source[index].pitch for index in range(len(source))]
            if same_length
            else []
        )
        constant_offset = bool(pitch_offsets) and len(set(pitch_offsets)) == 1
        time_scale, scale_consistent = _time_scale(source, target)

        relation_kind = relation.relation
        if relation_kind in {"statement", "exact"}:
            observed = (
                same_length
                and rhythm_exact
                and all(offset == 0 for offset in pitch_offsets)
            )
        elif relation_kind == "transposed":
            observed = (
                same_length
                and rhythm_exact
                and constant_offset
                and pitch_offsets[0] != 0
            )
        elif relation_kind == "inverted":
            observed = (
                same_length
                and rhythm_exact
                and inverted_similarity == 1.0
            )
        elif relation_kind == "augmented":
            observed = (
                same_length
                and interval_similarity == 1.0
                and scale_consistent
                and time_scale is not None
                and time_scale > 1.05
            )
        elif relation_kind == "diminished":
            observed = (
                same_length
                and interval_similarity == 1.0
                and scale_consistent
                and time_scale is not None
                and time_scale < 0.95
            )
        elif relation_kind == "fragmented":
            observed = (
                1 < len(target) < len(source)
                and _contains_sequence(source_intervals, target_intervals)
            )
        elif relation_kind == "varied":
            observed = max(
                interval_similarity,
                inverted_similarity,
                rhythm_similarity,
            ) >= 0.5
        else:
            observed = True

        relation_metrics = {
            "theme_id": theme.id,
            "relation": relation_kind,
            "observed": observed,
            "source_attacks": len(source),
            "target_attacks": len(target),
            "interval_similarity": interval_similarity,
            "inverted_interval_similarity": inverted_similarity,
            "normalized_rhythm_similarity": rhythm_similarity,
            "rhythm_exact": rhythm_exact,
            "constant_pitch_offset": pitch_offsets[0]
            if constant_offset
            else None,
            "time_scale": time_scale,
            "time_scale_consistent": scale_consistent,
        }
        metrics[relation.id] = relation_metrics

        locations = []
        seen = set()
        for note in [*source, *target]:
            location = _location(note)
            identity = (
                location.path,
                location.occurrence_id,
                location.voice_id,
            )
            if identity in seen:
                continue
            seen.add(identity)
            locations.append(location)
            if len(locations) >= 12:
                break

        if not source or not target:
            issues.append(
                DiagnosticIssue(
                    severity="info",
                    dimension="development",
                    code="thematic_relation_unobservable",
                    message=(
                        f"Thematic relation '{relation.id}' cannot be observed "
                        "in an active timeline occurrence."
                    ),
                    evidence=relation_metrics,
                    suggestion=(
                        "Enable the referenced material or revise the declared "
                        "source and target spans."
                    ),
                    locations=locations,
                )
            )
        elif not observed:
            issues.append(
                DiagnosticIssue(
                    severity="warning",
                    dimension="development",
                    code="thematic_relation_not_observed",
                    message=(
                        f"Thematic relation '{relation.id}' is declared as "
                        f"'{relation_kind}', but the realized material does "
                        "not preserve that relationship."
                    ),
                    evidence=relation_metrics,
                    suggestion=(
                        relation.description
                        or (
                            "Revise the literal target material or change "
                            "the declared relationship."
                        )
                    ),
                    locations=locations,
                )
            )

    return ThematicAnalysis(issues=tuple(issues), metrics=metrics)

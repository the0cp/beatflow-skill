# SPDX-License-Identifier: GPL-3.0-only
"""Evidence-first diagnostics for explicit Composition contracts."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from typing import Any

from .composition_compiler import CompositionCompileError, realize_composition
from .composition_models import Composition
from .composition_validation import validate_composition
from .counterpoint_diagnostics import analyze_counterpoint
from .diagnostic_models import DiagnosticIssue, DiagnosticLocation, DiagnosticReport
from .thematic_diagnostics import analyze_thematic_relations


def _text(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _overlap(left: tuple[Fraction, Fraction], right: tuple[Fraction, Fraction]) -> Fraction:
    return max(Fraction(0), min(left[1], right[1]) - max(left[0], right[0]))


def _merged(spans: list[tuple[Fraction, Fraction]]) -> list[tuple[Fraction, Fraction]]:
    result: list[tuple[Fraction, Fraction]] = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def _activity(section) -> dict[str, list[tuple[Fraction, Fraction, str]]]:
    result: defaultdict[str, list[tuple[Fraction, Fraction, str]]] = defaultdict(list)
    for segment in section.segments:
        for event in segment.events:
            span = (
                segment.start.fraction + event.onset.fraction,
                segment.start.fraction + event.onset.fraction + event.duration.fraction,
                segment.id,
            )
            for function in segment.functions:
                result[function].append(span)
    return dict(result)


def _duration(spans: list[tuple[Fraction, Fraction]]) -> Fraction:
    return sum((end - start for start, end in _merged(spans)), Fraction(0))


def _intersection_duration(
    left: list[tuple[Fraction, Fraction]],
    right: list[tuple[Fraction, Fraction]],
) -> Fraction:
    return sum((_overlap(a, b) for a in _merged(left) for b in _merged(right)), Fraction(0))


def _loc(section_id: str, segment_id: str | None = None, onset: Fraction | None = None) -> list[DiagnosticLocation]:
    return [
        DiagnosticLocation(
            section_id=section_id,
            segment_id=segment_id,
            onset=_text(onset) if onset is not None else None,
        )
    ]


def diagnose_composition(composition: Composition) -> DiagnosticReport:
    """Check authored contracts; do not invent genre-wide quality rules."""

    validation = validate_composition(composition)
    if not validation.valid:
        issues = [
            DiagnosticIssue(
                severity="warning",
                dimension="structure",
                code=item.code,
                message=item.message,
                evidence={"path": item.path},
                suggestion=item.hint,
                locations=[DiagnosticLocation(path=item.path)],
            )
            for item in validation.issues
        ]
        return DiagnosticReport(
            structurally_valid=False,
            warnings=len(issues),
            infos=0,
            issues=issues,
            metrics={"validation": validation.model_dump(mode="json")},
        )

    issues: list[DiagnosticIssue] = []

    def warn(
        dimension: str,
        code: str,
        message: str,
        evidence: dict[str, Any],
        suggestion: str,
        locations: list[DiagnosticLocation] | None = None,
    ) -> None:
        issues.append(
            DiagnosticIssue(
                severity="warning",
                dimension=dimension,
                code=code,
                message=message,
                evidence=evidence,
                suggestion=suggestion,
                locations=locations or [],
            )
        )

    actual_seconds = validation.stats["duration_seconds"]
    if composition.target_duration_seconds is not None:
        delta = abs(actual_seconds - composition.target_duration_seconds)
        tolerance = max(2.0, composition.target_duration_seconds * 0.05)
        if delta > tolerance:
            warn(
                "form",
                "target_duration_miss",
                "The realized form misses its declared target duration.",
                {
                    "actual_seconds": round(actual_seconds, 4),
                    "target_seconds": composition.target_duration_seconds,
                    "delta_seconds": round(delta, 4),
                },
                "Adjust BPM, section lengths, or the timeline.",
            )

    sections = {section.id: section for section in composition.sections}
    section_activity = {section.id: _activity(section) for section in composition.sections}
    contract_metrics: dict[str, Any] = {
        "interactions": {},
        "silences": {},
        "phrases": {},
        "phrase_stages": {},
        "arrivals": {},
    }

    for intent in composition.interactions:
        activity = section_activity[intent.section_id]
        left = [(a, b) for a, b, _ in activity.get(intent.source, [])]
        right = [(a, b) for a, b, _ in activity.get(intent.target, [])]
        denominator = min(_duration(left), _duration(right))
        ratio = float(_intersection_duration(left, right) / denominator) if denominator else 0.0
        metrics = {
            "section_id": intent.section_id,
            "source": intent.source,
            "target": intent.target,
            "overlap": round(ratio, 4),
            "allowed": [intent.minimum_overlap, intent.maximum_overlap],
        }
        contract_metrics["interactions"][intent.id] = metrics
        if not intent.minimum_overlap <= ratio <= intent.maximum_overlap:
            warn(
                "interaction",
                "interaction_overlap_miss",
                f"Interaction '{intent.id}' falls outside its overlap contract.",
                {"scope_id": intent.id, **metrics},
                "Move or shorten events, or revise the declared overlap range.",
                _loc(intent.section_id),
            )

    for section in composition.sections:
        activity = section_activity[section.id]
        for silence in section.silences:
            window = (silence.onset.fraction, silence.onset.fraction + silence.duration.fraction)
            functions = silence.functions or list(activity)
            violations = [
                {"function": function, "segment_id": segment_id}
                for function in functions
                for start, end, segment_id in activity.get(function, [])
                if _overlap(window, (start, end))
            ]
            metrics = {"section_id": section.id, "violations": violations}
            contract_metrics["silences"][silence.id] = metrics
            if violations:
                warn(
                    "silence",
                    "declared_silence_occupied",
                    f"Silence '{silence.id}' contains authored activity.",
                    {"scope_id": silence.id, **metrics},
                    "Remove, shorten, or move the events that enter the silence.",
                    _loc(section.id, violations[0]["segment_id"], silence.onset.fraction),
                )

        for phrase in section.phrases:
            window = (phrase.onset.fraction, phrase.onset.fraction + phrase.duration.fraction)
            functions = phrase.functions or list(activity)
            spans = [
                (max(start, window[0]), min(end, window[1]))
                for function in functions
                for start, end, _ in activity.get(function, [])
                if _overlap(window, (start, end))
            ]
            longest = max((end - start for start, end in _merged(spans)), default=Fraction(0))
            metrics = {
                "section_id": section.id,
                "active_beats": round(float(_duration(spans)), 4),
                "longest_continuous_beats": round(float(longest), 4),
            }
            contract_metrics["phrases"][phrase.id] = metrics
            if phrase.max_continuous_beats and longest > phrase.max_continuous_beats.fraction:
                warn(
                    "phrase",
                    "phrase_continuity_exceeded",
                    f"Phrase '{phrase.id}' exceeds its continuous-activity budget.",
                    {"scope_id": phrase.id, **metrics},
                    "Create a breath or raise the explicit budget.",
                    _loc(section.id, onset=phrase.onset.fraction),
                )

        phrase_functions = {phrase.id: phrase.functions for phrase in section.phrases}
        for stage in section.phrase_stages:
            window = (stage.onset.fraction, stage.onset.fraction + stage.duration.fraction)
            functions = stage.functions or phrase_functions.get(stage.phrase_id) or list(activity)
            attacks: defaultdict[Fraction, int] = defaultdict(int)
            for segment in section.segments:
                if not set(functions) & set(segment.functions):
                    continue
                for event in segment.events:
                    onset = segment.start.fraction + event.onset.fraction
                    if window[0] <= onset < window[1]:
                        attacks[onset] += getattr(event, "notes", 1)
            count = sum(attacks.values())
            polyphonic = sum(value > 1 for value in attacks.values())
            metrics = {
                "section_id": section.id,
                "attacks": count,
                "polyphonic_attacks": polyphonic,
                "allowed_attacks": [stage.min_attacks, stage.max_attacks],
                "allowed_polyphonic_attacks": [stage.min_polyphonic_attacks, stage.max_polyphonic_attacks],
            }
            contract_metrics["phrase_stages"][stage.id] = metrics
            if not stage.min_attacks <= count <= stage.max_attacks:
                warn(
                    "phrase",
                    "phrase_stage_attack_budget_miss",
                    f"Phrase stage '{stage.id}' misses its attack budget.",
                    {"scope_id": stage.id, **metrics},
                    "Revise the stage events or its explicit attack bounds.",
                    _loc(section.id, onset=stage.onset.fraction),
                )
            if not stage.min_polyphonic_attacks <= polyphonic <= stage.max_polyphonic_attacks:
                warn(
                    "phrase",
                    "phrase_stage_polyphony_budget_miss",
                    f"Phrase stage '{stage.id}' misses its polyphonic-attack budget.",
                    {"scope_id": stage.id, **metrics},
                    "Revise chord attacks or the explicit polyphony bounds.",
                    _loc(section.id, onset=stage.onset.fraction),
                )

        for arrival in section.arrivals:
            phrase = next(item for item in section.phrases if item.id == arrival.phrase_id)
            phrase_end = phrase.onset.fraction + phrase.duration.fraction
            functions = arrival.functions or phrase.functions or list(activity)
            spans = [
                (start, end, segment_id)
                for function in functions
                for start, end, segment_id in activity.get(function, [])
            ]
            sounding = [item for item in spans if item[0] <= arrival.onset.fraction < item[1]]
            hold = max((end - arrival.onset.fraction for _, end, _ in sounding), default=Fraction(0))
            post_attacks = sum(arrival.onset.fraction < start < phrase_end for start, _, _ in spans)
            metrics = {
                "section_id": section.id,
                "hold_beats": round(float(hold), 4),
                "post_attacks": post_attacks,
                "max_post_attacks": arrival.max_post_attacks,
            }
            contract_metrics["arrivals"][arrival.id] = metrics
            if arrival.min_hold and hold < arrival.min_hold.fraction:
                warn(
                    "arrival",
                    "arrival_hold_too_short",
                    f"Arrival '{arrival.id}' does not sustain for its minimum hold.",
                    {"scope_id": arrival.id, **metrics},
                    "Lengthen the arrival tone or lower the explicit minimum.",
                    _loc(section.id, onset=arrival.onset.fraction),
                )
            if post_attacks > arrival.max_post_attacks:
                warn(
                    "arrival",
                    "arrival_post_attack_budget_miss",
                    f"Arrival '{arrival.id}' has too many post-arrival attacks.",
                    {"scope_id": arrival.id, **metrics},
                    "Remove the extra attacks or revise the post-arrival contract.",
                    _loc(section.id, onset=arrival.onset.fraction),
                )

    try:
        score = realize_composition(composition, _validated=True)
    except CompositionCompileError as exc:
        warn(
            "realization",
            "unrealizable_composition",
            str(exc),
            {},
            "Revise pitch targets, register bounds, or chord voicing ranges.",
        )
        score = None

    counterpoint_metrics: dict[str, Any] = {}
    thematic_metrics: dict[str, Any] = {}
    if score is not None:
        counterpoint = analyze_counterpoint(composition, score)
        thematic = analyze_thematic_relations(composition, score)
        issues.extend(counterpoint.issues)
        issues.extend(thematic.issues)
        counterpoint_metrics = counterpoint.metrics
        thematic_metrics = thematic.metrics

    warnings = sum(item.severity == "warning" for item in issues)
    infos = sum(item.severity == "info" for item in issues)
    return DiagnosticReport(
        structurally_valid=True,
        warnings=warnings,
        infos=infos,
        issues=issues,
        metrics={
            "form": {
                "duration_seconds": round(actual_seconds, 4),
                "target_duration_seconds": composition.target_duration_seconds,
                "occurrences": len(composition.timeline),
            },
            "contracts": contract_metrics,
            "counterpoint": counterpoint_metrics,
            "thematic_relations": thematic_metrics,
        },
    )


def _tokens(composition: Composition) -> dict[str, set[tuple[Any, ...]]]:
    result: dict[str, set[tuple[Any, ...]]] = {
        "rhythm": set(),
        "harmony": set(),
        "phrasing": set(),
        "voices": set(),
        "themes": set(),
        "form": set(),
    }
    for section_index, section in enumerate(composition.sections):
        for span in section.harmony:
            result["harmony"].add((section_index, _text(span.onset.fraction), _text(span.duration.fraction), span.symbol))
        for phrase in section.phrases:
            result["phrasing"].add((section_index, _text(phrase.onset.fraction), _text(phrase.duration.fraction), phrase.grouping))
        owner_onsets: defaultdict[str, set[Fraction]] = defaultdict(set)
        for segment in section.segments:
            owner = segment.voice_id or "+".join(segment.functions)
            for event in segment.events:
                onset = segment.start.fraction + event.onset.fraction
                result["rhythm"].add((section_index, tuple(segment.functions), event.type, _text(onset), _text(event.duration.fraction)))
                owner_onsets[owner].add(onset)
                motif = getattr(event, "motif", None)
                if motif:
                    result["themes"].add((motif, section_index, _text(onset)))
        for left, right in combinations(sorted(owner_onsets), 2):
            shared = len(owner_onsets[left] & owner_onsets[right])
            result["voices"].add((section_index, left, right, shared))
    section_positions = {section.id: index for index, section in enumerate(composition.sections)}
    for index, occurrence in enumerate(composition.timeline):
        active = tuple(
            sorted(
                segment.id
                for segment in composition.sections[section_positions[occurrence.section_id]].segments
                if next((item.enabled for item in occurrence.treatments if item.segment_id == segment.id), None) is not False
                and (segment.default_enabled or any(item.segment_id == segment.id and item.enabled is True for item in occurrence.treatments))
            )
        )
        result["form"].add((index, section_positions[occurrence.section_id], occurrence.development, active))
    for relation in composition.thematic_relations:
        result["themes"].add((relation.theme_id, relation.relation, relation.target.section_id, relation.target.segment_id))
    return result


def compare_compositions(compositions: list[Composition]) -> dict[str, Any]:
    if len(compositions) < 2:
        raise ValueError("Compare requires at least two compositions.")
    fingerprints = [_tokens(item) for item in compositions]
    pairs: list[dict[str, Any]] = []
    for left, right in combinations(range(len(compositions)), 2):
        dimensions: dict[str, float | None] = {}
        evidence: dict[str, Any] = {}
        for name in fingerprints[left]:
            a, b = fingerprints[left][name], fingerprints[right][name]
            dimensions[name] = None if not a and not b else round(len(a & b) / len(a | b), 4)
            evidence[name] = {"shared": len(a & b), "left_only": len(a - b), "right_only": len(b - a)}
        comparable = [item for item in dimensions.values() if item is not None]
        similarity = round(sum(comparable) / max(1, len(comparable)), 4)
        pairs.append(
            {
                "left": compositions[left].title,
                "right": compositions[right].title,
                "similarity": similarity,
                "too_similar": similarity >= 0.82,
                "dimension_similarity": dimensions,
                "dimension_evidence": evidence,
            }
        )
    return {
        "candidates": [item.title for item in compositions],
        "distinct": not any(item["too_similar"] for item in pairs),
        "dimensions": list(fingerprints[0]),
        "quality_score": None,
        "pairs": pairs,
    }


def _issue_key(issue: DiagnosticIssue) -> tuple[Any, ...]:
    location = issue.locations[0] if issue.locations else None
    return (
        issue.dimension,
        issue.code,
        issue.evidence.get("scope_id"),
        location.section_id if location else None,
        location.segment_id if location else None,
        location.voice_id if location else None,
    )


def compare_revisions(before: Composition, after: Composition) -> dict[str, Any]:
    before_report = diagnose_composition(before)
    after_report = diagnose_composition(after)
    old = {_issue_key(item): item for item in before_report.issues}
    new = {_issue_key(item): item for item in after_report.issues}

    def describe(key, source):
        issue = source[key]
        return {
            "dimension": key[0],
            "code": key[1],
            "scope_id": key[2],
            "section_id": key[3],
            "segment_id": key[4],
            "voice_id": key[5],
            "message": issue.message,
        }

    resolved = sorted(set(old) - set(new), key=str)
    introduced = sorted(set(new) - set(old), key=str)
    persistent = sorted(set(old) & set(new), key=str)
    return {
        "before": before.title,
        "after": after.title,
        "structurally_valid": {"before": before_report.structurally_valid, "after": after_report.structurally_valid},
        "counts": {"resolved": len(resolved), "introduced": len(introduced), "persistent": len(persistent)},
        "resolved": [describe(key, old) for key in resolved],
        "introduced": [describe(key, new) for key in introduced],
        "persistent": [describe(key, new) for key in persistent],
    }

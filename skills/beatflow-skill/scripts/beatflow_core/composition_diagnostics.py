# SPDX-License-Identifier: GPL-3.0-only
"""Evidence-first diagnostics for explicit Composition contracts."""

from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from typing import Any

from .composition_compiler import CompositionCompileError, realize_composition
from .composition_models import Composition, PhraseStageIntent
from .composition_validation import validate_composition
from .counterpoint_diagnostics import analyze_counterpoint
from .diagnostic_models import DiagnosticIssue, DiagnosticLocation, DiagnosticReport
from .harmony_utils import parse_chord_symbol
from .meter import MeterProfile
from .performance import Performance, Selection, compare_performances, mark_repeated_landing
from .realized_score import RealizedNote
from .renderer import RenderError, assign_channels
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


def _duration(spans: list[tuple[Fraction, Fraction]]) -> Fraction:
    return sum((end - start for start, end in _merged(spans)), Fraction(0))


def _intersection_duration(
    left: list[tuple[Fraction, Fraction]],
    right: list[tuple[Fraction, Fraction]],
) -> Fraction:
    return sum((_overlap(a, b) for a in _merged(left) for b in _merged(right)), Fraction(0))


def _stage_metrics(
    stage: PhraseStageIntent, notes: list[RealizedNote], meter: MeterProfile, start: Fraction, end: Fraction,
) -> tuple[dict[str, Any], list[str]]:
    releases: dict[Fraction, Fraction] = {}
    counts = Counter()
    for note in notes:
        at = note.absolute_onset
        if start <= at < end:
            releases[at] = max(releases.get(at, at), note.absolute_end)
            counts[at] += 1
    times = sorted(counts)
    count = len(times)
    polyphonic = sum(n > 1 for n in counts.values())
    off = [t for t in times if not meter.is_tactus(t)]
    bridges = sum(releases[t] > (t // meter.tactus + 1) * meter.tactus for t in off)
    connected = sum(releases[a] >= b for a, b in zip(times, times[1:]))
    ratio = connected / (count - 1) if count > 1 else None
    pulse = (count - len(off)) / count if count else None
    bridge = bridges / len(off) if off else None
    activity = [(max(n.absolute_onset, start), min(n.absolute_end, end))
                for n in notes if n.absolute_onset < end and n.absolute_end > start]
    longest = max((b - a for a, b in _merged(activity)), default=Fraction(0))
    anchor = stage.entry_anchor
    units = {"division": meter.division, "tactus": meter.tactus, "bar_downbeat": meter.measure}
    violations = []
    if not stage.min_attacks <= count <= stage.max_attacks:
        violations.append("attack_budget_miss")
    if not stage.min_polyphonic_attacks <= polyphonic <= stage.max_polyphonic_attacks:
        violations.append("polyphony_budget_miss")
    if anchor != "free" and (not times or times[0] % units[anchor]):
        violations.append("entry_anchor_miss")
    if stage.min_connected_ratio is not None and ratio is not None and ratio < stage.min_connected_ratio:
        violations.append("connection_miss")
    if stage.max_gesture_beats and longest > stage.max_gesture_beats.fraction:
        violations.append("gesture_too_long")
    if stage.min_tactus_attack_ratio is not None and pulse is not None and pulse < stage.min_tactus_attack_ratio:
        violations.append("tactus_ratio_miss")
    if stage.max_off_tactus_bridge_ratio is not None and bridge is not None and bridge > stage.max_off_tactus_bridge_ratio:
        violations.append("bridge_ratio_miss")
    metrics = {
        "attacks": count, "notes": sum(counts.values()), "polyphonic_attacks": polyphonic,
        "allowed_attacks": [stage.min_attacks, stage.max_attacks],
        "allowed_polyphonic_attacks": [stage.min_polyphonic_attacks, stage.max_polyphonic_attacks],
        "first_position": meter.position(times[0]) if times else None, "entry_anchor": anchor,
        "connected_ratio": ratio, "min_connected_ratio": stage.min_connected_ratio,
        "longest_gesture_beats": float(longest),
        "max_gesture_beats": stage.max_gesture_beats.beats if stage.max_gesture_beats else None,
        "tactus_attack_ratio": pulse, "min_tactus_attack_ratio": stage.min_tactus_attack_ratio,
        "off_tactus_bridge_ratio": bridge, "max_off_tactus_bridge_ratio": stage.max_off_tactus_bridge_ratio,
    }
    return metrics, violations


def _contracts(composition: Composition, performance: Performance, warn) -> dict[str, Any]:
    sections = {s.id: s for s in composition.sections}
    counts = Counter(item.section_id for item in composition.timeline)
    result = {name: {} for name in ("interactions", "silences", "phrases", "phrase_stages", "arrivals")}
    boundaries = []
    offset = Fraction(0)
    lines = {}

    def select(functions):
        roles = frozenset(functions)
        if roles not in lines:
            lines[roles] = [n for n in performance.notes if not roles or roles.intersection(n.functions)]
        return lines[roles]

    for occurrence in composition.timeline:
        section = sections[occurrence.section_id]
        limit = offset + section.length_bars * performance.meter.measure
        # Include notes sustained into this occurrence, even when all its segments are off.
        local = [n for n in performance.notes if n.absolute_onset < limit and n.absolute_end > offset]
        scope = {"section_id": section.id, "occurrence_id": occurrence.id}

        def record(kind, item, values):
            key = item.id if counts[section.id] == 1 else f"{item.id}@{occurrence.id}"
            result[kind][key] = {**scope, **values}
            return {"scope_id": item.id, **result[kind][key]}

        def location(at=None, note=None):
            ref = note.source if note else None
            return [DiagnosticLocation(
                **scope, onset=_text(at) if at is not None else None,
                path=ref.path if ref else None, voice_id=ref.voice_id if ref else None,
                segment_id=ref.segment_id if ref else None,
            )]

        def spans(functions, start, end):
            return [
                (max(n.absolute_onset, start), min(n.absolute_end, end))
                for n in local if (not functions or set(functions).intersection(n.functions))
                and n.absolute_onset < end and n.absolute_end > start
            ]

        for intent in composition.interactions:
            if intent.section_id != section.id:
                continue
            left = spans([intent.source], offset, limit)
            right = spans([intent.target], offset, limit)
            denominator = min(_duration(left), _duration(right))
            ratio = float(_intersection_duration(left, right) / denominator) if denominator else 0.0
            evidence = record("interactions", intent, {
                "source": intent.source, "target": intent.target, "overlap": round(ratio, 4),
                "allowed": [intent.minimum_overlap, intent.maximum_overlap],
            })
            if not intent.minimum_overlap <= ratio <= intent.maximum_overlap:
                warn("interaction", "interaction_overlap_miss",
                     f"Interaction '{intent.id}' falls outside its overlap contract.", evidence,
                     "Move or shorten notes, or revise the overlap range.", location())

        for silence in section.silences:
            start = offset + silence.onset.fraction
            end = start + silence.duration.fraction
            violations = [
                n for n in local if n.absolute_onset < end and n.absolute_end > start
                and (not silence.functions or set(silence.functions).intersection(n.functions))
            ]
            evidence = record("silences", silence, {
                "violations": [performance.event(n) for n in violations[:8]], "notes": len(violations),
            })
            if violations:
                warn("silence", "declared_silence_occupied",
                     f"Silence '{silence.id}' contains performed notes.", evidence,
                     "Move or shorten the notes entering the silence.",
                     location(silence.onset.fraction, violations[0]))

        phrases = {p.id: p for p in section.phrases}
        windows = []
        for phrase in sorted(section.phrases, key=lambda p: p.onset.fraction):
            start = offset + phrase.onset.fraction
            end = start + phrase.duration.fraction
            windows.append((phrase, start, end))
            activity = spans(phrase.functions, start, end)
            longest = max((b - a for a, b in _merged(activity)), default=Fraction(0))
            evidence = record("phrases", phrase, {
                "active_beats": round(float(_duration(activity)), 4),
                "longest_continuous_beats": round(float(longest), 4),
            })
            if phrase.max_continuous_beats and longest > phrase.max_continuous_beats.fraction:
                warn("phrase", "phrase_continuity_exceeded",
                     f"Phrase '{phrase.id}' exceeds its continuous-activity budget.", evidence,
                     "Create a breath or raise the explicit budget.", location(phrase.onset.fraction))

        # An undeclared section is a listening window, never a presumed phrase contract.
        if not windows and any("foreground" in s.functions for s in section.segments):
            windows.append((None, offset, limit))
        for phrase, start, end in windows:
            functions = phrase.functions if phrase else ["foreground"]
            if phrase and phrase.attention:
                functions = [phrase.attention]
            elif "foreground" in functions or (not functions and any("foreground" in s.functions for s in section.segments)):
                functions = ["foreground"]
            window = performance.phrase(select(functions), start, end)
            window.update(**scope, phrase_id=phrase.id if phrase else None, functions=functions,
                          basis="declared_phrase" if phrase else "section_window")
            if boundaries and boundaries[-1]["functions"] == functions:
                mark_repeated_landing(window, boundaries[-1])
            boundaries.append(window)

        for stage in section.phrase_stages:
            functions = stage.functions or phrases[stage.phrase_id].functions
            notes = [n for n in local if not functions or set(functions).intersection(n.functions)]
            start = offset + stage.onset.fraction
            metrics, violations = _stage_metrics(stage, notes, performance.meter, start, start + stage.duration.fraction)
            evidence = record("phrase_stages", stage, metrics)
            first = next((n for n in notes if start <= n.absolute_onset < start + stage.duration.fraction), None)
            for code in violations:
                warn("phrase", "phrase_stage_" + code, f"Stage '{stage.id}': {code.replace('_', ' ')}.",
                     evidence, "Check entry, durations and attack groups against the stage declaration.",
                     location(stage.onset.fraction, first))

        for arrival in section.arrivals:
            phrase = phrases[arrival.phrase_id]
            end = offset + phrase.onset.fraction + phrase.duration.fraction
            at = offset + arrival.onset.fraction
            functions = arrival.functions or phrase.functions
            notes = select(functions)
            sounding = [n for n in notes if n.absolute_onset <= at < n.absolute_end]
            hold = max((n.absolute_end - at for n in sounding), default=Fraction(0))
            post = len({n.absolute_onset for n in notes if at < n.absolute_onset < end})
            symbol = next((h.symbol for h in section.harmony if h.onset.fraction <= at - offset
                           < h.onset.fraction + h.duration.fraction), None)
            pitches = [n.pitch for n in sounding if n.event_type != "drum"]
            supported = None
            if pitches and symbol:
                info = parse_chord_symbol(symbol)
                supported = sum(p % 12 in (*info.pitch_classes, info.bass_pc) for p in pitches)
            evidence = record("arrivals", arrival, {
                "hold_beats": round(float(hold), 4), "post_attacks": post,
                "max_post_attacks": arrival.max_post_attacks, "closure": arrival.closure,
                "harmony": symbol, "pitches": pitches, "supported_notes": supported,
                "harmonic_stability": arrival.harmonic_stability,
                "sounding": [performance.event(n) for n in sounding],
            })
            loc = location(arrival.onset.fraction, sounding[0] if sounding else None)
            if arrival.min_hold and hold < arrival.min_hold.fraction:
                warn("arrival", "arrival_hold_too_short",
                     f"Arrival '{arrival.id}' falls short of its minimum hold.", evidence,
                     "Check the gate and duration of the landing.", loc)
            elif arrival.closure == "closed" and not sounding:
                warn("arrival", "arrival_missing", f"Closed arrival '{arrival.id}' has no sounding note.",
                     evidence, "Check the landing time, selected functions and arrangement.", loc)
            if post > arrival.max_post_attacks:
                warn("arrival", "arrival_post_attack_budget_miss",
                     f"Arrival '{arrival.id}' has too many later attacks.", evidence,
                     "Check the reply or revise the post-arrival budget.", loc)
            stability = arrival.harmonic_stability
            if supported is not None and ((stability == "supported" and not supported)
                                          or (stability == "resolved" and supported < len(pitches))):
                warn("arrival", "arrival_harmonic_stability_miss",
                     f"Arrival '{arrival.id}' misses its declared chord support.", evidence,
                     "Check the sounding pitches, chord extensions and intended suspensions.", loc)
        offset = limit
    result["performance"] = boundaries
    result["unassessed"] = [
        "perceived closure, tension, grouping and boundary strength",
        "stage role, focus, exit intent and reply identity",
        "harmonic support when pitches or harmony are absent",
    ]
    return result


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

    contract_metrics: dict[str, Any] = {}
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
        performance = Performance.from_score(composition, score)
        contract_metrics = _contracts(composition, performance, warn)
        try:
            channels = assign_channels(composition)
        except RenderError as exc:
            warn("realization", "midi_channels", str(exc), {}, "Combine parts that can share a track.")
        else:
            for held, attack in performance.key_overlaps(channels):
                channel = channels[attack.source.track_id]
                bar = performance.position(attack.absolute_onset)["bar"]
                warn(
                    "realization", "midi_key_overlap",
                    f"Bar {bar}: MIDI key {attack.pitch} starts again before release on channel {channel}.",
                    {"scope_id": f"{channel}/{attack.pitch}/{attack.absolute_onset}",
                     "held": performance.event(held), "attack": performance.event(attack)},
                    "Listen for a cut or retrigger. Check the voicing, release or channel assignment.",
                    [DiagnosticLocation(path=n.source.path, occurrence_id=n.source.occurrence_id,
                                        section_id=n.source.section_id, segment_id=n.source.segment_id,
                                        voice_id=n.source.voice_id, onset=_text(n.local_onset))
                     for n in (held, attack)],
                )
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


def compare_compositions(compositions: list[Composition], selection: Selection = Selection()) -> dict[str, Any]:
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
        "dimension_scope": "Full authored plans. Phrasing compares declared phrase windows and grouping.",
        "performance": compare_performances(
            [Performance.from_score(c, realize_composition(c)) for c in compositions], selection,
        ),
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
        location.occurrence_id if location else None,
    )


def compare_revisions(before: Composition, after: Composition, selection: Selection = Selection()) -> dict[str, Any]:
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
            "occurrence_id": key[6],
            "message": issue.message,
        }

    resolved = sorted(set(old) - set(new), key=str)
    introduced = sorted(set(new) - set(old), key=str)
    persistent = sorted(set(old) & set(new), key=str)
    performance = None
    if all(r.structurally_valid and "performance" in r.metrics["contracts"] for r in (before_report, after_report)):
        performance = compare_performances(
            [Performance.from_score(c, realize_composition(c)) for c in (before, after)], selection,
        )
    return {
        "before": before.title,
        "after": after.title,
        "performance": performance,
        "structurally_valid": {"before": before_report.structurally_valid, "after": after_report.structurally_valid},
        "counts": {"resolved": len(resolved), "introduced": len(introduced), "persistent": len(persistent)},
        "resolved": [describe(key, old) for key in resolved],
        "introduced": [describe(key, new) for key in introduced],
        "persistent": [describe(key, new) for key in persistent],
    }

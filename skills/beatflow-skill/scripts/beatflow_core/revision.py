# SPDX-License-Identifier: GPL-3.0-only
"""Local edits in performed time. Keep the authored score and all other plays intact."""

from collections import Counter, defaultdict
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from .composer import beat, midi
from .composition_compiler import realize_composition
from .composition_models import Articulation, Composition, PlaySection, SectionPlan, SegmentPlan, SegmentTreatment
from .composition_validation import id_collections
from .performance import Performance, Selection, note_key
from .realized_score import RealizedScore
from .renderer import assign_channels, sustained_controls


class Edit(BaseModel):
    """Address source events as listed by inspect --events. Times are in quarter notes."""

    model_config = ConfigDict(extra="forbid", strict=True)
    segment: str
    event: int = Field(ge=0)
    occurrence: str | None = None
    op: Literal["update", "insert", "remove"] = "update"
    onset: Fraction | None = None
    duration: Fraction | None = None
    pitch: int | None = Field(default=None, ge=0, le=127)
    accent: float | None = Field(default=None, ge=0, le=1)
    articulation: Articulation | None = None
    velocity: int | None = Field(default=None, ge=1, le=127)

    @field_validator("onset", "duration", mode="before")
    @classmethod
    def check_time(cls, value) -> Fraction | None:
        if value is None:
            return None
        if type(value) not in (int, str):
            raise ValueError("Use integer or fraction strings for quarter-note values.")
        try:
            time = Fraction(value)
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError("Invalid quarter-note value.") from exc
        if time < 0:
            raise ValueError("Time must be non-negative.")
        return time

    @model_validator(mode="after")
    def check_operation(self) -> "Edit":
        if self.op == "insert" and self.onset is None:
            raise ValueError("An insert needs an onset.")
        fields = (self.onset, self.duration, self.pitch, self.accent, self.articulation, self.velocity)
        has_changes = any(v is not None for v in fields)
        if (self.op == "remove" and has_changes) or (self.op != "remove" and not has_changes):
            raise ValueError("Supply changes for update/insert and no changes for remove.")
        return self


def _variant(song: Composition, play: PlaySection, section: SectionPlan, segment: SegmentPlan) -> SegmentPlan:
    """Use existing segment switches to isolate a play of shared material."""
    variant = segment.model_copy(deep=True)
    ids = {s.id for items in id_collections(song).values() for s in items}
    i = 1
    while (name := f"{segment.id[:52]}_rev{i}") in ids:
        i += 1
    variant.id = name
    variant.default_enabled = False
    section.segments.insert(section.segments.index(segment) + 1, variant)
    old = next((t for t in play.treatments if t.segment_id == segment.id), None)
    if old is not None:
        play.treatments.remove(old)
    play.treatments.append(SegmentTreatment(segment_id=segment.id, enabled=False))
    treatment = old or SegmentTreatment(segment_id=segment.id)
    play.treatments.append(treatment.model_copy(update={"segment_id": name, "enabled": True}))
    return variant


def revise(original: Composition, selection: Selection, edits: list[dict]) -> Composition:
    """Return an independent, validated Composition or raise before publishing any changes."""
    return apply_revision(original, selection, edits)[0]


def apply_revision(
    original: Composition, selection: Selection, edits: list[dict]
) -> tuple[Composition, RealizedScore, RealizedScore, int]:
    """Keep the checked realizations for the MIDI files, listening excerpts and report."""
    if not (selection.bars or selection.phrase) or not (selection.track or selection.voice):
        raise ValueError("Select bars or a phrase and a track or voice.")
    if selection.top or selection.function or selection.pitch_range or selection.exclude:
        raise ValueError("Edits select whole events by track, voice and time.")
    changes = TypeAdapter(list[Edit]).validate_python(edits)
    if not changes:
        raise ValueError("Supply at least one edit.")
    before_score = realize_composition(original)
    before = Performance.from_score(original, before_score)
    start, end = before.bounds(selection)
    if end > before.length:
        raise ValueError("Selection extends past the end of the piece.")

    # A chord has several realized notes but one editable source event.
    available = defaultdict(dict)
    for note in before.notes:
        ref = note.source
        if selection.matches(note) and start <= note.absolute_onset and note.absolute_end <= end:
            available[ref.segment_id, ref.event_index][ref.occurrence_id] = note
    groups = defaultdict(list)
    seen = set()
    for edit in changes:
        candidates = available[edit.segment, edit.event]
        if edit.occurrence is None and len(candidates) > 1:
            raise ValueError(f"Specify occurrence for repeated segment '{edit.segment}'.")
        play_id = edit.occurrence if edit.occurrence is not None else next(iter(candidates), None)
        if play_id not in candidates:
            raise ValueError(f"Event {edit.segment}[{edit.event}] is outside the selection or crosses its boundary.")
        key = play_id, edit.segment, edit.event
        if edit.op != "insert":
            if key in seen:
                raise ValueError(f"Duplicate edit for {key}.")
            seen.add(key)
        groups[play_id, edit.segment].append((edit, candidates[play_id]))

    song = original.model_copy(deep=True)
    plays = {p.id: p for p in song.timeline}
    sections = {s.id: s for s in song.sections}
    for (play_id, segment_id), items in groups.items():
        play = plays[play_id]
        section = sections[play.section_id]
        source = next(s for s in section.segments if s.id == segment_id)
        active = [s.occurrence_id for s in before_score.segments if s.segment_id == segment_id]
        target = _variant(song, play, section, source) if len(active) > 1 else source
        events = list(target.events)
        for edit, note in items:
            if edit.op == "remove":
                events[edit.event] = None
                continue
            event = source.events[edit.event].model_copy(deep=True)
            if edit.onset is not None:
                origin = note.absolute_onset - event.onset.fraction
                event.onset = beat(start + edit.onset - origin)
            if edit.duration is not None:
                event.duration = beat(edit.duration)
            if edit.articulation is not None:
                if event.type == "drum":
                    raise ValueError("Drums use explicit durations and velocities.")
                event.articulation = edit.articulation
            if edit.pitch is not None:
                if event.type == "pitched":
                    event.target = midi(edit.pitch)
                elif event.type == "drum":
                    event.pitch = edit.pitch
                else:
                    raise ValueError("A chord has no single pitch.")
            if edit.accent is not None:
                if event.type == "drum":
                    raise ValueError("Use velocity for a drum hit.")
                event.accent = edit.accent
            if edit.velocity is not None:
                if event.type != "drum":
                    raise ValueError("Use accent for pitched notes and chords.")
                event.velocity = edit.velocity
            if edit.op == "insert":
                events.append(event)
            else:
                events[edit.event] = event
        target.events = sorted((e for e in events if e is not None), key=lambda e: e.onset.fraction)
        if target is not source:
            # Unqualified theme spans refer to the first active play.
            spans = [t.source for t in song.themes] + [r.target for r in song.thematic_relations]
            for span in spans:
                if span.segment_id == segment_id and (span.occurrence_id or active[0]) == play_id:
                    span.segment_id = target.id

    after_score = realize_composition(song)
    after = Performance.from_score(song, after_score)
    channels = assign_channels(song)

    def partition(performance):
        local, protected, collisions = Counter(), Counter(), Counter()
        held = {}
        for n in performance.notes:
            inside = selection.matches(n) and start <= n.absolute_onset and n.absolute_end <= end
            (local if inside else protected)[note_key(n)] += 1
            # MIDI note-offs address a channel and key, even across independent voices.
            key = channels[n.source.track_id], n.pitch
            previous = held.get(key)
            if previous and previous.absolute_end > n.absolute_onset:
                collisions[note_key(previous), note_key(n)] += 1
                if previous.absolute_end >= n.absolute_end:
                    continue
            held[key] = n
        return local, protected, collisions

    old, fixed, overlaps = partition(before)
    new, remaining, changed_overlaps = partition(after)
    if fixed != remaining:
        raise ValueError("Edit changes protected notes. Check boundaries, pitch dependencies and gate treatments.")
    if changed_overlaps - overlaps:
        raise ValueError("Edit creates or changes an overlapping MIDI key on the same channel.")
    if old == new:
        raise ValueError("No performed notes changed.")
    for track in song.tracks:
        if track.performance == "sustained" and not track.percussion:
            if _protected_controls(before_score, track.id, fixed, song.ppq) != _protected_controls(
                after_score, track.id, remaining, song.ppq
            ):
                raise ValueError(f"Shared MIDI controls change a protected note on '{track.id}'.")
    return song, before_score, after_score, fixed.total()


def _protected_controls(score: RealizedScore, track: str, protected: Counter, ppq: int) -> list:
    """Compare controller states while any protected key sounds, including held entries."""
    controls = defaultdict(dict)
    edges = Counter()
    for note in score.notes:
        if note.source.track_id != track:
            continue
        start, end = round(note.absolute_onset * ppq), round(note.absolute_end * ppq)
        if note_key(note) in protected:
            edges[start] += 1
            edges[end] -= 1
        for tick, cc, value in sustained_controls(start, end, note.velocity, ppq):
            controls[tick][cc] = value
    state = {1: 0, 11: 127}
    active = 0
    changes = []
    for tick in sorted(controls.keys() | edges.keys()):
        previous = state.copy()
        state.update(controls.get(tick, {}))
        was_playing = active > 0
        active += edges[tick]
        if active and (not was_playing or state != previous):
            changes.append((tick, state[1], state[11]))
    return changes

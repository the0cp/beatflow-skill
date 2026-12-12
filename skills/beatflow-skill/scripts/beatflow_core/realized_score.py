# SPDX-License-Identifier: GPL-3.0-only
"""Source-aware notes produced by deterministic Composition realization."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class SourceRef:
    occurrence_id: str
    section_id: str
    segment_id: str
    track_id: str
    voice_id: str | None
    event_index: int
    note_index: int
    path: str
    channel: int | None = None


@dataclass(frozen=True)
class RealizedNote:
    source: SourceRef
    pitch: int
    local_onset: Fraction
    absolute_onset: Fraction
    duration: Fraction
    velocity: int
    event_type: str
    functions: tuple[str, ...]
    motif: str | None = None

    @property
    def local_end(self) -> Fraction:
        return self.local_onset + self.duration

    @property
    def absolute_end(self) -> Fraction:
        return self.absolute_onset + self.duration


@dataclass(frozen=True)
class RealizedSegment:
    occurrence_id: str
    occurrence_index: int
    section_id: str
    segment_id: str
    track_id: str
    voice_id: str | None
    functions: tuple[str, ...]
    notes: tuple[RealizedNote, ...]


@dataclass(frozen=True)
class RealizedScore:
    """Deterministic realization with authored identities still attached."""

    segments: tuple[RealizedSegment, ...]

    @property
    def notes(self) -> tuple[RealizedNote, ...]:
        return tuple(note for segment in self.segments for note in segment.notes)

    def occurrence_segments(self, occurrence_id: str) -> tuple[RealizedSegment, ...]:
        return tuple(
            segment
            for segment in self.segments
            if segment.occurrence_id == occurrence_id
        )

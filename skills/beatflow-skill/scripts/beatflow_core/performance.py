# SPDX-License-Identifier: GPL-3.0-only
"""Local, descriptive evidence shared by score diagnostics and MIDI inspection."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby, islice, pairwise
from math import ceil
from operator import attrgetter
from typing import Any

from .composition_models import Composition
from .meter import MeterProfile, meter_profile
from .realized_score import RealizedNote, RealizedScore

_onset = attrgetter("absolute_onset")


@dataclass(frozen=True)
class Selection:
    bars: tuple[int, int] | None = None
    track: str | None = None
    voice: str | None = None
    function: str | None = None
    pitch_range: tuple[int, int] | None = None
    window_bars: int | None = None
    events: bool = False
    top: bool = False
    exclude: tuple[str, ...] = ()
    phrase: str | None = None

    def matches(self, note: RealizedNote) -> bool:
        return (
            (self.track is None or note.source.track_id == self.track)
            and (self.voice is None or note.source.voice_id == self.voice)
            and (self.function is None or self.function in note.functions)
            and note.source.path not in self.exclude
            and (self.pitch_range is None or self.pitch_range[0] <= note.pitch <= self.pitch_range[1])
        )


@dataclass(frozen=True)
class Performance:
    name: str
    notes: tuple[RealizedNote, ...]
    meter: MeterProfile
    length: Fraction
    source: str
    tracks: tuple[str, ...]
    voices: tuple[str, ...] = ()
    phrases: tuple[tuple[str, Fraction, Fraction], ...] = ()

    @classmethod
    def from_score(cls, song: Composition, score: RealizedScore) -> Performance:
        sections = {s.id: s for s in song.sections}
        length = Fraction()
        phrases = []
        for play in song.timeline:
            section = sections[play.section_id]
            for phrase in section.phrases:
                start = length + phrase.onset.fraction
                phrases.append((f"{phrase.id}@{play.id}", start, start + phrase.duration.fraction))
            length += section.length_bars * song.beats_per_bar_fraction
        notes = tuple(sorted(score.notes, key=lambda n: n.absolute_onset))
        return cls(song.title, notes, meter_profile(song.time_signature), length, "composition",
                   tuple(t.id for t in song.tracks), tuple(v.id for v in song.voices), tuple(phrases))

    def position(self, at: Fraction) -> dict[str, Any]:
        return {
            "bar": 1 + at // self.meter.measure,
            "tactus": str(1 + self.meter.within_bar(at) / self.meter.tactus),
            "quarter": str(at),
        }

    def key_overlaps(self, channels: dict[str, int] | None = None) -> Iterator[tuple[RealizedNote, RealizedNote]]:
        """A MIDI note-off addresses a channel and key, even across independent voices."""
        held = {}
        for note in self.notes:
            channel = channels[note.source.track_id] if channels is not None else note.source.channel
            key = channel, note.pitch
            previous = held.get(key)
            if previous and previous.absolute_end > note.absolute_onset:
                yield previous, note
                if previous.absolute_end >= note.absolute_end:
                    continue
            held[key] = note

    def event(self, note: RealizedNote) -> dict[str, Any]:
        ref = note.source
        event = {
            **self.position(note.absolute_onset),
            "pitch": note.pitch,
            "duration": str(note.duration),
            "velocity": note.velocity,
            "track": ref.track_id,
            "path": ref.path,
        }
        if self.source == "midi":
            event["channel"] = ref.channel
        else:
            event.update(voice=ref.voice_id, occurrence=ref.occurrence_id, event=ref.event_index,
                         segment=ref.segment_id, functions=note.functions)
        return event

    def phrase(self, line: list[RealizedNote], start: Fraction, end: Fraction) -> dict[str, Any]:
        """Count attacks in [start, end). Retain full releases and outside context."""
        left = bisect_left(line, start, key=_onset)
        right = bisect_left(line, end, key=_onset)
        attacks = line[left:right]
        previous = line[left - 1] if left else None
        following = line[right] if right < len(line) else None
        held = [n for n in line[:left] if n.absolute_end > start]
        times = sorted({n.absolute_onset for n in attacks})
        result = {
            "start": self.position(start), "end_exclusive": self.position(end),
            "attacks": len(times), "notes": len(attacks), "held_in": len(held),
            "previous_attack": self.event(previous) if previous else None,
            "next_attack": self.event(following) if following else None,
            "last_attack": None, "release": None, "gap_quarters": None,
            "longest_internal_gap": None, "longest_fast_run": 0,
            "possible_replies": [],
        }
        if not attacks and not held:
            return result
        # Track the latest sounding release, including overlapping chord tones.
        sounding = max(held, key=lambda n: n.absolute_end) if held else attacks[0]
        gap = Fraction(0)
        for note in attacks:
            if note.absolute_onset - sounding.absolute_end > gap:
                gap = note.absolute_onset - sounding.absolute_end
                result["longest_internal_gap"] = {
                    "quarters": str(gap), "before": self.event(sounding), "after": self.event(note),
                }
            if note.absolute_end > sounding.absolute_end:
                sounding = note
        release = sounding.absolute_end
        result["release"] = self.position(release)
        if following:
            result["gap_quarters"] = str(following.absolute_onset - release)
        if attacks:
            last = max(attacks, key=lambda n: (n.absolute_onset, n.pitch))
            result["last_attack"] = self.event(last)
            result["peak_velocity"] = self.event(max(attacks, key=lambda n: n.velocity))
            anchors = [n for n in attacks if self.meter.is_tactus(n.absolute_onset)]
            if anchors:
                result["last_on_pulse"] = self.event(max(anchors, key=lambda n: (n.absolute_onset, n.pitch)))
            result["on_pulse_attacks"] = len({n.absolute_onset for n in anchors})
            index = bisect_left(self.notes, last.absolute_onset, key=_onset)
            result["co_attacks"] = []
            for i in range(index, len(self.notes)):
                n = self.notes[i]
                if n.absolute_onset != last.absolute_onset or len(result["co_attacks"]) == 8:
                    break
                if n not in attacks:
                    result["co_attacks"].append({"track": n.source.track_id, "pitch": n.pitch})
            # Consecutive close attacks describe a run, regardless of legato or pitch.
            run = longest = 1
            for i, (a, b) in enumerate(pairwise(times), 1):
                run = run + 1 if b - a <= self.meter.tactus / 3 else 1
                if run > longest:
                    longest = run
                    result["longest_fast_run"] = run
                    result["fast_run_start"] = self.position(times[i - run + 1])
                    result["fast_run_end"] = self.position(b)
        until = following.absolute_onset if following else end
        replies = {}
        left = bisect_left(self.notes, release, key=_onset)
        right = bisect_left(self.notes, until, key=_onset)
        for note in self.notes[left:right]:
            if note.event_type == "drum":
                continue
            owner = (note.source.track_id, note.source.channel, note.source.voice_id, note.functions)
            first = replies.get(owner)
            if first is None or (first.absolute_onset == note.absolute_onset and note.pitch > first.pitch):
                replies[owner] = note
        result["possible_replies"] = [self.event(n) for n in list(replies.values())[:4]]
        return result

    def rhythm(self, selected: list[RealizedNote], start: Fraction, end: Fraction, *, events: bool = False) -> dict[str, Any]:
        """Describe the selected line across windows. Keep spacing independent of note-offs."""
        measure = self.meter.measure
        patterns = {}
        downbeats = set()
        held = set()
        attacks = []
        first_boundary = ceil(start / measure) * measure
        for note in selected:
            at = note.absolute_onset
            bar = 1 + at // measure
            boundary = max(bar * measure, first_boundary)
            until = min(note.absolute_end, end)
            while boundary < until:
                held.add(1 + boundary // measure)
                boundary += measure
            if at < start:
                continue
            patterns.setdefault(bar, set()).add((at % measure, note.duration))
            if self.meter.is_bar_downbeat(at):
                downbeats.add(at)
            if not attacks or at != attacks[-1].absolute_onset:
                attacks.append(note)

        tracks = {n.source.track_id for n in selected}
        others = dict.fromkeys(
            (n.absolute_onset, n.source.track_id) for n in self.notes
            if start <= n.absolute_onset < end and n.source.track_id not in tracks
        )
        result = {
            "downbeat_bars": sorted(1 + at // measure for at in downbeats),
            "held_into_bars": sorted(held),
            "other_tracks_on_downbeats": dict(Counter(track for at, track in others if at in downbeats)),
            "same_rhythm_as_previous_bar": [
                bar for bar, pattern in patterns.items()
                if (bar - 2) * measure >= start and bar * measure <= end and pattern == patterns.get(bar - 1)
            ],
            "longest_onset_interval": None,
        }
        intervals = [b.absolute_onset - a.absolute_onset for a, b in pairwise(attacks)]
        if intervals:
            i = intervals.index(max(intervals))
            before, after = attacks[i:i + 2]
            result["longest_onset_interval"] = {
                "quarters": str(intervals[i]),
                "previous_quarters": str(intervals[i - 1]) if i else None,
                "next_quarters": str(intervals[i + 1]) if i + 1 < len(intervals) else None,
                "before": self.event(before), "after": self.event(after),
                "intervening_attacks": dict(Counter(
                    track for at, track in others if before.absolute_onset < at < after.absolute_onset
                )),
            }
        if events:
            result["transitions"] = self.transitions(selected, start, list(others))
        return result

    def transitions(self, selected: list[RealizedNote], start: Fraction,
                    others: list[tuple[Fraction, str]]) -> list[dict]:
        """Trace arrivals across the selection, including keys held through later attacks."""
        rows = []
        release = None
        previous = []
        times = [at for at, _ in others]
        for at, group in groupby(selected, _onset):
            notes = list(group)
            latest = max(n.absolute_end for n in notes)
            if at >= start:
                if release is not None:
                    left = bisect_left(times, release)
                    right = bisect_left(times, at)
                    single = len(previous) == len(notes) == 1
                    pitched = single and previous[0].event_type != "drum" and notes[0].event_type != "drum"
                    rows.append({
                        "offset_q": str(at - start),
                        "spacing_q": str(at - previous[0].absolute_onset) if previous else None,
                        "gap_q": str(at - release),
                        "semitones": notes[0].pitch - previous[0].pitch if pitched else None,
                        "velocity_delta": notes[0].velocity - previous[0].velocity if single else None,
                        "in_gap": sorted({track for _, track in others[left:right]}),
                        "together": sorted(track for _, track in others[right:bisect_right(times, at)]),
                    })
                previous = notes
            release = latest if release is None else max(latest, release)
        return rows

    def bounds(self, selection: Selection) -> tuple[Fraction, Fraction]:
        if self.source == "midi" and (selection.voice or selection.function or selection.phrase):
            raise ValueError("MIDI has no declared voices, functions or phrases. Select a track and bars.")
        if selection.track is not None and selection.track not in self.tracks:
            raise ValueError(f"Unknown track '{selection.track}' in {self.name}.")
        if selection.voice is not None and selection.voice not in self.voices:
            raise ValueError(f"Unknown voice '{selection.voice}' in {self.name}.")
        if selection.phrase is not None:
            if selection.bars:
                raise ValueError("Choose bars or a phrase.")
            matches = [(a, b) for key, a, b in self.phrases if selection.phrase in (key, key.split("@")[0])]
            if len(matches) != 1:
                raise ValueError(f"Unknown or repeated phrase '{selection.phrase}'. Use phrase_id@occurrence_id.")
            return matches[0]
        if selection.bars:
            first, last = selection.bars
            if not 1 <= first <= last:
                raise ValueError("Expected ordered, one-based bar numbers.")
            return (first - 1) * self.meter.measure, last * self.meter.measure
        return Fraction(), self.length

    def select(self, selection: Selection) -> tuple[dict[str, Any], list[RealizedNote]]:
        start, end = self.bounds(selection)
        end = min(end, self.length)
        if selection.exclude:
            missing = set(selection.exclude).difference(n.source.path for n in self.notes)
            if missing:
                raise ValueError(f"Unknown event paths in {self.name}: {sorted(missing)}")
        measure = self.meter.measure
        line = [n for n in self.notes if selection.matches(n)]
        if selection.top:
            line = [max(group, key=lambda n: n.pitch) for _, group in groupby(line, lambda n: n.absolute_onset)]
        selected = [n for n in line if n.absolute_onset < end and n.absolute_end > start]
        focus = "selection"
        focused = any((selection.track, selection.voice, selection.function, selection.pitch_range, selection.top))
        if self.source == "composition" and not focused:
            foreground = [n for n in line if "foreground" in n.functions]
            if foreground:
                line = foreground
                focus = "foreground"
        windows = []
        width = selection.window_bars * measure if selection.window_bars else end - start
        if selection.window_bars is not None and selection.window_bars <= 0:
            raise ValueError("--window-bars must be positive.")
        cursor = start
        while cursor < end:
            window = self.phrase(line, cursor, min(cursor + width, end))
            mark_repeated_landing(window, windows[-1] if windows else None)
            windows.append(window)
            cursor += width
        summary = {
            "name": self.name, "source": self.source,
            "meter": f"{self.meter.numerator}/{self.meter.denominator}",
            "tactus_quarters": str(self.meter.tactus),
            "selection": vars(selection), "notes": len(selected), "window_focus": focus, "windows": windows,
        }
        if focused:
            summary["rhythm"] = self.rhythm(selected, start, end, events=selection.events)
        if self.source == "midi":
            summary["limits"] = "Selected keys only. Voice, phrase boundaries and replies are hypotheses. Pedal excluded."
        if selection.events:
            summary["events"] = [
                {**self.event(n), "offset_q": str(n.absolute_onset - start),
                 "contained": start <= n.absolute_onset and n.absolute_end <= end}
                for n in selected
            ]
        return summary, selected


def mark_repeated_landing(current: dict, previous: dict | None) -> None:
    attack = current["last_attack"]
    prior = previous and previous["last_attack"]
    if attack and prior:
        current["same_final_tactus"] = attack["tactus"] == prior["tactus"]
        current["same_final_offset"] = (
            Fraction(attack["quarter"]) - Fraction(current["start"]["quarter"])
            == Fraction(prior["quarter"]) - Fraction(previous["start"]["quarter"])
        )


def note_key(note: RealizedNote) -> tuple:
    ref = note.source
    part = ref.channel if ref.channel is not None else ref.voice_id
    return note.absolute_onset, ref.track_id, part, note.pitch, note.duration, note.velocity


def compare_performances(items: list[Performance], selection: Selection) -> dict[str, Any]:
    """Compare exact note multisets. Keep source identities out of the equality key."""
    if len(items) < 2:
        raise ValueError("Compare requires at least two candidates.")
    reports, counters, examples = [], [], []
    for item in items:
        summary, selected = item.select(selection)
        reports.append(summary)
        counts = Counter()
        sources = {}
        for note in selected:
            key = note_key(note)
            counts[key] += 1
            sources[key] = note
        counters.append(counts)
        examples.append(sources)

    def delta(left: int, right: int) -> dict[str, Any]:
        change = counters[left] - counters[right]
        events = [items[left].event(examples[left][key]) for key in islice(change.elements(), 16)]
        return {"count": change.total(), "events": events, "truncated": change.total() > len(events)}

    return {
        "candidates": reports,
        "pairs": [
            {"left": i, "right": j, "removed": delta(i, j), "added": delta(j, i)}
            for i in range(len(items)) for j in range(i + 1, len(items))
        ],
    }

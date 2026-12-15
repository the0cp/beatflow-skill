# SPDX-License-Identifier: GPL-3.0-only
"""Analyze stated returns and prepare controlled BeatFlow listening excerpts."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from array import array
from base64 import b64encode
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from math import log10
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Literal

import mido
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    TypeAdapter,
    model_validator,
)

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "beatflow-skill" / "scripts"))

from beatflow_core import Composition, render_composition, revise
from beatflow_core.inspect_midi import midi_performance
from beatflow_core.performance import Performance, Selection

from evaluation.pilot_scores import fusion, house, lofi, trap
from evaluation.run import HERE, Suite, audio_evidence, midi_evidence

ROOT = HERE.parent
EDITS = ("pitch", "gate", "bass")
TIMING = ("onset", "reply")
WIDTH = 4


class Return(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    focus: str
    return_focus: str | None = None
    first: PositiveInt
    second: PositiveInt
    pitch: dict[int, int] = Field(default_factory=dict)
    gate: dict[int, PositiveInt] = Field(default_factory=dict)
    bass: dict[int, int] = Field(default_factory=dict)
    onset: dict[int, int] = Field(default_factory=dict)
    accent: list[tuple[int, int]] = Field(default_factory=list)
    reply: dict[int, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_regions(self) -> Return:
        if self.first + WIDTH > self.second:
            raise ValueError("Four-bar windows must be disjoint and in order")
        if any((self.pitch, self.gate, self.bass)) and not all((self.pitch, self.gate, self.bass)):
            raise ValueError("Controlled returns require all three edits")
        return self


def passage(perf: Performance, track: str, bar: int) -> dict:
    """Describe this track only. Gaps exclude leading and trailing space."""
    start = (bar - 1) * perf.meter.measure
    summary, selected = perf.select(Selection(track=track, bars=(bar, bar + WIDTH - 1)))
    window = summary["windows"][0]
    groups = {}
    gaps = []
    release = None
    for n in selected:
        if release is not None and release < n.absolute_onset:
            gaps.append((release, n.absolute_onset))
        release = max(release or 0, n.absolute_end)
        if n.absolute_onset >= start:
            groups.setdefault(n.absolute_onset, []).append(n.pitch)
    gap = window["longest_internal_gap"]
    return {
        "bar": bar,
        "attacks": len(groups),
        "held_in": window["held_in"],
        "chord_attacks": sum(len(pitches) > 1 for pitches in groups.values()),
        "held_into_bars": summary["rhythm"]["held_into_bars"],
        "internal_gaps": len(gaps),
        "silent_q": str(sum((end - begin for begin, end in gaps), Fraction())),
        "longest_gap_q": gap["quarters"] if gap else None,
        "next_gap_q": window["gap_quarters"],
        "gaps_with_other_attacks": sum(
            any(other.source.track_id != track and begin <= other.absolute_onset < end for other in perf.notes)
            for begin, end in gaps
        ),
    }


def describe(perf: Performance, names: list[str], spec: Return) -> dict:
    """Compare equal-length windows without silently extracting a melody from a chord."""
    lead = spec.return_focus or spec.focus
    if names.count(spec.focus) != 1 or names.count(lead) != 1:
        raise ValueError(f"{spec.id}: ambiguous or missing focus track")
    a, b = str(names.index(spec.focus)), str(names.index(lead))
    if (spec.second - 1 + WIDTH) * perf.meter.measure > perf.length:
        raise ValueError(f"{spec.id}: incomplete return")

    def starts(bar, track, foreground):
        start = (bar - 1) * perf.meter.measure
        end = start + WIDTH * perf.meter.measure
        return [
            (n.absolute_onset - start, "" if foreground else n.source.track_id, n.pitch, n.duration, n.velocity)
            for n in perf.notes
            if start <= n.absolute_onset < end and (n.source.track_id == track) == foreground
        ]

    def compare(foreground):
        left, right = starts(spec.first, a, foreground), starts(spec.second, b, foreground)
        onsets = {v[0] for v in left}
        again = {v[0] for v in right}
        if not left or not right:
            return {"status": "missing attacks"}
        return {
            "status": "observed",
            "common_attacks": len(onsets & again),
            "union_attacks": len(onsets | again),
            "same_pitches_at_onsets": Counter(v[:3] for v in left) == Counter(v[:3] for v in right),
            "same_gates_at_onsets": Counter((v[0], v[1], v[3]) for v in left)
            == Counter((v[0], v[1], v[3]) for v in right),
            "identical_starts": Counter(left) == Counter(right),
        }

    # Track identity is retained here, even if the musical role changes instruments.
    def all_parts(bar):
        start = (bar - 1) * perf.meter.measure
        return Counter(
            (n.source.track_id, n.absolute_onset - start, n.pitch, n.duration, n.velocity)
            for n in perf.notes
            if start <= n.absolute_onset < start + WIDTH * perf.meter.measure
        )

    before = all_parts(spec.first)
    after = all_parts(spec.second)
    removed = Counter(note[0] for note in (before - after).elements())
    added = Counter(note[0] for note in (after - before).elements())
    return {
        "track_changes": [
            {"track": names[int(tr)], "removed": removed[tr], "added": added[tr]}
            for tr in perf.tracks
            if removed[tr] or added[tr]
        ],
        "focus": compare(True),
        "backing": compare(False),
        "statement": passage(perf, a, spec.first),
        "return": passage(perf, b, spec.second),
    }


def pilot_edit(
    base: Composition, spec: Return, kind: Literal["pitch", "gate", "bass", "onset", "accent", "reply"]
) -> Composition:
    """These written edits address one pilot segment, in sixteenth-note offsets."""
    if len(base.sections) != 1 or len(base.timeline) != 1:
        raise ValueError("The pilot edits require one performed section")
    name = "Bass" if kind in ("bass", "reply") else spec.return_focus or spec.focus
    (owner,) = [t for t in base.tracks if t.name == name]
    (part,) = [s for s in base.sections[0].segments if s.track_id == owner.id]
    start = (spec.second - 1) * base.beats_per_bar_fraction
    scope = Selection(track=owner.id, bars=(spec.second, spec.second + WIDTH - 1))
    if kind == "onset" and name == "Sax":
        return revise(base, scope, json.loads((HERE / "sax_onsets.json").read_bytes()))
    changes = getattr(spec, kind)
    offsets = [4 * (part.start.fraction + e.onset.fraction - start) for e in part.events]
    if kind == "accent":
        # Exchange existing touches between two attacks, preserving the dynamic range.
        accents = dict(zip(offsets, (event.accent for event in part.events)))
        changes = {a: accents[b] for x, y in spec.accent for a, b in ((x, y), (y, x))}
    touched = Counter()
    edits = []
    for i, (event, offset) in enumerate(zip(part.events, offsets)):
        if offset not in changes:
            continue
        if event.type != "pitched":
            raise ValueError(f"{spec.id}: invalid target at {offset}")
        touched[offset] += 1
        if kind == "gate" or kind in TIMING:
            change = {"duration" if kind == "gate" else "onset": f"{changes[offset]}/4"}
        else:
            change = {"accent" if kind == "accent" else "pitch": changes[offset]}
        edits.append({"segment": part.id, "event": i, **change})
    if touched.keys() != changes.keys() or (kind != "gate" and max(touched.values()) > 1):
        raise ValueError(f"{spec.id}: unresolved or ambiguous {kind} edit")
    return revise(base, scope, edits)


def verify_edit(original: Performance, changed: Performance, track: str, bar: int, kind: str) -> int:
    """Verify the exported notes independently of the authoring operation."""
    start = (bar - 1) * original.meter.measure
    end = start + WIDTH * original.meter.measure
    if (original.meter, original.length, original.tracks) != (changed.meter, changed.length, changed.tracks):
        raise ValueError("Different score layout")

    def events(perf, mask):
        result = []
        for n in perf.notes:
            if n.source.track_id != track:
                continue
            edit = mask and start <= n.absolute_onset and n.absolute_end <= end
            result.append(
                (
                    n.source.channel,
                    None if edit and kind in TIMING else n.absolute_onset,
                    None if edit and kind == "accent" else n.velocity,
                    None if edit and kind in ("pitch", "bass") else n.pitch,
                    None if edit and kind == "gate" else n.duration,
                )
            )
        return result if mask and kind in TIMING else Counter(result)

    def backing(perf):
        return [n for n in perf.notes if n.source.track_id != track]

    if backing(original) != backing(changed) or events(original, True) != events(changed, True):
        raise ValueError(f"Unexpected changes outside {kind} edit")
    if kind == "accent" and Counter(n.velocity for n in original.notes) != Counter(n.velocity for n in changed.notes):
        raise ValueError("Accent swaps must preserve the velocity distribution")
    count = (events(original, False) - events(changed, False)).total()
    if count == 0:
        raise ValueError(f"No realized {kind} change")
    return count


def prepare(out: Path, *, onset: bool = False, decisions: bool = False) -> None:
    suite = Suite.model_validate_json((HERE / "prompts.json").read_bytes())
    specs = TypeAdapter(list[Return]).validate_json((HERE / "returns.json").read_bytes())
    cases = {c.id: c for c in suite.cases}
    if Counter(s.id for s in specs) != Counter(cases.keys()):
        raise ValueError("Provide one return plan per brief")
    out.mkdir(parents=True, exist_ok=True)
    originals = out / "originals"
    originals.mkdir(exist_ok=True)
    versions = ("original", *EDITS)
    if decisions:
        scores = {s.title: s for s in (fusion(0), trap(1))}
        specs = [s for s in specs if s.id in scores]
        versions = ("original", "onset", "gate", "accent", "pitch", "reply", "bass")
    elif onset:
        versions = ("original", "onset")
        sax = fusion(0)
        scores = {sax.title: sax}
        specs = [s for s in specs if s.id == sax.title]
        (out / "source.json").write_text(sax.model_dump_json(indent=2) + "\n", encoding="utf-8")
    else:
        scores = {s.title: s for build in (house, trap, fusion, lofi) for s in map(build, range(3))}
    rows = []
    for spec in specs:
        case = cases[spec.id]
        base = scores[spec.id]
        if decisions:
            (originals / f"{spec.id}.json").write_text(base.model_dump_json(indent=2) + "\n", encoding="utf-8")
        path = originals / (spec.id + ".mid")
        render_composition(base, path)
        perf = midi_performance(path)
        names = [t.name for t in mido.MidiFile(path).tracks]
        evidence = midi_evidence(path, case)
        if evidence["status"] != "matched":
            raise ValueError(f"{spec.id}: original misses declared controls")
        row = {
            "id": spec.id,
            "style": case.style,
            "bpm": case.bpm,
            "meter": case.meter,
            "track": spec.focus,
            "return_track": spec.return_focus or spec.focus,
            "original_sha256": sha256(path.read_bytes()).hexdigest(),
            "analysis": describe(perf, names, spec),
            "takes": {},
        }
        rows.append(row)
        if not spec.pitch:
            continue
        sec = 60 * float(perf.meter.measure) / case.bpm
        row["excerpt_s"] = [
            round((spec.second - 2) * sec, 4),
            round(min((spec.second + WIDTH) * sec, case.bars * sec + 1), 4),
        ]
        row["lead_in_s"] = round(sec, 4)
        row["statement_s"] = [round((spec.first - 1) * sec, 4), round((spec.first + WIDTH - 1) * sec, 4)]
        for kind in versions:
            dest = out / f"{case.id}_{kind}.mid"
            score = base if kind == "original" else pilot_edit(base, spec, kind)
            render_composition(score, dest)
            digest = sha256(dest.read_bytes()).hexdigest()
            if kind == "original" and digest != row["original_sha256"]:
                raise ValueError(f"{case.id}: source does not reproduce pilot MIDI")
            updated = midi_performance(dest)
            check = midi_evidence(dest, case)
            if check["status"] != "matched" or check["overlaps"] != evidence["overlaps"]:
                raise ValueError(f"{dest.name}: controls changed or new key overlaps")
            track = str(names.index("Bass" if kind in ("bass", "reply") else row["return_track"]))
            count = 0 if kind == "original" else verify_edit(perf, updated, track, spec.second, kind)
            row["takes"][kind] = {
                "midi_sha256": digest,
                "changed_notes": count,
                "checks": len(check["checks"]),
                "analysis": describe(updated, names, spec),
            }
        print(case.id, {k: v["changed_notes"] for k, v in row["takes"].items()})
    (out / "analysis.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


def extension_levels(original: array, extended: array, windows: list[tuple[int, int, int]]) -> dict:
    """Measure the extra hold on a stereo 32 kHz stem, using sample frames."""
    levels = []
    for onset, release, end in windows:
        if not (0 <= onset < release < end <= min(len(original), len(extended)) // 2):
            raise ValueError("Invalid note extension or truncated audio")
        attack = original[2 * onset:2 * min(release, onset + 1600)]
        before = original[2 * release:2 * end]
        after = extended[2 * release:2 * end]
        power = sum(x * x for x in attack) / len(attack)
        if not power:
            raise ValueError("Silent reference attack")
        tail = sum(x * x for x in after) / len(after)
        diff = sum((x - y) ** 2 for x, y in zip(before, after)) / len(after)
        levels.append({
            "onset_frame": onset, "release_frame": release, "end_frame": end,
            "tail_db": 10 * log10(tail / power) if tail else None,
            "difference_db": 10 * log10(diff / power) if diff else None,
        })
    result = {"notes": levels}
    for field in ("tail_db", "difference_db"):
        # Keep silent intervals in the median. JSON null represents zero power.
        value = median(n[field] if n[field] is not None else -float("inf") for n in levels)
        result[f"median_{field}"] = round(value, 1) if value != -float("inf") else None
        for n in levels:
            if n[field] is not None:
                n[field] = round(n[field], 1)
    return result


def gate_evidence(out: Path, row: dict) -> dict:
    """The two monophonic pilot lines have one tempo and no overlapping keys."""
    name, track = row["id"], row["return_track"]
    midi = mido.MidiFile(out / f"{name}_original.mid")
    tempo, = [m.tempo for m in midi.tracks[0] if m.type == "set_tempo"]
    owner = str([t.name for t in midi.tracks].index(track))
    lines, stems = [], []
    for kind in ("original", "gate"):
        score = midi_performance(out / f"{name}_{kind}.mid")
        notes = [n for n in score.notes if n.source.track_id == owner]
        if any(a.absolute_end > b.absolute_onset for a, b in zip(notes, notes[1:])):
            raise ValueError(f"{name}: overlapping notes in gate measurement")
        lines.append(notes)
        path = out / "stems" / f"{name}_{kind}_{track}.flac"
        pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, "-ac", "2", "-ar", "32000", "-f", "f32le", "-"])
        samples = array("f", pcm)
        if sys.byteorder == "big":
            samples.byteswap()
        stems.append(samples)
    rate = Fraction(tempo * 32000, 1_000_000)
    windows = [
        (round(a.absolute_onset * rate), round(a.absolute_end * rate), round(b.absolute_end * rate))
        for a, b in zip(*lines, strict=True) if a.absolute_end != b.absolute_end
    ]
    return extension_levels(*stems, windows)


def clip(source: Path, span: list[float], folder: Path, gain: float | None = None) -> dict:
    """Apply a supplied gain or match the excerpt to the listening level."""
    start, end = span
    duration = end - start
    dry = folder / "dry.flac"
    dest = folder / "listen.flac"
    fade = f"afade=t=in:d=0.025,afade=t=out:st={duration - 0.12}:d=0.12"
    cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin"]
    subprocess.run(
        [
            *cmd,
            "-ss",
            str(start),
            "-t",
            str(duration),
            "-i",
            source,
            "-map_metadata",
            "-1",
            "-af",
            fade,
            "-ar",
            "32000",
            "-ac",
            "2",
            "-sample_fmt",
            "s16",
            dry,
        ],
        check=True,
    )
    raw = audio_evidence(dry)
    if raw.get("lufs") is None or abs(raw["seconds"] - duration) > 0.15:
        raise ValueError(f"{source}: check duration and loudness")
    match = gain is None
    if match:
        gain = round(min(-23 - raw["lufs"], -2 - max(raw["sample_dbfs"], raw["true_dbtp"])), 2)
    subprocess.run([*cmd, "-i", dry, "-af", f"volume={gain}dB", "-sample_fmt", "s16", dest], check=True)
    level = audio_evidence(dest)
    if level.get("lufs") is None or (match and abs(level["lufs"] + 23) > 0.2) or level["true_dbtp"] > -1:
        raise ValueError(f"{source}: check listening levels before using this excerpt")
    data = dest.read_bytes()
    return {
        "sha256": sha256(data).hexdigest(),
        "gain_db": gain,
        "lufs": level["lufs"],
        "peak_dbtp": level["true_dbtp"],
        "data": b64encode(data).decode("ascii"),
    }


def pack(out: Path) -> None:
    rows = json.loads((out / "analysis.json").read_bytes())
    decisions = any("accent" in row["takes"] for row in rows)
    audio = {}
    with TemporaryDirectory() as tmp:
        for row in rows:
            if not row["takes"]:
                continue
            name = row["id"]
            reference = None
            gain = None
            clips = {}
            for kind, take in row["takes"].items():
                path = out / f"{name}_{kind}.flac"
                if sha256(path.with_suffix(".mid").read_bytes()).hexdigest() != take["midi_sha256"]:
                    raise ValueError(f"{name}: MIDI changed after preparation")
                # Require the same digital lead-in and a realized change within the edit.
                start, end = row["excerpt_s"]
                lead = row["lead_in_s"]
                pcm = subprocess.check_output(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-nostdin",
                        "-ss",
                        str(start),
                        "-t",
                        str(end - start),
                        "-i",
                        path,
                        "-ac",
                        "2",
                        "-ar",
                        "32000",
                        "-f",
                        "f32le",
                        "-",
                    ]
                )
                prefix = round((lead - 0.02) * 32000) * 8
                first = round(lead * 32000) * 8
                last = round((1 + WIDTH) * lead * 32000) * 8
                if kind == "original":
                    reference = pcm
                    if not decisions:
                        clips["statement"] = clip(path, row["statement_s"], Path(tmp))
                if len(pcm) != len(reference) or pcm[:prefix] != reference[:prefix]:
                    raise ValueError(f"{path}: pre-edit audio differs")
                if kind != "original":
                    # Null test before level matching. This is a signal difference, not audibility.
                    ref = array("f", reference[first:last])
                    alt = array("f", pcm[first:last])
                    if sys.byteorder == "big":
                        ref.byteswap()
                        alt.byteswap()
                    delta = sum((x - y) ** 2 for x, y in zip(alt, ref))
                    if not delta:
                        raise ValueError(f"{path}: unchanged waveform")
                    take["residual_db"] = round(10 * log10(delta / sum(x * x for x in ref)), 1)
                clips[kind] = clip(path, row["excerpt_s"], Path(tmp), gain)
                if decisions and kind == "original":
                    gain = clips[kind]["gain_db"]
                    clips["statement"] = clip(path, row["statement_s"], Path(tmp), gain)
                if decisions and kind == "gate":
                    take["extension"] = gate_evidence(out, row)
            if len({c["sha256"] for c in clips.values()}) != len(clips):
                raise ValueError(f"{name}: duplicate audio")
            row["clips"] = clips
            audio[name] = {k: c.pop("data") for k, c in clips.items()}
            print(name, "LUFS", [c["lufs"] for c in clips.values()], flush=True)
    body = {"protocol": 2 if decisions else 1, "rows": rows}
    body["study"] = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    (out / "study.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    body["audio"] = audio
    template = (HERE / "returns.html").read_text(encoding="utf-8")
    html = template.replace("__STUDY__", json.dumps(body, ensure_ascii=False).replace("<", r"\u003c"))
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / "review.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>BeatFlow · Theme return review</title>'
        '<meta http-equiv="refresh" content="0; url=index.html#results">'
        '<a href="index.html#results">Review the theme returns</a></html>',
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "onset", "decisions", "pack"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    directory = args.out or ROOT / "outputs" / (args.action if args.action in ("onset", "decisions") else "returns")
    if args.action != "pack":
        prepare(directory, onset=args.action == "onset", decisions=args.action == "decisions")
    else:
        pack(directory)

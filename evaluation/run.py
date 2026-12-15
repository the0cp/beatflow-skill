# SPDX-License-Identifier: GPL-3.0-only
"""Evaluate BeatFlow artifacts against explicit briefs, independently of generation."""

from __future__ import annotations

import argparse
from array import array
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
from typing import Literal
from urllib.parse import quote

import mido
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "beatflow-skill" / "scripts"))

from beatflow_core.inspect_midi import midi_performance
from beatflow_core.performance import Performance, Selection

HERE = Path(__file__).resolve().parent


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track: str
    bars: tuple[PositiveInt, PositiveInt]
    expect: Literal["present", "silent", "enters", "kick4"] | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    style: str
    brief: str
    question: str
    bpm: PositiveInt
    meter: str = Field(pattern=r"^[1-9]\d*/[1-9]\d*$")
    bars: PositiveInt
    tracks: PositiveInt | None = None
    parts: dict[str, int | Literal["drums"]] = Field(min_length=1)
    windows: list[Window] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_parts(self) -> Case:
        for part, program in self.parts.items():
            if not part or (program != "drums" and not 0 <= program <= 127):
                raise ValueError(f"Invalid GM part {part!r} / {program}")
        for win in self.windows:
            first, last = win.bars
            if win.track not in self.parts or not first <= last <= self.bars:
                raise ValueError(f"Unknown part or invalid bar range: {win}")
            if win.expect == "kick4" and (self.meter != "4/4" or self.parts[win.track] != "drums"):
                raise ValueError("kick4 requires a drum part in 4/4")
        return self


class Suite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    kind: Literal["snapshot", "briefs"]
    folder: str
    cases: list[Case] = Field(min_length=1)


def repeated_bars(perf: Performance) -> tuple[int, int, int] | None:
    """Longest non-overlapping run of identical, nonempty bars of note starts."""
    measure = perf.meter.measure
    bars = [[] for _ in range(perf.length // measure)]
    for n in perf.notes:
        index, offset = divmod(n.absolute_onset, measure)
        if index < len(bars):
            bars[index].append((offset, n.source.track_id, n.source.channel, n.pitch, n.duration, n.velocity))
    patterns = [tuple(sorted(bar)) for bar in bars]
    longest = 0
    found = None
    for separation in range(1, len(patterns)):
        count = 0
        for i in range(separation, len(patterns)):
            if not patterns[i] or patterns[i] != patterns[i - separation]:
                count = 0
                continue
            count += 1
            if count > longest:
                longest = count
                found = i + 2 - count - separation, i + 2 - count, count
            if count == separation:
                break
    return found


def midi_evidence(path: Path, case: Case) -> dict:
    perf = midi_performance(path)
    file = mido.MidiFile(path)
    measure = perf.meter.measure
    meter = f"{perf.meter.numerator}/{perf.meter.denominator}"
    # Apply channel programs in playback order, including changes on a separate track.
    events = []
    for index, track in enumerate(file.tracks):
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type in ("set_tempo", "program_change") or (msg.type == "note_on" and msg.velocity):
                events.append((tick, index, msg))
    tempos = {0: 500000}
    programs = [0] * 16
    used = [set() for _ in file.tracks]
    for tick, index, msg in sorted(events, key=lambda e: e[0]):
        if msg.type == "set_tempo":
            tempos[tick] = msg.tempo
        elif msg.type == "program_change":
            programs[msg.channel] = msg.program
        else:
            used[index].add("drums" if msg.channel == 9 else programs[msg.channel])
    if 0 in tempos.values():
        raise ValueError("Invalid zero MIDI tempo")
    changes = sorted(tempos.items())

    def seconds(quarter: Fraction) -> float:
        remaining = quarter * file.ticks_per_beat
        total = 0.0
        for start, tempo in reversed(changes):
            if remaining > start:
                total += mido.tick2second(remaining - start, file.ticks_per_beat, tempo)
                remaining = start
        return round(total, 3)

    checks = []

    def check(name, target, actual):
        checks.append(dict(name=name, target=target, actual=actual, match=actual == target))

    bpms = sorted({round(mido.tempo2bpm(tempo), 2) for tempo in tempos.values()})
    check("BPM", [case.bpm], bpms)
    check("Meter", case.meter, meter)
    check("Bars", str(case.bars), str(perf.length / measure))
    if case.tracks is not None:
        check("Active tracks", case.tracks, sum(bool(p) for p in used))
    names = [t.name for t in file.tracks]
    parts = {}
    for name, program in case.parts.items():
        actual = "missing" if name not in names else "ambiguous"
        if names.count(name) == 1:
            parts[name] = index = names.index(name)
            actual = sorted(used[index], key=str)
        check(f"GM · {name}", [program], actual)

    windows = []
    for win in case.windows:
        first, last = win.bars
        index = parts.get(win.track)
        label = f"{win.track} · {first}–{last}"
        if index is None or not used[index] or last * measure > perf.length:
            if win.expect:
                check(label, win.expect, "unavailable")
            windows.append({"label": label, "unavailable": True})
            continue
        summary, notes = perf.select(Selection(track=str(index), bars=win.bars))
        w = summary["windows"][0]
        start = (first - 1) * measure
        attacks = {n.absolute_onset for n in notes if n.absolute_onset >= start}
        density = Counter(1 + t // measure for t in attacks)
        if win.expect == "enters":
            entry = next(n for n in perf.notes if n.source.track_id == str(index))
            check(label + " · first bar", first, 1 + entry.absolute_onset // measure)
        elif win.expect == "kick4":
            kicks = {n.absolute_onset for n in notes if n.event_type == "drum" and n.pitch in (35, 36)}
            hits = sum(start + i in kicks for i in range(4 * (last - first + 1)))
            check(label + " · kick beats", 4 * (last - first + 1), hits if meter == "4/4" else "wrong meter")
        elif win.expect:
            check(label, win.expect, "present" if notes else "silent")
        gap = w["longest_internal_gap"]
        windows.append({
            "label": label, "start_s": seconds(start), "end_s": seconds(last * measure),
            "attacks": w["attacks"], "held_in": w["held_in"],
            "attacks_per_bar": [density[b] for b in range(first, last + 1)],
            "repeat_bars": summary["rhythm"]["same_rhythm_as_previous_bar"],
            "gap_quarters": gap["quarters"] if gap else None,
            "to_next_quarters": w["gap_quarters"], "fast_run": w["longest_fast_run"],
        })

    overlaps = []
    sounding = {}
    for n in perf.notes:
        key = (n.source.channel, n.pitch)
        if n.event_type == "pitched" and sounding.get(key, 0) > n.absolute_onset:
            overlaps.append({"track": names[int(n.source.track_id)], "pitch": n.pitch,
                             "bar": 1 + n.absolute_onset // measure, "time_s": seconds(n.absolute_onset)})
        sounding[key] = max(sounding.get(key, 0), n.absolute_end)
    density = Counter(1 + n.absolute_onset // measure for n in perf.notes)
    repeat = None
    if match := repeated_bars(perf):
        a, b, count = match
        repeat = {"first": a, "second": b, "bars": count,
                  "first_s": seconds((a - 1) * measure), "second_s": seconds((b - 1) * measure)}
    return {"status": "matched" if all(c["match"] for c in checks) else "mismatch",
            "checks": checks, "notes": len(perf.notes), "seconds": seconds(perf.length),
            "literal_repeat": repeat,
            "notes_per_bar": [density[b] for b in range(1, math.ceil(perf.length / measure) + 1)],
            "windows": windows, "overlaps": overlaps}


def audio_evidence(path: Path) -> dict:
    if not path.is_file():
        return {"status": "missing"}
    if not shutil.which("ffmpeg"):
        return {"status": "unavailable", "reason": "FFmpeg unavailable"}
    # Measure levels before downmixing. Use mono only for the spectral summary.
    filters = ("silencedetect=n=-55dB:d=1,ebur128=peak=sample+true:framelog=verbose,"
               "aformat=channel_layouts=mono,aspectralstats=win_size=4096:overlap=0,"
               "ametadata=print:key=lavfi.aspectralstats.1.centroid:file=-")
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror", "-progress", "pipe:2",
         "-i", str(path), "-map", "0:a:0", "-af", filters, "-f", "null", "-"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode:
        return {"status": "error", "reason": proc.stderr.strip()[-360:]}
    summary = proc.stderr.rsplit("Summary:", 1)[-1]
    levels = re.findall(r"\b(?:I|LRA|Peak):\s+([-+\d.]+|-inf)\s+(?:LUFS|LU|dBFS)", summary)
    times = re.findall(r"out_time_us=(\d+)", proc.stderr)
    if len(levels) != 4 or not times:
        return {"status": "error", "reason": "Incomplete FFmpeg loudness or timing data"}
    loudness, lra, sample, peak = [None if x == "-inf" else float(x) for x in levels]
    duration = int(times[-1]) / 1e6
    spans = []
    for start, end in re.findall(r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", proc.stderr, re.S):
        place = "head" if float(start) < .1 else "tail" if float(end) >= duration - .1 else "inside"
        spans.append(dict(start_s=float(start), end_s=float(end), position=place))
    centroids = [float(v) for v in re.findall(r"\.centroid=([^\s]+)", proc.stdout)]
    finite = [x for x in centroids if math.isfinite(x) and x > 0]
    # A loud last frame can indicate a truncated release. Check both channels.
    tail = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-sseof", "-0.25", "-i", str(path),
         "-map", "0:a:0", "-ar", "24000", "-ac", "2", "-f", "f32le", "-"],
        capture_output=True,
    )
    samples = array("f", tail.stdout[-960 * 4:])
    if sys.byteorder == "big":
        samples.byteswap()
    end_peak = max(map(abs, samples), default=0)
    return {"status": "measured", "seconds": round(duration, 3), "lufs": loudness, "lra_lu": lra,
            "sample_dbfs": sample, "true_dbtp": peak, "silence": spans,
            "last_20ms_dbfs": round(20 * math.log10(end_peak), 1) if end_peak and not tail.returncode else None,
            "centroid_hz": round(statistics.median(finite)) if finite else None}


def evaluate(case: Case, folder: Path, out: Path, skip_audio: bool = False) -> dict:
    stem = folder / case.id
    midi = stem.with_suffix(".mid")
    audio = stem.with_suffix(".mp3")
    result = case.model_dump(include={"id", "style", "brief", "question", "bpm"})
    for name, path in (("midi", midi), ("audio", audio)):
        if path.is_file():
            result[name + "_url"] = quote(Path(os.path.relpath(path, out)).as_posix())
            result[name + "_sha256"] = sha256(path.read_bytes()).hexdigest()
    result["midi"] = {"status": "missing"}
    if midi.is_file():
        try:
            result["midi"] = midi_evidence(midi, case)
        except (OSError, EOFError, ValueError) as exc:
            result["midi"] = {"status": "error", "reason": str(exc) or type(exc).__name__}
    result["audio"] = {"status": "skipped"} if skip_audio else audio_evidence(audio)
    attempts = []
    previous = [p for p in folder.glob(case.id + ".attempt*.json") if p.stem.split(".attempt")[-1].isdigit()]
    previous.sort(key=lambda p: int(p.stem.split(".attempt")[-1]))
    for path in [*previous, stem.with_suffix(".report.json")]:
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        issues = report.get("errors", []) + report.get("validation", {}).get("issues", [])
        attempts.append({"file": path.name, "ok": report["ok"],
                         "codes": sorted({issue["code"] for issue in issues})})
    result["attempts"] = attempts
    return result


def match_level(row: dict, folder: Path, out: Path) -> None:
    audio = row["audio"]
    if audio.get("lufs") is None or audio.get("true_dbtp") is None or audio.get("sample_dbfs") is None:
        return
    # Constant gain preserves musical dynamics. Leave headroom at both measured peaks.
    gain = round(min(-23 - audio["lufs"], -2 - max(audio["true_dbtp"], audio["sample_dbfs"])), 2)
    dest = out / "listening" / (row["id"] + ".flac")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(folder / (row["id"] + ".mp3")),
         "-map", "0:a:0", "-map_metadata", "-1", "-af", f"volume={gain}dB",
         "-c:a", "flac", "-sample_fmt", "s16", str(dest)], check=True,
    )
    row["listening"] = {"url": dest.relative_to(out).as_posix(), "gain_db": gain}


def summarize(rows: list[dict]) -> dict:
    checks = [c for row in rows for c in row["midi"].get("checks", [])]
    logged = [row["attempts"] for row in rows if row["attempts"]]
    levels = [r["audio"]["lufs"] for r in rows if r["audio"].get("lufs") is not None]
    return {
        "cases": len(rows),
        "midi_status": dict(Counter(r["midi"]["status"] for r in rows)),
        "matched_checks": sum(c["match"] for c in checks), "observed_checks": len(checks),
        "cases_with_logs": len(logged), "first_logged_exports": sum(a[0]["ok"] for a in logged),
        "total_logged_attempts": sum(len(a) for a in logged),
        "audio_status": dict(Counter(r["audio"]["status"] for r in rows)),
        "lufs_range": [min(levels), max(levels)] if levels else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", type=Path, nargs="*", default=[HERE / "examples.json"])
    parser.add_argument("--out", type=Path, default=HERE.parent / "outputs" / "evaluation")
    audio = parser.add_mutually_exclusive_group()
    audio.add_argument("--skip-audio", action="store_true", help="Skip FFmpeg measurements")
    audio.add_argument("--match", action="store_true", help="Make level-matched listening copies")
    args = parser.parse_args()
    suites = []
    ids = set()
    failed = False
    for path in args.suites:
        raw = path.read_bytes()
        suite = Suite.model_validate_json(raw)
        folder = path.resolve().parent / suite.folder
        rows = []
        for case in suite.cases:
            if case.id in ids:
                parser.error(f"Duplicate case ID: {case.id}")
            ids.add(case.id)
            row = evaluate(case, folder, args.out, args.skip_audio)
            if args.match:
                match_level(row, folder, args.out)
            print(case.id, row["midi"]["status"], row["audio"]["status"], flush=True)
            failed |= row["midi"]["status"] != "matched" or row["audio"]["status"] == "error"
            failed |= args.match and "listening" not in row
            rows.append(row)
        suites.append({"name": suite.name, "kind": suite.kind, "summary": summarize(rows), "cases": rows,
                       "manifest_sha256": sha256(raw).hexdigest()})
    data = json.dumps({"suites": suites}, ensure_ascii=False, indent=2, allow_nan=False)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(data + "\n", encoding="utf-8")
    template = (HERE / "report.html").read_text(encoding="utf-8")
    page = template.replace("__BEATFLOW_DATA__", data.replace("<", r"\u003c"))
    (args.out / "index.html").write_text(page, encoding="utf-8")
    print(args.out / "index.html")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

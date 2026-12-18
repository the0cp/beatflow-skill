# SPDX-License-Identifier: GPL-3.0-only
"""Listening copies. All musical choices come from the realized score."""

import subprocess
import sys
import wave
from array import array
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

from .composition_models import Composition
from .performance import Performance, Selection
from .realized_score import RealizedScore
from .renderer import render_excerpt


def audition(song: Composition, score: RealizedScore, selection: Selection, context: int, out: Path) -> dict:
    if not (selection.track or selection.voice):
        raise ValueError("Choose a track or voice to isolate.")
    perf = Performance.from_score(song, score)
    start, end = perf.bounds(selection)
    if end > perf.length:
        raise ValueError("Selection extends past the end of the piece.")
    extra = context * perf.meter.measure
    left, right = max(Fraction(), start - extra), min(perf.length, end + extra)
    report, notes = perf.select(replace(selection, events=True))
    if not notes:
        raise ValueError("No notes in the selected part and range.")
    # Use the tempo as encoded in MIDI, including its microsecond rounding.
    seconds = Fraction(mido.bpm2tempo(song.bpm), 1_000_000)
    for event, n in zip(report["events"], notes, strict=True):
        event["song_s"] = round(float(n.absolute_onset * seconds), 6)
        event["clip_s"] = round(float((max(left, n.absolute_onset) - left) * seconds), 6)
        event["clip_end_s"] = round(float((min(right, n.absolute_end) - left) * seconds), 6)
    render_excerpt(song, score, out / "mix.mid", left, right)
    for name in ("focus", "backing"):
        # Track and voice ownership are constant within each segment.
        parts = tuple(
            seg for seg in score.segments
            if seg.notes and selection.matches(seg.notes[0]) == (name == "focus")
        )
        render_excerpt(song, RealizedScore(parts), out / f"{name}.mid", left, right)
    return {
        "selection_q": [str(start), str(end)], "excerpt_q": [str(left), str(right)],
        "excerpt_s": [round(float(q * seconds), 6) for q in (left, right)],
        "selection_in_clip_s": [round(float((q - left) * seconds), 6) for q in (start, end)],
        "performance": report,
    }


def render_wav(song: mido.MidiFile, output: Path, soundfont: Path, vlc: str, gain: float | None = None) -> None:
    """Allow three seconds of decay. Historical studies use the VLC default gain."""
    tempo = next(m.tempo for m in song.tracks[0] if m.type == "set_tempo")
    preview = mido.MidiFile(type=1, ticks_per_beat=song.ticks_per_beat)
    preview.tracks = [song.tracks[0].copy(), *song.tracks[1:]]
    preview.tracks[0].append(mido.Message(
        "control_change", channel=0, control=123, value=0,
        time=round(mido.second2tick(3, song.ticks_per_beat, tempo)),
    ))
    with TemporaryDirectory(dir=output.parent) as tmp:
        source = Path(tmp).resolve() / "score.mid"
        preview.save(source)
        try:
            subprocess.run([
                vlc, "-I", "dummy", "--no-one-instance", "--no-video", "--no-media-library",
                "--no-repeat", "--no-loop", "--soundfont=" + str(soundfont.resolve(strict=True)),
                *([f"--synth-gain={gain}"] if gain is not None else []),
                "--sout=#transcode{acodec=s16l,channels=2,samplerate=44100}:std{access=file,mux=wav,dst=take.wav}",
                "--play-and-exit", source,
            ], cwd=tmp, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=100)
        except subprocess.SubprocessError as exc:
            raise ValueError(f"VLC failed to render {output.name}: {exc}") from exc
        wav = source.with_name("take.wav")
        try:
            with wave.open(str(wav)) as audio:
                if audio.getnframes() / audio.getframerate() < song.length:
                    raise ValueError(f"VLC stopped before the end of {output.name}")
                audible = False
                for block in iter(lambda: audio.readframes(32768), b""):
                    samples = array("h", block)
                    if sys.byteorder == "big":
                        samples.byteswap()
                    if gain is not None and (32767 in samples or -32768 in samples):
                        raise ValueError(f"{output.name} reached full scale. Lower --synth-gain for all takes.")
                    audible = audible or any(samples)
                if not audible and any(m.type == "note_on" and m.velocity for t in song.tracks for m in t):
                    raise ValueError(f"VLC rendered only silence for {output.name}. Check the SoundFont.")
        except (FileNotFoundError, EOFError, wave.Error) as exc:
            raise ValueError(f"No usable WAV for {output.name}. Check VLC MIDI support and the SoundFont.") from exc
        wav.replace(output)

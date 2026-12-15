# SPDX-License-Identifier: GPL-3.0-only
"""Render pilot stems with VLC FluidSynth and FFmpeg. Supply a local SoundFont."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import mido


def render(out: Path, sf: Path, vlc: str) -> None:
    stems = out / "stems"
    stems.mkdir(exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"]
    for row in json.loads((out / "analysis.json").read_bytes()):
        if not row["takes"]:
            continue
        name = row["id"]
        groups = [row["track"], "Bass", "bed"]
        for kind in ("original", "pitch", "gate", "bass"):
            source_midi = out / f"{name}_{kind}.mid"
            if sha256(source_midi.read_bytes()).hexdigest() != row["takes"][kind]["midi_sha256"]:
                raise ValueError(f"Unexpected source MIDI: {source_midi}")
            mid = mido.MidiFile(source_midi)
            changed = "Bass" if kind == "bass" else row["track"]
            inputs = []
            for part in groups:
                stem = stems / f"{name}_{kind if part == changed else 'original'}_{part}.flac"
                inputs.extend(["-i", stem])
                if kind != "original" and part != changed:
                    continue
                with TemporaryDirectory(dir=out) as scratch:
                    folder = Path(scratch)
                    song = mido.MidiFile(type=1, ticks_per_beat=mid.ticks_per_beat)
                    song.tracks = [mid.tracks[0].copy()]
                    for track in mid.tracks[1:]:
                        if part == track.name or (part == "bed" and track.name not in groups[:2]):
                            song.tracks.append(track.copy())
                    tempo = next(m.tempo for m in song.tracks[0] if m.type == "set_tempo")
                    song.tracks[0].append(
                        mido.Message(
                            "control_change",
                            channel=0,
                            control=123,
                            value=0,
                            time=round(mido.second2tick(3, song.ticks_per_beat, tempo)),
                        )
                    )
                    source = folder / "score.mid"
                    song.save(source)
                    subprocess.run(
                        [
                            vlc,
                            "-I",
                            "dummy",
                            "--no-one-instance",
                            "--no-video",
                            "--no-media-library",
                            "--no-repeat",
                            "--no-loop",
                            "--soundfont=" + str(sf),
                            "--sout=#transcode{acodec=s16l,channels=2,samplerate=44100}:std{access=file,mux=wav,dst=take.wav}",
                            "--play-and-exit",
                            source,
                        ],
                        cwd=folder,
                        check=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        timeout=100,
                    )
                    subprocess.run(
                        [*cmd, "-i", "take.wav", "-map_metadata", "-1", stem], cwd=folder, check=True
                    )
            subprocess.run(
                [
                    *cmd,
                    *inputs,
                    "-filter_complex",
                    "amix=inputs=3:duration=longest:normalize=1",
                    "-sample_fmt",
                    "s32",
                    "-c:a",
                    "flac",
                    out / f"{name}_{kind}.flac",
                ],
                check=True,
            )
            print(name, kind, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("soundfont", type=Path)
    parser.add_argument("--vlc", default="vlc", help="VLC command or absolute executable path")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "outputs/returns")
    args = parser.parse_args()
    render(args.out.resolve(), args.soundfont.resolve(strict=True), args.vlc)

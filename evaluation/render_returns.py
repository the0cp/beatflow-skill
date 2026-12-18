# SPDX-License-Identifier: GPL-3.0-only
"""Render pilot stems with VLC FluidSynth and FFmpeg. Supply a local SoundFont."""

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import mido

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "beatflow-skill" / "scripts"))

from beatflow_core.audition import render_wav


def render(out: Path, sf: Path, vlc: str) -> None:
    stems = out / "stems"
    stems.mkdir(exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"]
    for row in json.loads((out / "analysis.json").read_bytes()):
        if not row["takes"]:
            continue
        name = row["id"]
        groups = [row["track"], "Bass", "bed"]
        for kind in row["takes"]:
            source_midi = out / f"{name}_{kind}.mid"
            if sha256(source_midi.read_bytes()).hexdigest() != row["takes"][kind]["midi_sha256"]:
                raise ValueError(f"Unexpected source MIDI: {source_midi}")
            mid = mido.MidiFile(source_midi)
            changed = "Bass" if kind in ("bass", "reply") else row["track"]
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
                    render_wav(song, folder / "take.wav", sf, vlc)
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

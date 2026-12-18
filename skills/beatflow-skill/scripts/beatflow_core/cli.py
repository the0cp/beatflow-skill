# SPDX-License-Identifier: GPL-3.0-only
"""BeatFlow CLI."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, get_args

from pydantic import ValidationError

from . import __version__
from .composition_compiler import CompositionCompileError, realize_composition
from .composition_diagnostics import compare_compositions, compare_revisions, diagnose_composition
from .composition_models import Composition, MusicalFunction
from .composition_validation import validate_composition
from .inspect_midi import inspect_midi, midi_performance
from .performance import Performance, Selection, compare_performances
from .renderer import render_composition, render_excerpt


def _atomic_text(destination: Path, text: str) -> None:
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(destination)


def _write_json(payload: Any, output: str | None = None) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if output:
        _atomic_text(Path(output), text)
    else:
        print(text, end="")


def _load_composition(path: str | Path) -> Composition:
    source = Path(path).expanduser().resolve()
    return Composition.model_validate_json(source.read_text(encoding="utf-8"))


def _load_script(path: str | Path) -> Composition:
    source = Path(path).expanduser().resolve()
    spec = importlib.util.spec_from_file_location("beatflow_user_composition", source)
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not load composition script: {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    build = getattr(module, "build", None)
    if not callable(build):
        raise TypeError("Composition script must define build().")
    value = build()
    return value if isinstance(value, Composition) else Composition.model_validate(value)


def _error(error: Exception, source: str | None = None) -> dict[str, Any]:
    if isinstance(error, CompositionCompileError) and error.report is not None:
        return {"ok": False, "source": source, "errors": [i.model_dump(mode="json") for i in error.report.issues]}
    if isinstance(error, ValidationError):
        return {
            "ok": False,
            "errors": [
                {
                    "code": "schema_error",
                    "path": ".".join(str(part) for part in item["loc"]),
                    "message": item["msg"],
                }
                for item in error.errors(include_url=False)
            ],
        }
    return {"ok": False, "source": source, "error": str(error)}


def command_compose(args: argparse.Namespace) -> int:
    try:
        composition = _load_script(args.script)
        if args.composition:
            _atomic_text(
                Path(args.composition),
                composition.model_dump_json(indent=2) + "\n",
            )
        validation = validate_composition(composition)
        diagnostics = diagnose_composition(composition)
        payload: dict[str, Any] = {
            "ok": validation.valid and diagnostics.structurally_valid,
            "composition": composition.title,
            "validation": validation.model_dump(mode="json"),
            "diagnostics": diagnostics.model_dump(mode="json"),
        }
        if not validation.valid or not diagnostics.structurally_valid:
            if args.report:
                _write_json(payload, args.report)
            _write_json(payload)
            return 2
        score = realize_composition(composition, _validated=True)
        summary = render_composition(composition, args.midi, score=score)
        payload["render"] = summary.model_dump(mode="json")
        payload["inspection"] = inspect_midi(args.midi)
        if args.report:
            _write_json(payload, args.report)
        _write_json(
            {
                "ok": True,
                "composition": composition.title,
                "midi": summary.output,
                "notes": summary.notes,
                "seconds": summary.seconds,
                "warnings": diagnostics.warnings,
                "report": str(Path(args.report).expanduser().resolve()) if args.report else None,
            }
        )
        return 0
    except (OSError, ValueError, TypeError, ValidationError) as error:
        _write_json(_error(error, args.script), args.report)
        return 2


def command_analyze(args: argparse.Namespace) -> int:
    try:
        composition = _load_composition(args.composition)
        validation = validate_composition(composition)
        diagnostics = diagnose_composition(composition)
        payload = {
            "validation": validation.model_dump(mode="json"),
            "diagnostics": diagnostics.model_dump(mode="json"),
        }
        _write_json(payload, args.output)
        return 0 if validation.valid and diagnostics.structurally_valid else 2
    except (OSError, ValueError, ValidationError) as error:
        _write_json(_error(error, args.composition), args.output)
        return 2


def _selection(args: argparse.Namespace) -> Selection:
    def bounds(value, label, low, high):
        if value is None:
            return None
        parts = value.split(":")
        if len(parts) == 2 and all(p.isdecimal() for p in parts):
            first, last = map(int, parts)
            if low <= first <= last <= high:
                return first, last
        raise ValueError(f"Expected {label} as FIRST:LAST within {low}..{high}.")

    scope = {
        "bars": bounds(args.bars, "--bars", 1, 1_000_000), "phrase": args.phrase,
        "track": args.track, "voice": args.voice,
    }
    if args.command in ("revise", "audition"):
        return Selection(**scope)
    if args.function_name and args.function_name not in get_args(MusicalFunction):
        raise ValueError(f"Unknown musical function '{args.function_name}'.")
    return Selection(
        **scope, function=args.function_name,
        pitch_range=bounds(args.pitch_range, "--pitch-range", 0, 127),
        window_bars=args.window_bars, events=args.events,
        top=args.top, exclude=tuple(args.exclude_event),
    )


def command_audition(args: argparse.Namespace) -> int:
    from mido import MidiFile

    from .audition import audition, render_wav

    try:
        if args.context < 0:
            raise ValueError("--context must be non-negative.")
        out = args.out.expanduser().resolve()
        if out.exists() and any(out.iterdir()):
            raise ValueError("Use a fresh --out directory for each take.")
        if not 0 < args.synth_gain <= 10:
            raise ValueError("--synth-gain must be above zero and at most 10.")
        soundfont = args.soundfont.expanduser().resolve(strict=True) if args.soundfont else None
        song = _load_composition(args.source)
        report = audition(song, realize_composition(song), _selection(args), args.context, out)
        if soundfont:
            for part in ("mix", "focus", "backing"):
                render_wav(MidiFile(out / f"{part}.mid"), out / f"{part}.wav", soundfont, args.vlc, args.synth_gain)
            report.update(soundfont=soundfont.name, synth_gain=args.synth_gain)
        report["source"] = str(Path(args.source).resolve())
        _write_json(report, out / "cues.json")
        _write_json({"ok": True, "out": str(out), "audio": bool(soundfont),
                     "selection_in_clip_s": report["selection_in_clip_s"], "excerpt_s": report["excerpt_s"]})
        return 0
    except (OSError, ValueError) as error:
        _write_json(_error(error, args.source))
        return 2


def command_revise(args: argparse.Namespace) -> int:
    from .revision import apply_revision

    try:
        if args.context < 0:
            raise ValueError("--context must be non-negative.")
        out = args.out.expanduser().resolve()
        inputs = {Path(path).expanduser().resolve() for path in (args.source, args.edits)}
        files = ("revised.json", "revised.mid", "before.clip.mid", "after.clip.mid", "revision.json")
        if inputs.intersection((out / name).resolve() for name in files):
            raise ValueError("Use a separate --out directory to preserve the inputs.")
        selection = _selection(args)
        base = _load_composition(args.source)
        edits = json.loads(Path(args.edits).expanduser().read_bytes())
        result, old_score, new_score, protected = apply_revision(base, selection, edits)
        before = Performance.from_score(base, old_score)
        after = Performance.from_score(result, new_score)
        start, end = before.bounds(selection)
        extra = args.context * before.meter.measure
        left, right = max(0, start - extra), min(before.length, end + extra)
        comparison = compare_performances([before, after], selection)
        pair = comparison["pairs"][0]
        summary = {
            "ok": True, "out": str(out), "protected_notes": protected, "protected_notes_changed": 0,
            "removed": pair["removed"]["count"], "added": pair["added"]["count"],
            "selection_q": [str(start), str(end)], "excerpt_q": [str(left), str(right)],
        }
        _atomic_text(out / "revised.json", result.model_dump_json(indent=2) + "\n")
        render_composition(result, out / "revised.mid", score=new_score)
        render_excerpt(base, old_score, out / "before.clip.mid", left, right)
        render_excerpt(result, new_score, out / "after.clip.mid", left, right)
        _write_json({**summary, "edits": edits, "performance": comparison}, out / "revision.json")
        _write_json(summary)
        return 0
    except (OSError, ValueError, ValidationError) as error:
        _write_json(_error(error, args.source))
        return 2


def command_compare(args: argparse.Namespace) -> int:
    try:
        selection = _selection(args)
        midi = [Path(p).suffix.lower() in {".mid", ".midi"} for p in args.compositions]
        if any(midi):
            if not all(midi) or args.revision:
                raise ValueError("Use only MIDI or only Composition files. --revision requires Composition JSON.")
            payload = {
                "performance": compare_performances([midi_performance(p) for p in args.compositions], selection),
                "quality_score": None,
            }
        elif args.revision:
            compositions = [_load_composition(path) for path in args.compositions]
            if len(compositions) != 2:
                raise ValueError("compare --revision requires exactly two compositions.")
            payload = compare_revisions(compositions[0], compositions[1], selection)
        else:
            payload = compare_compositions([_load_composition(p) for p in args.compositions], selection)
        _write_json(payload, args.output)
        return 0
    except (OSError, EOFError, ValueError, ValidationError) as error:
        _write_json(_error(error), args.output)
        return 2


def command_inspect(args: argparse.Namespace) -> int:
    try:
        selection = _selection(args)
        if args.schema:
            if selection != Selection():
                raise ValueError("Selection options need a MIDI or Composition file.")
            payload = Composition.model_json_schema()
        elif args.source:
            path = Path(args.source)
            midi = path.suffix.lower() in {".mid", ".midi"}
            if selection != Selection():
                if midi:
                    performance = midi_performance(path)
                else:
                    composition = _load_composition(path)
                    performance = Performance.from_score(composition, realize_composition(composition))
                payload = {"performance": performance.select(selection)[0]}
            elif midi:
                payload = inspect_midi(path)
            else:
                composition = _load_composition(path)
                payload = {
                    "composition": composition.model_dump(mode="json"),
                    "validation": validate_composition(composition).model_dump(mode="json"),
                }
        else:
            raise ValueError("inspect requires a MIDI/Composition path or --schema.")
        _write_json(payload, args.output)
        return 0
    except (OSError, EOFError, ValueError, ValidationError) as error:
        _write_json(_error(error, args.source), args.output)
        return 2


def _smoke_composition() -> Composition:
    return Composition.model_validate(
        {
            "title": "BeatFlow self-check",
            "bpm": 120,
            "tracks": [
                {
                    "id": "lead",
                    "name": "Lead",
                    "monophonic": True,
                    "register_low": 48,
                    "register_high": 72,
                    "center_pitch": 60,
                }
            ],
            "sections": [
                {
                    "id": "main",
                    "name": "Main",
                    "length_bars": 1,
                    "harmony": [
                        {
                            "onset": {"numerator": 0},
                            "duration": {"numerator": 4},
                            "symbol": "Cmaj7",
                        }
                    ],
                    "segments": [
                        {
                            "id": "line",
                            "name": "Line",
                            "track_id": "lead",
                            "functions": ["foreground"],
                            "start": {"numerator": 0},
                            "duration": {"numerator": 4},
                            "events": [
                                {
                                    "type": "pitched",
                                    "onset": {"numerator": 0},
                                    "duration": {"numerator": 1},
                                    "target": {"basis": "chord", "degree": 1},
                                },
                                {
                                    "type": "pitched",
                                    "onset": {"numerator": 1},
                                    "duration": {"numerator": 1},
                                    "target": {"basis": "chord", "degree": 3},
                                },
                            ],
                        }
                    ],
                }
            ],
            "timeline": [{"id": "play", "section_id": "main"}],
        }
    )


def command_self_check(args: argparse.Namespace) -> int:
    try:
        composition = _smoke_composition()
        validation = validate_composition(composition)
        with tempfile.TemporaryDirectory(prefix="beatflow-") as directory:
            output = Path(directory) / "self-check.mid"
            summary = render_composition(composition, output)
            inspection = inspect_midi(output)
        payload = {
            "ok": validation.valid and summary.notes == 2 and inspection["notes"] == 2,
            "version": __version__,
            "validation_errors": validation.errors,
            "notes": summary.notes,
            "midi_tracks": summary.midi_tracks,
        }
        _write_json(payload)
        return 0 if payload["ok"] else 2
    except Exception as error:
        _write_json(_error(error))
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="beatflow")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    compose = commands.add_parser("compose", help="Build a trusted script and render MIDI.")
    compose.add_argument("script")
    compose.add_argument("--midi", required=True)
    compose.add_argument("--composition", help="Save resumable Composition JSON before rendering.")
    compose.add_argument("--report")
    compose.set_defaults(function=command_compose)

    analyze = commands.add_parser("analyze", help="Validate and diagnose a Composition.")
    analyze.add_argument("composition")
    analyze.add_argument("--output")
    analyze.set_defaults(function=command_analyze)

    compare = commands.add_parser("compare", help="Compare candidates or two revisions.")
    compare.add_argument("compositions", nargs="+")
    compare.add_argument("--revision", action="store_true")
    compare.add_argument("--output")
    compare.set_defaults(function=command_compare)

    inspect = commands.add_parser("inspect", help="Inspect MIDI, Composition JSON, or schema.")
    inspect.add_argument("source", nargs="?")
    inspect.add_argument("--schema", action="store_true")
    inspect.add_argument("--output")
    inspect.set_defaults(function=command_inspect)

    revise = commands.add_parser("revise", help="Apply local edits to a copy and export both context clips.")
    revise.add_argument("source", help="Original Composition JSON.")
    revise.add_argument("edits", help="JSON array of event edits.")
    revise.add_argument("--out", required=True, type=Path, help="Directory for the revision and MIDI previews.")
    revise.add_argument("--context", type=int, default=1, help="Extra bars on each side of the selection.")
    revise.set_defaults(function=command_revise)

    audition = commands.add_parser("audition", help="Export aligned mix, focus and backing clips with event times.")
    audition.add_argument("source", help="Composition JSON.")
    audition.add_argument("--out", required=True, type=Path, help="Empty output directory.")
    audition.add_argument("--context", type=int, default=1, help="Extra bars on each side of the selection.")
    audition.add_argument("--soundfont", type=Path, help="Local SoundFont for optional VLC WAV previews.")
    audition.add_argument("--synth-gain", type=float, default=0.25, help="VLC synthesis gain for all WAVs (default 0.25).")
    audition.add_argument("--vlc", default="vlc", help="VLC command or absolute executable path.")
    audition.set_defaults(function=command_audition)

    for command in (inspect, compare, revise, audition):
        command.add_argument("--bars", metavar="FIRST:LAST", help="Inclusive bar numbers, starting at 1.")
        command.add_argument("--phrase", help="Declared phrase ID, qualified with @occurrence_id for repeats.")
        command.add_argument("--track", help="Composition track ID or zero-based MIDI track number.")
        command.add_argument("--voice", help="Composition voice ID.")
    for command in (inspect, compare):
        command.add_argument("--window-bars", type=int, help="Group the selection into listening windows.")
        command.add_argument("--function", dest="function_name", help="Composition function, e.g. foreground.")
        command.add_argument("--pitch-range", metavar="LOW:HIGH", help="Inclusive MIDI key range.")
        command.add_argument("--events", action="store_true", help="List notes, held entries and focused transitions.")
        command.add_argument("--top", action="store_true", help="Keep the highest key per attack after filtering.")
        command.add_argument("--exclude-event", action="append", default=[], metavar="PATH",
                             help="Omit a source event path shown by --events. Repeat as needed.")

    self_check = commands.add_parser("self-check", help="Run an end-to-end smoke test.")
    self_check.set_defaults(function=command_self_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.function(args))
    except KeyboardInterrupt:
        print(json.dumps({"ok": False, "interrupted": True}), file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

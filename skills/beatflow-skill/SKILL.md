---
name: beatflow-skill
description: Compose, revise, validate, compare, inspect, and export original multi-track music as Standard MIDI with BeatFlow's compact, style-neutral Python DSL. Use for turning a musical brief into a deterministic Composition, testing explicit phrase/counterpoint/theme contracts, or inspecting MIDI.
license: GPL-3.0-only
---

# BeatFlow

Use Codex for musical decisions and BeatFlow for exact timing, functional pitch
realization, validation, diagnostics, MIDI rendering, and inspection.

Run `python "<skill-root>/scripts/run.py" <command> ...`. Write scripts and
outputs in the user's workspace, never inside `<skill-root>`.

## Workflow

1. Extract duration, tempo, meter, tonal center, form, instrumentation, energy
   path, priorities, and exclusions. Make reversible assumptions when needed.
2. Read [composition-format.md](references/composition-format.md) before
   authoring. Use [diagnostics.md](references/diagnostics.md) for contracts,
   auditions, comparisons and local edits. Read
   [architecture.md](references/architecture.md) only for runtime maintenance.
3. Set the pulse. For melodies, solos or transitions, read
   [phrasing.md](references/phrasing.md). For a melody-led song, compare sung
   phrases before settling the harmony. With a given groove or progression,
   write across it. Plan what changes at each entrance and what to save.
4. Author a trusted Python file whose `build()` returns `Composition`. Prefer
   `SongBuilder` and exact `beat()` values. Keep style in the authored material.
5. Give foreground and replies distinct functions or voices. Mark the phrases
   and arrivals you want to examine. Add budgets, interactions, counterpoint,
   themes or silence only when the brief makes them testable.
6. Render the draft and inspect the report.

```text
python "<skill-root>/scripts/run.py" compose song.py --midi song.mid --composition song.composition.json --report song.report.json
```

7. Fix validation errors. With audio access, listen to a short complete
   thought in the mix before expanding it. Use [audition](references/diagnostics.md#audition)
   for the focus part and backing. Check for an existing local SoundFont
   and MIDI-capable VLC if needed. Locate the first distraction by ear.
   Use `cues.json` to find the note. Label score-only work when audio
   cannot be heard. Only claim listening after hearing the audio.
8. Keep a copy. Try one musical change at a time. Use [revise](references/diagnostics.md#local-edits)
   for local edits. Replay the same passage at a common gain through the
   next entrance. Keep the original on a tie. Record the take, bar, part
   and listening reason in the workspace. Recheck the full mix, including
   the return and ending, after arranging and after the final export.

## Constraints

- Keep timing quantized unless the user explicitly requests timing variation.
- Count the felt pulse in the chosen meter.
- Preserve essential instruments. Choose where each enters and rests.
- Treat suggested techniques as options unless required by the brief.
- Give foreground a clear rhythmic identity, internal contrast, and arrival.
- Coordinate roles without forcing identical attacks.
- Use `top_target` when a chord's top voice carries the line.
- Keep all realized onsets and durations explicit.
- Create original music. Avoid copying melodies or imitating living artists.
- Treat General MIDI as a preview.

## Commands

- `compose SCRIPT --midi MIDI [--composition JSON] [--report JSON]`
- `analyze COMPOSITION [--output REPORT]`
- `compare COMPOSITION...|MIDI... [--revision] [--output REPORT]`
- `audition COMPOSITION (--track ID | --voice ID) [--bars FIRST:LAST | --phrase ID] --out DIR [--context BARS] [--soundfont BANK.sf2] [--vlc PATH] [--synth-gain GAIN]`
- `revise COMPOSITION EDITS (--bars FIRST:LAST | --phrase ID) (--track ID | --voice ID) --out DIR [--context BARS]`
- `inspect [MIDI|COMPOSITION] [--schema] [--output REPORT]`
- `self-check`

For local `inspect` and `compare` selections see [diagnostics.md](references/diagnostics.md).

## Interruptions

Keep the source and latest accepted Composition with the edits that led
to it. Resume from that JSON. Rerunning the original script alone omits
later edits. Composition, MIDI and report writes are atomic per file.

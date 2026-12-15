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
   authoring. Read [diagnostics.md](references/diagnostics.md) only when adding
   explicit contracts, comparing candidates, or revising findings. Read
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
6. Render and inspect:

```text
python "<skill-root>/scripts/run.py" compose song.py --midi song.mid --composition song.composition.json --report song.report.json
```

7. Fix validation errors. Check the lead alone and the full arrangement across
   section changes. Preserve the original when revising. Treat timing data as
   listening cues. Describe changes by bar and voice. Distinguish listening
   from score-only evidence.
8. For a local change, inspect the part and range with `--events`. Use
   `rhythm.transitions` to locate the entrance you heard. Choose one
   change to try, write a small edit list, then `revise` the Composition in a
   fresh directory. Audition both clips through the next entrance. Keep the
   original if it serves the phrase better. See [local edits](references/diagnostics.md#local-edits).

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
- `revise COMPOSITION EDITS (--bars FIRST:LAST | --phrase ID) (--track ID | --voice ID) --out DIR [--context BARS]`
- `inspect [MIDI|COMPOSITION] [--schema] [--output REPORT]`
- `self-check`

For local `inspect` and `compare` selections see [diagnostics.md](references/diagnostics.md).

## Interruptions

The Python source is the durable checkpoint. `--composition` is written
atomically before MIDI rendering. MIDI and report writes are also atomic.
After interruption, rerun the same command for deterministic realization.

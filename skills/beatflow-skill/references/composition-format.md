# Composition format

Author a Python file with a zero-argument `build()` function returning a
`Composition`. Use `SongBuilder` unless direct model construction is clearer.

```python
from beatflow_core.composer import SongBuilder, beat, chord

def build():
    song = SongBuilder(
        "Title", intent="Brief musical intent", bpm=96,
        tonic="D", mode="minor", meter=(4, 4), ppq=960,
    )
    song.track(
        "trk_line", "Line", program=40, monophonic=True,
        low=55, center=67, high=84,
    )
    section = song.section("sec_a", "A", bars=4, energy=0.55)
    section.chord_bar(1, "Dm9")
    section.chord_bar(2, "Bbmaj7")
    section.chord_bar(3, "Gm7")
    section.chord_bar(4, "A7")
    line = section.segment(
        "seg_line", "Line", track="trk_line",
        functions=["foreground"], start=beat(0), duration=beat(16),
    )
    line.note(beat(0), beat(1), chord(3), motif="seed")
    line.note(beat(3, 2), beat(1, 2), chord(5), motif="seed")
    line.note(beat(3), beat(1), chord(1))
    line.end()
    section.end()
    song.play("occ_a", "sec_a", development="statement")
    return song.build()
```

## Exact time

`beat(numerator, denominator=1)` stores rational quarter-note beats. Every
onset and duration must resolve to an integer MIDI tick at the chosen PPQ.
Segment event onsets are relative to the segment; segment starts are relative
to the section.

Use `gesture(unit, steps)` and `segment.place(cell, onset)` to expand a rhythm
into editable events. `hit(target, units=...)` advances the cursor, `hold()`
extends a note, `same()` reattacks and `rest()` leaves space. Articulation
labels describe intent. Set audible note lengths with duration or an occurrence
gate. Gate changes round to MIDI ticks with a one-tick minimum.

Meter-aware helpers are available on `SongBuilder`: `at(bar, tactus, ...)`,
`tactus(count)`, and `bars(count)`. Prefer them when quarter-note arithmetic
would obscure compound or asymmetric meter.

## Pitch and harmony

Pitched targets include `chord(degree)`, `chord_index(index)`,
`scale(degree)`, `next_chord(degree)`, `midi(pitch)`, and
`relative(semitones)`. Relative pitch requires a prior pitched event in that
segment.

Supported chord vocabulary includes major/minor triads; dim, aug, sus2,
sus4; 6, 7, maj7, 9, 11, 13; add2/4/6/9/11/13; b/# alterations on
5/9/11/13; omit/no3/5; flats; and slash bass notation. Unsupported symbols
are validation errors.

Chord events support variable note counts, optional roots, voicing ranges,
and `top_target` when the top voice is structurally important.

A named `voice` carries a single line. To isolate a piano melody on a
shared track, give its segment a voice and keep the left-hand chords in
a separate segment without a voice. Listen for overlapping uses of the
same key when both hands play together.

## Reuse and development

Sections hold reusable source material. Timeline occurrences play sections.
Use `song.arrange()` to enable/disable a segment or apply explicit transpose,
octave, velocity, and gate treatments to an occurrence. Do not duplicate a
section merely to change orchestration.

Use functions such as `pulse`, `low`, `harmony`, `foreground`,
`counterline`, `texture`, and `support` to describe musical responsibility.
Functions inform explicit contracts; they are not genre presets.

## Optional contracts

- `phrase()`, `phrase_stage()`, and `arrival()` define audible formal jobs.
- `silence()` declares a window that selected functions must leave empty.
- `interaction()` bounds activity overlap between two functions.
- `voice()` plus `counterpoint()` opts into source-located voice-leading checks.
- `theme()` plus `theme_use()` declares literal thematic relationships.

Only declare constraints that matter to the brief. Undeclared style choices
are not diagnosed.

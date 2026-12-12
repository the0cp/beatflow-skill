# Diagnostics

Validation and diagnostics have different authority.

Validation rejects unsafe or ambiguous structure: broken references, duplicate
IDs, timeline/harmony gaps, out-of-bounds or unrepresentable timing,
unsupported chords, invalid functional degrees, monophonic overlap, and
inconsistent voice/counterpoint ownership.

## What was played

Read `diagnostics.metrics.contracts.performance` in the compose or analyze
report. Each declared phrase follows its attention, otherwise foreground when
selected or available in an unscoped phrase. Sections without phrases get a
descriptive foreground window when possible. Window boundaries are hypotheses.
Repeated contract keys use `id@occurrence_id`. Single plays keep the original ID.

Bar and tactus start at one. In 6/8 a tactus spans three eighths. A tactus
value of `3/2` means halfway from pulse one to two. Absolute quarters start at
zero. Durations, releases and gaps use exact quarter-note units.

- Read the longest internal gap and the surrounding notes. Follow last attack,
  velocity peak, last on-pulse attack, simultaneous parts, release and next
  entrance across section boundaries. A negative gap means overlap. Missing
  next attack gives a null gap. A held note can enter from the previous window.
- Possible replies show the top pitch of the first non-drum attack per part
  in the gap, up to four parts. Listen to distinguish an answer from regular
  comping. The last attack, its tactus and its offset from the window start
  can repeat intentionally. A fast run counts successive attack times spaced
  at most a third of the felt pulse apart. It says nothing about musical merit.
- Warnings check explicit duration, function overlap, silence, continuity,
  stages, arrivals, counterpoint and theme declarations. Play treatments apply.
  Stage and post-arrival attacks count distinct times. A chord contributes one
  polyphonic attack and several notes. Connections require the preceding attack
  to sound to the next. Off-pulse bridges sustain past the next pulse. Undefined
  ratios stay null. Gesture length measures contiguous sounding time.
- A closed arrival needs a sounding note. Sustains qualify. With pitched notes
  and known harmony, `supported` asks for at least one chord tone, `resolved`
  for all selected pitches to be chord tones, including extensions and slash
  bass. Use `free` for intentional outside colors. Perceived closure, tension,
  focus and intent still require listening. See `unassessed`.

## Local inspection and comparison

Append these arguments to `python "<skill-root>/scripts/run.py"` as needed.

```text
inspect song.mid
inspect song.mid --bars 9:24 --track 1 --pitch-range 72:127 --window-bars 4 --events
inspect song.mid --track 1 --top --exclude-event "tracks[1][17]" --events
inspect song.json --voice right --bars 5:8
compare a.mid b.mid c.mid --track 1 --bars 1:4 --pitch-range 72:127
compare a.json b.json --function foreground --bars 5:8 --revision
```

Selecting a track, voice, function, pitch range or top line adds `rhythm`
across the selected bars, even with smaller windows. It lists first-beat
attacks and bars entered with a note held over. It counts other tracks
joining the attacks once per bar. A bar can have both a hold and a new attack.
Adjacent complete bars match on the set of onset offsets and durations,
ignoring pitch, doubling and velocity. The longest interval between distinct
attacks shows its neighbors, one event per endpoint and distinct attack times
per other track strictly between them. A held note can span that entire
interval. Check both ends of the longest fast run in each window. Isolate the
main voice to hear past rolled chords or graces.
These observations never set targets, affect scores or trigger warnings.

Ranges include both endpoints. MIDI tracks are zero-based, including any
conductor. JSON uses track and voice IDs or `--function`. Use `--events` to
check extraction. After pitch filtering, `--top` keeps one highest note per
attack. Repeat `--exclude-event` with actual paths to omit misleading attacks
before taking the top. A JSON path excludes the whole authored event on every
play. Comparison options apply to every candidate. Restrict exclusions to paths
that correspond across inputs. Physical MIDI note-offs exclude pedal tails.
Overlapping same-key attacks pair in order. Local MIDI analysis requires one
metrical timeline and constant meter. Unfiltered inspection still gives totals.

The six Composition fingerprint dimensions cover the full authored plan.
`phrasing` measures declared windows and grouping. `--revision` compares
resolved, introduced and persistent warnings across two JSON files. The
separate `performance` section compares selected notes by onset, duration,
pitch, velocity, track and voice or MIDI channel. A moved note appears once
removed and once added. Counts include notes held into the range. Each side
shows up to 16 changes. Use smaller windows of bars or `--events` for detail.
Unfiltered JSON differences include all parts, with foreground as the default
listening focus when present. Tempo, program and controller changes are outside
the note comparison. Similarity is descriptive. No candidate gets a taste score.

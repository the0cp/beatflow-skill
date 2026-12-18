# Diagnostics

Validation and diagnostics have different authority.

Validation rejects unsafe or ambiguous structure: broken references, duplicate
IDs, timeline/harmony gaps, out-of-bounds or unrepresentable timing,
unsupported chords, invalid functional degrees, monophonic overlap, and
inconsistent voice/counterpoint ownership.

The `midi_key_overlap` warning flags a second attack while the same MIDI
key is held on the same channel (numbered from zero). Check `held` and
`attack` and listen to both parts together. A note-off may cut a new
attack short. The warning leaves the score unchanged.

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
inspect song.json --voice right --phrase reply@return --events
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

With a focused selection and `--events`, read `rhythm.transitions` beside
`events`. Match each arrival by `offset_q`. Times are in quarter notes.

- `spacing_q` runs from the preceding attack to this one. `gap_q` runs
  from the latest key release so far. Zero means touching, negative means
  overlap. A held entry can supply a release without an in-range attack.
- `semitones` and `velocity_delta` compare two single attacks. Chords
  leave both blank and drums omit pitch motion. `--top` changes the line.
- `in_gap` lists other tracks starting notes from release up to the
  arrival, `together` those starting exactly at it. Held backing notes
  and other voices on the selected tracks are outside both lists.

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

## Audition

```text
audition song.json --track piano --bars 5:8 --out listen-1
audition song.json --voice right --phrase reply@return --out listen-2 --soundfont bank.sf2
```

Use a fresh folder per take. The whole piece is the default range.
`mix.mid`, `focus.mid` and `backing.mid` share a clock and include one bar
of context on each side where available. `--context 0` removes that margin.
The focus follows the selected track or voice through the context too.
Other voices on the same track stay in the backing. A voice alone can
leave a silent backing. The cuts reattack held entries and trim releases.

For WAV copies, supply a local SoundFont and a VLC build with FluidSynth
MIDI support. Pass `--vlc` with the absolute executable path if needed.
The renderer allows three seconds for decay. All three previews use
`--synth-gain 0.25` by default. If a sample reaches full scale, retry
with lower gain in a new folder. Use the same bank and gain on both sides
of a comparison. Shared controllers, effects and sample tails can sound
different in isolation. You can also play the MIDI with your own instruments.
`cues.json` is written last, after all requested outputs succeed.

Listen to the mix first. Mark a moment in clip seconds. Look it up in
`cues.json` under `performance.events`. `clip_s` and `clip_end_s` bracket
the key in the excerpt. `song_s` locates the original attack. These
times follow the MIDI tempo and exclude any audio latency. Match the
`offset_q` to `rhythm.transitions`. Inspect the adjacent bar if the
problem is in the lead-in or the following reply. Only the selected
range is listed for editing.

## Local edits

Use a Composition JSON checkpoint. `--bars` selects inclusive played bars.
`--phrase` selects the exact declared time span. For a repeat, use
`phrase_id@occurrence_id`. Choose `--track`, `--voice` or both to limit the
part. The phrase supplies time, even when other parts share its functions.

```text
inspect song.json --track sax --bars 18:21 --events
revise song.json edits.json --track sax --bars 18:21 --out take-1
compare song.json take-1/revised.json --revision --track sax --bars 18:21
```

Each edit uses the original `segment` and zero-based `event` from inspection.
Add `occurrence` if more than one play matches. A chord is one event. Only
use events with `contained: true`. Read `offset_q` from the selected start.
A negative offset is a pickup already sounding when the window opens.

```json
[
  {"segment": "line_sax", "event": 33, "onset": 1},
  {"segment": "line_sax", "event": 34, "onset": "7/4", "duration": "3/4"}
]
```

- `onset` is relative to the selection. Use integer or fraction strings in
  quarter notes. `duration` and `pitch` set written values before play
  treatments. A pitch number replaces a pitched target with an absolute
  MIDI key, or changes a drum key. Set `accent` (0–1) for pitched events
  and chords, `velocity` (1–127) for drums. Pair a written `articulation`
  label such as `tenuto` with an explicit `duration` to set the release.
- Updates keep unspecified fields. `"op": "insert"` copies the original event
  as a template at a required new onset. `"op": "remove"` deletes the event.
  Keep at least one event per segment. Reread the new JSON before a further
  revision because event indices and variant IDs can change.
- A changed note must fit inside the segment and the performed selection.
  BeatFlow checks all protected notes after realization, including held
  entries, notes crossing the exit, other voices and repeats. A relative
  pitch or voicing can change another note. Inspect the reported boundary
  and anchor dependent pitches in the source if that happens.

`revision.json` records the edits, protected count and local differences.
`revised.json` and `revised.mid` contain the full piece. `before.clip.mid`
and `after.clip.mid` include the band and one extra bar on either side
where available. Set `--context 0` for the selection alone. Listening copies
reattack notes held at the clip start and truncate notes at the clip end.
BeatFlow rejects new overlapping MIDI keys and checks expression and
modulation during protected notes on `sustained` tracks. For timbre and
decay, listen to the full renders. Effects and sample tails can cross a cut.

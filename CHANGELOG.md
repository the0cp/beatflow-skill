# Changelog

## Unreleased

- `audition` exports synchronized MIDI for the mix, an isolated part and
  the remaining parts. A cue sheet links playback times to editable notes.
  With a local SoundFont and VLC, it also renders WAV previews at a
  shared gain and flags full-scale samples. No new Python dependencies
  are required.
- `compose` and `analyze` now report overlapping attacks on a shared
  MIDI key and identify both events, including hands on the same track.
- The writing workflow now checks a short draft by ear before expansion,
  compares revisions in context and revisits the final export. A
  [keyboard example](evaluation/audition.md) reproduces a listening pass.
- `revise` applies an edit list to a copy of a Composition. It checks the
  performed notes outside the requested part and time range and exports
  before and after MIDI excerpts with context.
- `inspect`, `compare` and `revise` accept a declared phrase ID, optionally
  qualified by its playback occurrence. Event listings include original
  indices, offsets from the selection and boundary information.
- The [sax timing study](evaluation/returns.md#sax-timing-study) isolates
  attack placement in a four-bar return. The earlier listening set now
  uses the same revision engine and retains its original MIDI files.
- Focused `inspect --events` and `compare --events` reports show attack
  spacing, key releases, pitch and velocity changes, and which other tracks
  enter during a gap or alongside the next attack.
- The [local edit study](evaluation/decisions.md) adds isolated timing and
  touch comparisons, identical pairs, separate difference judgments and
  measurements of note extensions on two sound banks.

## 3.1.0 — 2026-12-12

### Added

- `inspect` and `compare` can select bars, tracks and pitch ranges in MIDI
  or Composition files. Split passages into windows, show individual notes,
  isolate the highest note at each onset or exclude specific events.
  Composition files also support selection by voice and musical function.
- `compare` shows note changes between MIDI takes or between Composition
  revisions by onset, duration, pitch, velocity and part. It reports the
  six dimensions of the composition plan separately.
- `analyze` follows a phrase through its last attack, release and next
  entrance. Reports distinguish sustained notes from silence, locate the
  longest gap and the longest fast run, and show where another part may
  answer. These observations guide listening and carry no quality score.
- The [phrasing guide](skills/beatflow-skill/references/phrasing.md) covers
  testing a melody over a pulse, shaping solos, varying piano touch and
  building contrast when a section returns.
- The [144 BPM Trap example](README.md#examples) includes editable MIDI
  and a separately rendered 320 kbps MP3. A [walkthrough](README.md#listen-across-a-phrase-boundary)
  shows how to inspect the bell melody across two phrases.

### Changed

- Diagnostics follow each play of a section, including mutes, transposition,
  note lengths and notes held over from the previous section. Repeated
  contracts use `intent_id@occurrence_id` in reports.
- Phrase stages and post-arrival limits count simultaneous notes as one
  attack. A sustained note can satisfy an arrival without a fresh attack.

### Fixed

- Segment starts now affect note placement and chord lookup consistently.
  When upgrading from 3.0, remove any manual segment offset added to event
  times. Keep event onsets relative to their segment.
- Diagnostics and MIDI export now use the same track-adjusted velocities
  and note durations rounded to MIDI ticks.

Composition stays at schema version 1.2. Runtime dependencies remain
Pydantic and Mido.

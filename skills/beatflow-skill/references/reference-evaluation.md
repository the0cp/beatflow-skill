# Reference-relative evaluation

Use reference MIDI to describe musical behavior, not to copy notes or define a
universal quality score. Keep reference files outside the skill and repository.

## Prepare references

1. Record the source URL, work, sequencer or arranger, checksum, and known
   license status.
2. Do not redistribute a file merely because it was downloadable at no cost.
3. Prefer Type 1 MIDI with readable meter, tempo, and separated musical tracks.
4. Profile every file before using it. Separate arrangement evidence from
   foreground evidence; a combined piano or backing track may be useful for
   density analysis without providing an isolated melody.
5. Render references and candidates through the same SoundFont, destination
   instruments, and loudness path before listening.

Profile one file or a directory:

```text
python "<skill-root>/scripts/run.py" profile reference.mid --output reference.profile.json
python "<skill-root>/scripts/run.py" profile references --output corpus.profile.json
```

Confirm `suggested_tracks` by reading the track names, programs, ranges, note
counts, and polyphony. Override automatic choices in the audition command when
the inference is wrong.

## Interpret profiles

Profiles report descriptive evidence at three levels:

- **file and timeline**: duration, meter, tempo, track separation, and metadata;
- **track behavior**: attack density, density variation, duration distribution,
  metrical placement, bar-pattern recurrence, breathing gaps, contour, and
  transposition-invariant motif recurrence;
- **interaction**: foreground attacks shared with inferred bass and drums.

`arrangement_reference_usable` means that track-level arrangement comparison
is practical. `foreground_reference_usable` additionally requires a sustained,
reasonably isolated foreground candidate. Neither flag certifies artistic
quality or source authority.

Compare a generated target with a local reference set:

```text
python "<skill-root>/scripts/run.py" benchmark song.mid references --output benchmark.json
```

For a target whose named lead was not inferred correctly, add
`--foreground-track INDEX`; use `--bass-track` and `--drums-track` when the
interaction comparison also needs correction.

Treat an out-of-range metric as a listening prompt. Do not push every value
into the reference range, average incompatible pieces, or turn a descriptive
range into a genre template.

## Isolate causal layers

Create an audition pack:

```text
python "<skill-root>/scripts/run.py" audition song.mid audition
```

If role inference is wrong, pass explicit zero-based track indexes:

```text
python "<skill-root>/scripts/run.py" audition song.mid audition \
  --foreground-track 4 --bass-track 1 --drums-track 2
```

The pack contains the full MIDI, foreground solo, one-pitch foreground rhythm,
accompaniment without foreground, rhythm section, a profile, and a listening
sheet. Use the one-pitch reduction to test shared clock and phrase rhythm; use
the solo/full comparison to distinguish melodic writing from coordination,
register, masking, and timbre problems.

## Select before expanding

For quality-sensitive work, create several short candidates under the same
brief and playback path. Reject structural failures, compare candidate
fingerprints, create audition packs, and select by blind pairwise listening.
Expand only the selected core into a complete form. Add a new engine rule only
when the same causal failure recurs across multiple works and the repair wins a
controlled comparison without harming unrelated styles.

# Which part of a phrase should change?

When a line seems to stop and start, find the first entrance that feels
wrong. Try tapping the attacks. Then listen for the preceding note dying
away and for the band taking over. Each observation suggests a different
edit. This experiment separates those choices on two BeatFlow excerpts.

**Status.** The MIDI and audio checks below are complete. No listener
responses have been collected. We selected the excerpts after seeing the
[earlier gate results](returns.md#controlled-edits). This is an exploratory
follow-up on the same material.

## One entrance in context

In the 116 BPM sax return, listen about 5.69 seconds into the original
excerpt. The entrance comes at `offset_q` 7, the fourth beat of bar 19.
The previous attack was **three beats** earlier. The sax holds for 2¾
beats, leaving only **¼ beat** between keys. No other track starts in
that gap. The drums join the new note, which is 14 velocity units softer.

The first entrance in bar 18 may call for a different decision.
At offset 1½, the pickup from bar 17 has released half a beat
earlier and both bass and drums enter in that space. A listener might
want to keep that answer. A total for the whole phrase hides the distinction.

After [preparing the MIDI](#listen-and-reproduce), inspect these moments on the editable score.

```bash
python skills/beatflow-skill/scripts/run.py inspect outputs/decisions/originals/fusion_116_sax_piano.json --track sax --bars 18:21 --events
```

Read `rhythm.transitions` alongside `events` by offset. The
[inspection guide](../skills/beatflow-skill/references/diagnostics.md)
explains held entries and overlaps. A gap between keys may still contain
sound from the instrument or another part.

## Six edits to the same source

Each row below describes a separate comparison with the unchanged return.
No edits accumulate. The two lines are sax in bars 18–21 at 116 BPM and
muted electric guitar in bars 13–16 at 150 BPM. Numbers count changed
notes in the exported MIDI.

| Edit | What to listen for | Sax piece | Guitar piece |
| --- | --- | ---: | ---: |
| Lead timing | Does the same line group differently if the breath moves? | 10 | 9 |
| Longer lead notes | Can the preceding sound carry to the next attack? | 2 | 11 |
| Lead velocity swaps | Does a different note draw attention? | 8 | 8 |
| Lead pitch | Does a new path give the return a clearer destination? | 10 | 7 |
| Bass timing | Can the bass carry the pulse while the lead rests? | 12 | 9 |
| Bass pitch | Does a different bass note change the arrival above it? | 17 | 8 |

The [edit plan](returns.json) uses sixteenth-note offsets from the start
of the return. `accent` pairs exchange touches, `reply` moves bass attacks
and `onset` moves guitar attacks. The [sax timing list](sax_onsets.json)
uses Composition event indices and quarter-note offsets. We checked the
other tracks, unaffected fields, note order for timing edits, velocity
distribution for swaps, held boundaries, key overlaps and all ten brief
checks per take. Moving an attack also changes its release time and its
relationship to the rest of the band.

- **Timing.** The sax goes from three internal gaps to two with 1¼ beats
  of total gap time in both takes. The guitar goes from eleven to six
  with 5¾ beats in both. Its longest break grows from ¾ to 2½ beats.
  Fewer breaks can still mean a much longer pause before the reply.
- **Accompaniment.** The bass timing edit puts a backing attack in the
  sax gap at offset 7. All three sax gaps now have backing attacks, up
  from two. Every lead note is identical to the original.
- **Duration.** Extending the guitar notes removes 3¾ beats of written
  space. The next check asks what actually changed in the audio.

## Does the patch sustain?

We rendered the same MIDI twice with the same VLC FluidSynth and FFmpeg
pipeline, changing only the SoundFont. For each extended note we measured
the isolated lead stem from the old key release to the new one. These
windows last 129–259 ms for sax and 100–200 ms for guitar.

| Bank | Lead | Notes | Tail relative to attack, dB | Difference relative to attack, dB | Full mix residual, dB |
| --- | --- | ---: | ---: | ---: | ---: |
| MuseScore General v0.1.3 | Sax | 2 | +0.4 | −1.1 | −12.4 |
| Timbres of Heaven XGM 4.00(G) | Sax | 2 | −4.6 | −5.4 | −15.7 |
| MuseScore General v0.1.3 | Muted guitar | 11 | −31.2 | −39.9 | −50.7 |
| Timbres of Heaven XGM 4.00(G) | Muted guitar | 11 | −4.6 | −7.4 | −16.2 |

On MuseScore General the extended guitar notes have little energy left
in the added time. On the second bank the same guitar edits change the
signal substantially. A patch name alone cannot tell an agent whether
holding longer will work. Check a single release on the intended sound
before rewriting a whole line.

**How to read the levels.** Tail is the edited signal in the added time.
Difference is the edited waveform minus the original over that same
interval. Each uses `10 log10(mean square / original attack mean square)`
over both channels at 32 kHz. The reference is the first 50 ms of that
note. Columns report the median of note-level dB values. The two lines
are monophonic. The stem can still contain earlier decays, effects and
synth timing offsets. The final column uses the [four-bar mix residual](returns.md#controlled-edits).
Phase affects both difference measures. None of these measurements
establishes audibility, musical continuity or preference.

## Listen and reproduce

Use a checkout with the development dependencies. Only the audio steps
need a local SoundFont, VLC with MIDI support and FFmpeg.

```bash
python evaluation/returns.py decisions
python evaluation/render_returns.py /path/to/bank.sf2 --vlc /path/to/vlc --out outputs/decisions
python evaluation/returns.py pack --out outputs/decisions
```

Open `outputs/decisions/index.html` offline. One pass takes about seven
minutes. The two pieces alternate, and both the order of edits and the
original side are randomized. The 14 pairs include one identical pair per
piece using the same encoded clip on both sides. The page embeds all audio.
Keep a steady listening level. Export before closing or revealing the key.

The packer applies the original return's gain to **every clip of that
piece**, including the short theme. For the two renders all returns
measured between −23.2 and −22.9 LUFS, with true peaks at or below
−5.4 dBTP. The untouched bar before each edit was identical through
20 ms before the return in the decoded clips. The decoder checks the
study ID so answers from different renderings stay separate.

To inspect the measurements directly, open `review.html`. For the second
bank, repeat all three commands with `--out outputs/decisions_alt` in
each and substitute the second bank path. The [earlier setup](returns.md#reproduce)
identifies the primary bank and tools. The second bank's SHA-256 was
`be5c79b9dacd823abdf87b0333cce94e6e01876cac5663c8e0d029eac74cee65`.
Neither SoundFont is distributed here.

With a real export, run the following command.

```bash
python evaluation/listening.py outputs/decisions/study.json listener.json
```

`preferences.json` keeps identical pairs separate. Inspect `difference`
per piece first, including uncertainty and skips. Compare all preferences
with `preference_if_heard`, which only includes self-reported differences.
The control pairs provide context for “yes” responses. Two controls are
too few to grade an individual listener. Preference, continuity and
development stay separate. Repeated exposure to the same original and
unequal edit sizes limit comparisons across conditions.

## Research behind the questions

[Friberg and colleagues](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.01024/full)
studied perceived accents using several cues including melodic contour and
timing. Here a velocity swap changes just one possible cue.
[Chavez and Toro](https://link.springer.com/article/10.3758/s13414-026-03316-6)
found that contour effects on tapping depended on meter in their task.
Our two 4/4 excerpts ask about listening and preference, so their findings
supply no preferred note length here. A [jazz trio study](https://pubmed.ncbi.nlm.nih.gov/29238387/)
examined synchronization within the ensemble. Our bass timing changes
move written attacks by subdivisions, a different scale from small
performance offsets.

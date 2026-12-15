# How a theme returns

**Question.** When a theme comes back over the same pulse, do listeners
prefer the original, a new melodic path, longer notes or a different bass
line? Can the version that sounds most connected lose the preference vote?

This is an exploratory, within-BeatFlow study using the [12 pilot scores](pilot_scores.py).
It includes descriptive analysis and a playable, label-hidden listening task.
**No listener responses have been collected.** All findings below come from
the scores and rendered signals. The selection and edits were made after
reviewing the pilot.

## Why separate these measurements?

- Repetition can make a passage easier to process while reducing perceived
  complexity. Different repetition patterns produced different responses in
  [Popescu and Holman, 2026](https://doi.org/10.1177/10298649261419790).
  We keep the unchanged return as a valid choice on every trial.
- [Frankland and Cohen, 2004](https://esf.ccarh.org/254-old/254_LiteraturePack1/MelFeatures3_lParsing%28Frankland%29.pdf)
  tested pauses and distances between attacks as distinct grouping cues.
  Our duration edits keep note starts fixed. A MIDI key release remains
  only a proxy for what reaches the ear.
- [Milne, 2026](https://doi.org/10.5334/tismir.392) treats pitch and timing
  as separate dimensions of musical similarity. Here we use exact note
  comparisons and shared onset positions. These simple comparisons cannot
  establish that two themes sound alike.
- A [2026 review of evaluation questions by Silveira and colleagues](https://arxiv.org/abs/2611.21809)
  describes distinct dimensions used in music generation research. We ask
  about preference, continuity and development independently. These three
  questions have not been validated as a psychometric scale.

## What changed in the original pieces?

Each row in [the plan](returns.json) names two non-overlapping four-bar
windows. We compared the focus track and all remaining tracks separately.
Exact repetition requires the same multiset of relative onset, pitch, gate
and velocity, preserving track identity in the backing. Only attacks inside
each window enter this comparison. The gap analysis also includes keys held
in from the previous bar. All notes on a polyphonic track are retained.

| Same focus notes | Same remaining parts | Pieces | Example |
| --- | --- | ---: | --- |
| Yes | Yes | 5 | Three Trap and two jazz fusion excerpts |
| Yes | No | 1 | House 126, bars 5–8 and 17–20. Three drum hits disappear while piano and bass stay fixed. |
| No | Yes | 1 | Lo-fi 84, bars 1–4 and 5–8. The guitar replaces three attacks with two at the end. |
| No | No | 5 | Includes Lo-fi 72, where the focus passes from vibraphone to a piano part with chords. |

The first group was deliberately selected from the five exact returns in
the pilot. The other seven windows were chosen to examine particular
arrangement changes. These counts are conditional on the passages we picked.
The original studies share musical code within genres, so these examples
do not establish a general tendency of any agent or model.

## Controlled edits

In each of the five exact returns, three written changes cover the first
four bars of the repeated passage. Every trial pairs one change with the
original. A pitch edit keeps the opening and reshapes the subsequent line.
A gate edit extends selected note endings without moving the attacks.
A bass edit changes only pitches in the bass line. An edit can change
the relationship between melody and harmony even when just one part moves.

The exported MIDI comparison rejects changes to note count, onset,
velocity, unselected fields, other parts and events starting outside the
target window. Each of the 15 edits passed the original brief checks and
introduced no new overlaps on a held key. The source of each choice is in
[returns.json](returns.json). Offsets and gate values are in sixteenth notes
from the return start. Pitches are MIDI note numbers.

| Focus and tempo | Bars | Original internal gaps | With other attacks | Total gap in quarter notes, original → extended | Extended keys | Relative residual, dB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Guitar · 108 | 9–12 | 2 | 1 | 0.50 → 0 | 4 | −11.3 |
| Sax · 116 | 18–21 | 3 | 2 | 1.25 → 0.50 | 2 | −12.4 |
| Bell · 140 | 9–12 | 8 | 7 | 4.25 → 1 | 8 | −18.3 |
| Muted guitar · 150 | 13–16 | 11 | 10 | 5.75 → 2 | 11 | −50.7 |
| Flute · 132 | 17–20 | 3 | 2 | 1 → 0 | 3 | −13.1 |

**Two useful distinctions emerged.** Of 27 internal gaps in the original
focus parts, 22 contained at least one attack from another track, including
drums. This count excludes notes already sounding in the backing. Hearing
the pulse continue and hearing the melody continue are separate questions.

The muted guitar had the largest decrease in total written gap time and
the smallest waveform change in this set of gate edits. With this patch,
changing the MIDI duration alone can leave the rendered sound very similar.
Whether a listener hears or likes that difference is open.

Relative residual is `10 log10(sum((edit − original)²) / sum(original²))`
on the four-bar stereo mixes at 32 kHz, before fades and level matching.
Phase and instrument response affect this measure. It is a rendering
diagnostic, with no preference threshold. It cannot rank different edits by
perceptual distance. The gate edits are uneven in size and the study does
not manipulate onset rhythm, syncopation, tempo, style or generation model.

## Listening protocol

1. Open the generated `index.html` directly. Audio is embedded. Keep the same
   playback level. The listening form randomizes the position of the original
   and the trial sequence, with one trial per piece in each of three blocks.
2. Hear the statement and both returns. Each return includes one bar of
   lead-in and the following bar, or one second of decay at the end of the
   150 BPM example. One pass through all excerpts is about seven minutes.
   A and B share the same context. The short statement serves as a reference.
3. Choose which version you would keep listening to, which sounds more
   connected and which preserves the theme while adding something new.
   Ties, uncertainty and skipped questions remain separate. A trial can be
   skipped. A timestamped note is optional. The form records completed plays.
4. Export one JSON per session before closing. Revealing results ends the
   ballot. The separate review link opens the labeled view directly. The
   location of the original is hidden in the listening UI only. The exported
   file and page source contain the assignment.
5. Summarize with `listening.py`. Different study IDs and repeated session IDs
   are rejected. Reloading creates a new session. Keep one session per
   listener for analysis and retain the raw exports for the trial order.

Read results per piece first. A preference for the original is meaningful.
For each edit, the summary distinguishes how often decisive choices about
continuity or development agreed with preference. It reports undecided and
skipped items separately from decisive agreement. The pooled counts contain
repeated observations on the same people and pieces. They are descriptive.
Familiarity with the original may grow as trials proceed.

## Reproduce

From a checkout with the development dependencies installed, the first
command rebuilds the 12 original scores and 20 controlled MIDI files.
The MIDI analysis needs no sound bank or model API.

```bash
python evaluation/returns.py prepare
python evaluation/render_returns.py /path/to/bank.sf2 --vlc /path/to/vlc
python evaluation/returns.py pack
python evaluation/listening.py outputs/returns/study.json listener-1.json listener-2.json
```

The last command requires real exported forms. It writes `preferences.json`
next to `study.json`. All three preparation commands accept the same
`--out` directory. Use a new directory for a different rendering.

This run used BeatFlow 3.1.0, Python 3.12, VLC 3.0.24 with FluidSynth,
MuseScore General v0.1.3 and FFmpeg 2023-10-04. The local SoundFont is
excluded from the project. Its SHA-256 is
`8520f85bd115d51be327736584fd2b0ccced1ec786636fc2139efea2d714a5b4`.

The renderer writes separate focus, bass and remaining stems with a
three-second allowance for decay. Each edit reuses both untouched stems.
A fixed three-input mix is used throughout. The packer verifies matching PCM
during the lead-in up to 20 ms before the return and a nonzero waveform
difference during the edit. Short fades at the excerpt boundaries prevent
clicks. We remeasured all 25 level-matched FLAC clips at −23.0 LUFS. The
loudest true peak was −5.2 dBTP. Both the study and each listening clip
have content hashes. A fresh rendering may differ with the synth or bank.

The next decision depends on the listening data. For example, if the
unchanged melody wins with a new bass part, try keeping the hook intact and
varying the accompaniment on a fresh piece. When longer gates have little
effect on the render, check the instrument and the attack pattern before
making further duration edits. Keep these options available to the composer.

## Sax timing study

**Question.** When the sax comes back, does moving the breath later make
the phrase flow better? This follow-up uses the same 116 BPM head and a
separate study ID. There is one pair. No listener preferences are reported.

The [edit list](sax_onsets.json) moves ten attacks in bars 18–21. The
opening pickup continues from bar 17. The sax enters the next two bars on
held notes and leaves a full beat for the rhythm section before the last
response. The note into bar 22 stays in place. We compared the exported
MIDI with the original and verified the pitch order, individual durations,
velocities and other tracks. Both takes pass all ten brief checks.

| Sax in bars 18–21 | Attacks | Bars entered on a held note | Internal gaps | Total gap (quarters) | Longest gap (quarters) |
| --- | ---: | --- | ---: | ---: | ---: |
| Original | 13 | 18, 21 | 3 | 5/4 | 1/2 |
| Timing edit | 13 | 18, 19, 20, 21 | 2 | 5/4 | 1 |

The pause moves even though total silence stays fixed. Moving attacks
also changes which chords, drum hits and bass notes coincide with them.
Either version may feel more connected. One pair cannot establish a
general rule for syncopation or phrasing.

```bash
python evaluation/returns.py onset
python skills/beatflow-skill/scripts/run.py revise outputs/onset/source.json evaluation/sax_onsets.json --track sax --bars 18:21 --out outputs/onset/edit
python evaluation/render_returns.py /path/to/bank.sf2 --vlc /path/to/vlc --out outputs/onset
python evaluation/returns.py pack --out outputs/onset
```

The first two commands require only the project dependencies. The second
exports the full revised score and two MIDI previews. Its `revised.mid`
reproduces `fusion_116_sax_piano_onset.mid` from the first command. The
last two commands render the full performances, reuse the original backing
and cut the listening excerpts. Open `outputs/onset/index.html` offline.
Hear bars 2–5 as the reference, then bars 17–22 twice in randomized order.
The selected passage starts 2.07 seconds into each clip. All three clips
measured −23.0 LUFS with the bank above. Export before closing. To decode
a real response, run `python evaluation/listening.py outputs/onset/study.json listener.json`.
The A/B key is specific to the session. The standalone review page shows
the labeled takes without assigning them to a past session.

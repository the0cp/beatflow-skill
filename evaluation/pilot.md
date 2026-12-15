# BeatFlow 3.1.0 evaluation pilot

**Can a BeatFlow score deliver the requested arrangement, and where should a
listener check how it sounds?**

The author wrote [12 briefs](prompts.json) before composing, then authored
one short study for each with the BeatFlow 3.1.0 checkout at `6947dbb`.
The author could see the checks and used shared accompaniment code within
genres. These 12–24 bar studies cover about 7 minutes 27 seconds of score
time. They provide an engineering smoke test with correlated samples. They
cannot estimate performance on unseen prompts or establish listener preference.

## Outcomes

| Study group | Takes | Export on first logged attempt | Matched checks on final MIDI |
| --- | ---: | ---: | ---: |
| House | 3 | 3 | 28 / 28 |
| Trap | 3 | 2 | 28 / 28 |
| Jazz fusion | 3 | 3 | 29 / 29 |
| Lo-fi | 3 | 3 | 28 / 28 |
| Total | 12 | 11 | 113 / 113 |

Of 113 checks, 39 cover tempo, meter, bar length and track count, 40 cover GM
parts and 34 cover specified entries, rests, activity and kick placement. These
checks can all match while the music still feels stiff. The counts include
correlated constraints and say nothing about how many people enjoyed a piece.

The 140 BPM Trap study took three attempts. Mixed float and rational timing
first produced a schema error. Exact arithmetic then exposed a final hi-hat
gate beyond the section end. Shortening the drum gate fixed this export.
There were 14 logged attempts across all tasks. The final source reproduced
all 12 MIDI files byte for byte.

## Playback and listening leads

All new studies used the same local MuseScore General v0.1.3 bank via VLC's
FluidSynth decoder, stereo 44.1 kHz, MP3 at 192 kb/s. The first bounces cut
off audible tails. A temporary playback copy extended the timeline by three
seconds, leaving all scored notes and the evaluated MIDI unchanged.

Final integrated loudness ranged from −31.7 to −20.8 LUFS. The highest true
peak was −4.7 dBTP. All detected intervals below −55 dB for at least one
second occurred at the end. A separate measurement of the listening copies
gave −23.0 LUFS for each. The same bank still produces very different levels
across arrangements.

| Study | Evidence and open listening question |
| --- | --- |
| Jazz fusion, 108 BPM | Guitar rests during the bass answer in bars 7–8. From 0:13.33, bars 9–13 repeat bars 1–5 across all three parts, including velocities. Does the return sound like a new response? |
| Jazz fusion, 116 BPM | Piano MIDI pitch 62 overlaps itself at 0:24.05 and 0:31.42. The piano track carries both hands. Check whether the releases interrupt the solo. |
| Trap, 140 BPM | The drum dropout at bar 8 precedes a six-bar exact return at 0:13.71. Does the drop make the repeated bell figure more memorable? |
| Lo-fi, 84 BPM | The electric piano and drums leave for bars 15–16. Listen from 0:38 through the exposed guitar ending and its decay. |

No external listening forms have been collected. These are questions for
review. The dashboard keeps this evidence separate from subjective ratings.

## Published snapshots

A separate retrospective audit of the four [published demos](examples.json)
matched 50 declared checks. They have custom production and were selected
before evaluation. They are excluded from the table above.

## Reproduction

The [guide](README.md) explains the files and commands. The pilot outputs
are local artifacts. A fresh checkout can audit the four releases immediately
and reuse the 12 briefs with newly authored takes.

Brief manifest SHA-256
`d3c04f57540de1803a2d3296afacf78ae00c4bf50bea1b6f1388ac55e7bc7fd7`

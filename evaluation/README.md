# BeatFlow evaluation

Use this directory from a development checkout with the project's Python
dependencies installed. The installed skill never imports it. No model API,
additional Python library, server or network connection is needed.
Keep all listening and review pages in English, including prompts, controls,
accessibility labels and export messages.

## Listening during composition

Try the [four-bar keyboard example](audition.md) to compare a passage
with the same melody and lighter chords. The notes also cover four short
arrangements, including changes discarded after listening.

## Theme returns and preference

To investigate a specific phrasing problem, start with the
[local edit study](decisions.md). Run `python evaluation/returns.py decisions`
to reproduce two original phrases and six edits per phrase. The guide covers
the offline listening form, identical pairs and the two-bank rendering check.

For one short listening task, try the [sax timing study](returns.md#sax-timing-study).
Run `python evaluation/returns.py onset` to prepare the 116 BPM pair and
the original Composition checkpoint under `outputs/onset`. Keep it separate
from the earlier 15 comparisons.

The [return study](returns.md) revisits the 12 original scores and measures
changes in the focus track and backing separately. It also includes 15
paired listening trials across five pieces, with matched audio levels and
randomized positions. To reproduce the MIDI analysis from a fresh checkout,
run the following from the repository root.

```bash
python evaluation/returns.py prepare
```

See `outputs/returns/analysis.json` for the results. The study guide covers
rendering the audio, building the offline page and aggregating exported forms.

## Run

From the repository root, run one of the following commands.

```bash
# Four published examples. Works with the data in a fresh checkout.
python evaluation/run.py

# New takes and published examples, kept in separate groups.
python evaluation/run.py evaluation/prompts.json evaluation/examples.json --match

# Only the MIDI evidence for a new set of takes.
python evaluation/run.py evaluation/prompts.json --skip-audio --out outputs/midi-audit
```

Open `outputs/evaluation/index.html` in a browser. Keep the report relative
to its media. `results.json` includes individual observations, suite totals
and SHA-256 hashes for the brief set and input files. Use a different
`--out` directory to keep a previous run.

Audio analysis uses FFmpeg on PATH with ebur128 true-peak support,
silencedetect and aspectralstats. Missing audio, skipped measurements and an
unavailable FFmpeg are explicit states. A missing or invalid MIDI, a mismatch,
or a decoding error returns a nonzero exit status. Requesting `--match`
also requires a listening copy for each case.

## Collect one BeatFlow take per brief

[The brief set](prompts.json) contains three tasks each for House, Trap,
jazz fusion and lo-fi. Decide on the briefs before composing. Keep their IDs,
wording and expected checks fixed throughout a run. The pilot used open
checks, with the author able to see both the brief and the targets.

1. Write the original BeatFlow source in `outputs/takes/<id>.py`. Use the
   exact part names and zero-based General MIDI programs in `parts`.
   The value `"drums"` selects MIDI channel 10.
2. Run the existing `compose` command. Keep every attempt. Before retrying,
   preserve the failed report as `<id>.attempt1.json`, then
   `<id>.attempt2.json` and so on. Leave the final report at `<id>.report.json`.
   Attempt counts describe saved reports only. Keep failed cases on the list.
3. Render `<id>.mp3` next to the MIDI using a consistent bank, mix and tail
   policy. Preserve the original render for audio measurements. Generated
   takes and listener files stay under ignored `outputs/`.
4. Run the second command above. Keep the [published examples](examples.json)
   separate because they are selected works with individual production passes.

Example export after writing the score

```bash
python skills/beatflow-skill/scripts/run.py compose outputs/takes/house_124_organ_break.py \
  --midi outputs/takes/house_124_organ_break.mid \
  --composition outputs/takes/house_124_organ_break.composition.json \
  --report outputs/takes/house_124_organ_break.report.json
```

## Read the evidence

A suite contains a name, a kind (`briefs` or `snapshot`), a media folder
relative to its JSON file and cases with unique filename stems. Consult the
two manifests for complete examples.

| Evidence | Interpretation |
| --- | --- |
| Metadata | Constant quarter-note BPM to two decimal places, fixed meter, exact total bars including conductor padding, optional count of tracks with attacks. MIDI defaults are 120 BPM and 4/4. |
| Instruments | Exact unique track names and the programs in effect at note-on. This checks MIDI routing only. |
| Bar windows | One-based, inclusive. `present` requires any sounding key, including a note held in. `silent` requires none on an otherwise active track. `enters` checks the first attack's bar. `kick4` checks for kick 35 or 36 on each quarter in 4/4 and permits extra hits. An omitted expectation creates a listening cue. |
| Phrasing | Simultaneous onsets count as one attack. Gap means the largest internal break between a release and the next attack. A fast run links attacks at most one third of a felt pulse apart. Adjacent bar rhythm matches ignore pitch. |
| Exact return | Longest pair of non-overlapping, nonempty spans with identical note starts across every part, including offset, track, channel, pitch, gate and velocity. This excludes controller data, incoming sustains and production changes. |
| Key overlap | A pitched key is attacked while it is still held on the same channel. The cue invites a check for ambiguous releases. |
| Audio | Integrated LUFS, loudness range in LU, sample peak, true peak, median positive mono spectral centroid from 4096-sample frames, and runs below −55 dB for at least one second. The last 20 ms peak uses stereo at 24 kHz. An absent end peak can indicate silence or unavailable tail data. |

The dashboard separates measured checks from listening cues. Skip inferences
about style, hook strength, phrases or audible clipping from the numbers alone.
MIDI observations follow physical keys. Pedal, reverb and renderer latency
can change what you hear. A cue starts two seconds before the MIDI position.
A window on a shared piano track can include both hands.

## Listening

`--match` writes local FLAC copies with a constant gain toward −23 LUFS and
a −2 dB peak ceiling based on the louder measured peak. The source MP3 stays
unchanged. Check the resulting levels before collecting responses. Keep the
gain choice consistent. Switching to original audio can raise the level.

Open **Listening form**. Record brief fit, style fit, musical continuity and
audio quality independently on a 1–5 scale. A 1 indicates a clear problem,
3 a mixed result and 5 a convincing result. Leave an uncertain dimension
blank. Add a time and a concrete observation. The form is a single-sample
review, with the brief visible. It provides no blind comparison or ranking.

Export before reloading or closing the page. Save one JSON per listener and
supply each file once. The following command writes `listening.json` next to
the results file. It rejects stale hashes and duplicate case IDs within a
form, separates playback gains, preserves notes, and reports counts, score
distributions, means and medians for each dimension. Empty scores stay absent.

```bash
python evaluation/listening.py outputs/evaluation/results.json outputs/listener1.json outputs/listener2.json
```

See the [first pilot](pilot.md) for scope, failures and listening leads.

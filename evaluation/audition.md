# Listening during composition

The question in this Neo-soul sketch was whether the right hand could
finish a quiet phrase over the chords. Both hands use one electric piano.
The same four bars play twice. On the repeat, only the chord segment gets
a velocity scale of 0.68. This was a choice for this patch and phrase.

## Reproduce the two takes

From the repository root, run the following commands with the project
dependencies installed. Use new output directories on subsequent runs.

```bash
python skills/beatflow-skill/scripts/run.py compose evaluation/keyboard.py --midi outputs/keys.mid --composition outputs/keys.json --report outputs/keys.report.json
python skills/beatflow-skill/scripts/run.py audition outputs/keys.json --voice right --phrase theme@draft --context 0 --out outputs/draft
python skills/beatflow-skill/scripts/run.py audition outputs/keys.json --voice right --phrase theme@lighter --context 0 --out outputs/lighter
```

Add `--soundfont /path/to/bank.sf2` to both audition commands for
WAVs with a local MIDI-capable VLC. See the [audition guide](../skills/beatflow-skill/references/diagnostics.md#audition)
for render settings. Play both mixes on the same patch at a common gain.
Where does the quiet end of the melody go? Then play the focus and backing.
Switch back to the mixes in the opposite order. Keep a tie if it sounds like one.

In both `cues.json` files the last right-hand note begins **9.286 s** into
the clip. It is MIDI key 58, event 18 in `tune`. In the second take this is
bar 8, about 20.714 s into the full piece. The two focus MIDI files should be
identical. Soloing the entire keyboard track would include both hands.

## What changed after listening

These are the author's listening notes from four short arrangements.
They reflect one set of preferences. There were no independent listener
ratings. The previews used MuseScore General v0.1.3. A second pass with
Timbres of Heaven helped separate instrument balance from note choices.

| Passage | Kept | Tried and discarded |
| --- | --- | --- |
| Piano pop, 6/8, bars 6–8 | A single string line answers after the piano reaches its high F. The pickup now stays audible. | Lowering the early sustained chord still obscured the piano. |
| Fusion, 122 BPM, bars 8–9 | Hold the last piano note over the climbing bass. Remove the fill and crash that competed with the returning theme. | Four extra passing notes crowded the turn. Removing the bass climb lost the forward motion. |
| UK garage, 132 BPM, bars 8–10 | Anticipate the downbeat with the vibes. Leave room by removing two snare hits. | Removing four hits thinned the groove. Filling the ending covered a useful pause. |
| Neo-soul, 84 BPM, bars 1–4 and 8–9 | Keep the lighter chords through the expanded arrangement. Leave the breath before the theme returns. | Extending the last B-flat across the gap weakened the pickup. |

The longer Neo-soul take also revealed a shared E-flat in bar 6. The
right hand sounded fine by itself. A left-hand attack on the same channel
could cut off the held key. Revoicing the chord kept the melody intact.
On the second bank, the Garage mix reached full scale at a synthesis gain
of 0.5. Rerendering at 0.25 removed the overload before listening again.

For a new piece, record the checkpoint, bar, part, what caught your ear,
one candidate change and the reason for keeping or discarding it. Revisit
the entrance and the ending in the exported mix. A technical check can
locate a collision or a clipped preview. It cannot decide how long the
musical pause should be.

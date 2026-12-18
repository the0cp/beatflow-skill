# BeatFlow Skill

Compose complete, editable multi-track MIDI with Codex.

BeatFlow turns a musical brief into an explicit Python composition, validates
hard structural contracts, realizes exact notes, and exports deterministic
Standard MIDI. Musical decisions remain inspectable: timing, roles, phrases,
arrangement, voices, and themes are data rather than hidden model state.

[BeatFlow 3.1.0](CHANGELOG.md) requires Python 3.10 or newer. Its only runtime
dependencies are Pydantic and Mido. You can use it without `music21`.

## Examples

| Example | Files | Listen for |
| --- | --- | --- |
| Trap · 144 BPM · F minor | [MP3 (1:49)](examples/trap_144bpm_f_minor_808_glides_bell_pluck.mp3?raw=true) · [MIDI](examples/trap_144bpm_f_minor_808_glides_bell_pluck.mid) | A bell hook over a half-time beat, sliding 808 bass and shifting hi-hat accents |
| Jazz fusion · 120 BPM · A major | [MP3 (2:26)](examples/fusion_120bpm_a_major_alto_sax_piano_slap_bass.mp3?raw=true) · [MIDI](examples/fusion_120bpm_a_major_alto_sax_piano_slap_bass.mid) | An alto sax melody over slap bass and crisp guitar chords, a sixteen-bar piano solo and a three-way unison break |
| Orchestral · 90 BPM · D major | [MP3 (2:27)](examples/orchestral_90bpm_d_major_woodwinds_strings_horns.mp3?raw=true) · [MIDI](examples/orchestral_90bpm_d_major_woodwinds_strings_horns.mid) | A flute theme in 3/4 passes through clarinet, cello and oboe before a full orchestral return with strings, horns and timpani |
| Motet · 108 BPM · D Dorian | [MP3 (2:35)](examples/motet_satb_d_dorian_a_cappella.mp3?raw=true) · [MIDI](examples/motet_satb_d_dorian_a_cappella.mid)<br>[PDF](examples/motet_satb_d_dorian_a_cappella.pdf) · [MusicXML](examples/motet_satb_d_dorian_a_cappella.musicxml?raw=true) | Four unaccompanied voices trade a rising fourth in a Palestrina-style setting of *Da pacem, Domine* |

In the Trap example, the drums drop out at **1:00** and the hook returns
at **1:13**. BeatFlow exported the notes. A separate production pass added
the 808 pitch bends to the MIDI and rendered the MP3 with custom synths.

In the jazz fusion example, listen for the opening piano and bass riff.
The piano takes a sixteen-bar solo at **1:04**. At **1:36**, the sax,
piano and bass rework the riff in octaves, then the sax
brings back the theme at **1:44**. The MIDI separates the pianist's hands.
The MP3 adds sax bends and vibrato in a separate render.

In the orchestral example, the flute introduces an eight-bar theme at
**0:08**. The clarinet takes it to G major at **0:24**, and the cello
stretches it to sixteen bars at **0:40** while the piano keeps moving.
At **1:12** the oboe turns each rising interval into a fall and vice versa.
The first violins bring back the original melody at **1:44**. The MP3
uses a separate render of the 14 MIDI parts with sampled instruments
and concert hall reverb.

In the motet, the tenor sings first, followed by the alto, soprano and
bass. At **1:57**, all four voices sing *nisi tu* in the same rhythm.
At **2:03**, the tenor brings back the opening phrase on *Deus*.
The score marks 54 half notes per minute in cut time. A separate pass
added Latin lyrics and expression to the MIDI, produced the PDF and
MusicXML scores, and rendered the MP3 with choir samples and synthesized
vowels.

## Design

```text
musical brief
  -> Codex-authored build() script
  -> Composition 1.2
  -> hard validation
  -> RealizedScore (exact notes + source identity)
  -> advisory checks for declared intent
  -> Standard MIDI
```

There is no public Project/Clip/Link layer. The renderer and analyzers consume
the same realized score. Diagnostics check explicit contracts for duration,
phrasing, arrivals, silence, role interaction, counterpoint and thematic
relationships. They also locate playback issues such as two parts sharing
an active MIDI key. BeatFlow leaves musical judgment to the listener.

## Install

With the Skills CLI:

```bash
npx skills add the0cp/beatflow-skill --skill beatflow-skill --global --agent codex --yes
```

Or from Codex:

```text
$skill-installer install https://github.com/the0cp/beatflow-skill/tree/master/skills/beatflow-skill
```

Run the smoke test from the installed skill directory:

```bash
python scripts/run.py self-check
```

The launcher creates an isolated cached environment. When pinned dependencies
change, it rebuilds that environment so removed packages do not linger. Set
`BEATFLOW_CACHE_DIR` to move the cache.

## Ask Codex to compose

```text
Use $beatflow-skill to compose a 2-3 minute neo-soul piece in 4/4 at about
88 BPM. Use Rhodes voicings with a designed top-note line, an independent
electric bass, restrained drums, and deliberate melodic space. Validate the
composition, revise structural problems, and export MIDI plus Composition and
diagnostic JSON.
```

BeatFlow writes source and outputs in your workspace, not inside the installed
skill. A trusted composition script must expose `build()`:

```python
from beatflow_core.composer import SongBuilder, beat, chord

def build():
    song = SongBuilder(
        "Small Example", intent="A spacious two-bar idea.",
        bpm=88, tonic="D", mode="minor",
    )
    song.track(
        "trk_keys", "Rhodes", program=4,
        low=48, center=62, high=79,
    )
    section = song.section("sec_a", "A", bars=2, energy=0.5)
    section.chord_bar(1, "Dm9")
    section.chord_bar(2, "Gm9")
    keys = section.segment(
        "seg_keys", "Rhodes", track="trk_keys",
        functions=["harmony"], start=beat(0), duration=beat(8),
    )
    keys.chord(beat(0), beat(3), notes=4, top_target=chord(3))
    keys.chord(beat(4), beat(3), notes=4, top_target=chord(5))
    keys.end()
    section.end()
    song.play("occ_a", "sec_a")
    return song.build()
```

Render it:

```bash
python skills/beatflow-skill/scripts/run.py compose song.py \
  --midi song.mid \
  --composition song.composition.json \
  --report song.report.json
```

The script reproduces the first take. Keep the latest accepted Composition
and the edit lists for later revisions. Composition, MIDI and report writes
are atomic per file.

## Commands

```bash
python skills/beatflow-skill/scripts/run.py compose song.py --midi song.mid --composition song.composition.json --report song.report.json
python skills/beatflow-skill/scripts/run.py analyze song.composition.json --output analysis.json
python skills/beatflow-skill/scripts/run.py compare first.json second.json --output comparison.json
python skills/beatflow-skill/scripts/run.py compare before.json after.json --revision --output revision.json
python skills/beatflow-skill/scripts/run.py inspect song.mid
python skills/beatflow-skill/scripts/run.py compare first.mid second.mid --track 1 --bars 9:16 --pitch-range 72:127
python skills/beatflow-skill/scripts/run.py compare first.json second.json --function foreground --bars 9:16
python skills/beatflow-skill/scripts/run.py inspect --schema --output composition.schema.json
python skills/beatflow-skill/scripts/run.py self-check
```

## Listen to a draft

Start with a passage that crosses into the next section. Play the mix
before isolating the part that caught your ear.

```bash
python skills/beatflow-skill/scripts/run.py audition song.composition.json --track trk_keys --bars 1:2 --out listen-1
```

The folder contains aligned MIDI copies of the mix, selected part and
remaining parts. For WAV previews, add `--soundfont /path/to/bank.sf2`
with a local VLC build that supports MIDI. Supply `--vlc /path/to/vlc`
if needed. The [audition guide](skills/beatflow-skill/references/diagnostics.md#audition)
explains how to trace a time in `cues.json` back to a played note.
Try one change and replay the transition at the same gain. Keep the
original if the edit loses the part of the phrase you liked.
The [keyboard example](evaluation/audition.md) plays the same four
bars twice with a lighter left hand on the repeat. Try isolating the
right hand, then use the cue sheet to find its last note.

## Revise one passage

Try the 116 BPM sax part in bars 18–21 from the evaluation set. The first
command builds the source score and reference pair from a development
checkout. The remaining commands work with your own Composition JSON and
edit list too.

```bash
python evaluation/returns.py onset
python skills/beatflow-skill/scripts/run.py inspect outputs/onset/source.json --track sax --bars 18:21 --events
python skills/beatflow-skill/scripts/run.py revise outputs/onset/source.json evaluation/sax_onsets.json --track sax --bars 18:21 --out outputs/onset/edit
```

Play `before.clip.mid` and `after.clip.mid` in the output directory. Both
include bars 17–22. The first sax note carries over into the selection and
the final note continues into bar 22. Both stay fixed. Ten attacks move
inside the phrase while the pitch sequence, durations, touch and backing
stay intact. The full revised MIDI, editable JSON and change report sit
alongside the clips.

Use [local edits](skills/beatflow-skill/references/diagnostics.md#local-edits)
for a named phrase, one voice on a shared track or a single repeat. The
[listening study](evaluation/returns.md#sax-timing-study) shows how to
compare the two versions without seeing their labels.

## Listen across a phrase boundary

Try the bell part from the Trap example, starting at **0:07**. From the
repository root, inspect two four-bar phrases on track 1.

```bash
python skills/beatflow-skill/scripts/run.py inspect examples/trap_144bpm_f_minor_808_glides_bell_pluck.mid --track 1 --bars 5:12 --window-bars 4 --events
```

The first phrase has 14 attacks and the second has 15. Both end with a C5
that starts on the last eighth note and lasts until the next downbeat.
Look at `last_attack`, `release` and `next_attack` in each window.

Develop a motif into a line over changing harmony. Keep the next entrance
when auditioning the transition. For fluent solos, shape the acceleration,
accent pattern and exit of each run. Try both a continuation in the lead
and a reply from another voice. See the [writing guide](skills/beatflow-skill/references/phrasing.md).

`analyze` now follows each performed occurrence, including its mutes, gates
and transposition. It reports the longest internal break, the last attack and
release, possible replies, and the next entrance. A repeated ending can be
deliberate. `compare` keeps the six plan dimensions separate from the performed
note changes. Select a declared voice in JSON or check a MIDI track with
`--events` before inferring a melody. See [diagnostics and selection](skills/beatflow-skill/references/diagnostics.md).

**Upgrading from 3.0** — Segment starts now affect MIDI timing and harmony
lookup. Remove any workaround that added the segment start to event times.
Repeated contracts use `intent_id@occurrence_id`. Simultaneous notes count as
one attack in stage and arrival budgets. The Composition schema stays at 1.2.

## Supported musical model

- exact rational timing, tuplets, literal durations, and meter-aware helpers;
- functional, relative, and absolute pitch targets;
- common lead-sheet chords through altered 13ths, omissions, and slash bass;
- deterministic voicing with designed chord top notes;
- reusable sections and occurrence-level treatments;
- optional phrase, arrival, silence, interaction, voice, counterpoint, and
  thematic contracts;
- source-located counterpoint and thematic findings;
- type-1 Standard MIDI with conductor markers and stable channel assignment.

Unsupported chord spellings fail clearly instead of being guessed. General
MIDI playback is a preview; final timbre belongs in a DAW or destination
instrument.

## Evaluation

Run a local audit of the four published examples from a development checkout.
Open `outputs/evaluation/index.html` to listen at specific bars, check the MIDI
and render measurements, or export a listening form.

```bash
python evaluation/run.py
```

The [evaluation guide](evaluation/README.md) includes twelve prewritten briefs,
optional loudness matching with FFmpeg and a [pilot report](evaluation/pilot.md).
The [theme return study](evaluation/returns.md) isolates pitch, note length
and bass changes in five pieces for randomized listening.
The [local edit study](evaluation/decisions.md) tests six changes on the
same two phrases. It includes identical pairs and measures how much extra
sound a longer MIDI note produces on two different sound banks.
The evaluation tools live outside the installed skill.

## Develop

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
$env:PYTHONPATH=(Resolve-Path 'skills\beatflow-skill\scripts').Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
python skills\beatflow-skill\scripts\run.py self-check
```

Repository layout:

- `skills/beatflow-skill/SKILL.md`: Codex workflow
- `skills/beatflow-skill/scripts/beatflow_core`: compact runtime
- `skills/beatflow-skill/references`: conditional format/diagnostic/architecture detail
- `examples`: listening snapshots
- `evaluation`: independent brief checks, listening forms and audio measurements
- `tests`: composition, phrasing, counterpoint, and thematic regression tests

## License

GPL-3.0-only. See [LICENSE](LICENSE).

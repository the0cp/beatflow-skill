# Architecture

BeatFlow has one public musical model and one render path:

```text
trusted build() script
  -> Composition
  -> hard validation
  -> RealizedScore (exact notes + source identities)
  -> Standard MIDI
```

`Composition` owns musical intent, reusable sections, timeline occurrences,
and optional analytical contracts. `RealizedScore` is an internal immutable
view used by rendering, phrase checks, counterpoint and thematic analysis.
The compiler adds the segment start once before harmony lookup, then adds
the occurrence offset. It applies the track volume and rounds gates to ticks
once. Local evidence uses the same notes. A MIDI reader can also supply
key events to this analysis without inventing a Composition or voice labels.

There is no public Project/Clip/Link layer. Occurrence treatments operate on
segments during realization. The MIDI renderer consumes the same realized
notes the analyzers inspect, preventing divergent interpretations.

The runtime depends only on Pydantic and Mido. A small lead-sheet parser
supports the documented common chord vocabulary; unsupported symbols fail
validation explicitly. It does not attempt to replace a general notation
library.

`revise` uses the same realized source identities as `inspect`. A shared
segment gets a disabled variant enabled only in the edited play. The play
retains its treatments and thematic references. The whole score is realized
again and checked before any output. The CLI writes files atomically. Keep
the source script, Composition checkpoint and edit list to reproduce a take.

`audition` partitions the realized segments by track or voice before
calling the same excerpt renderer. The optional VLC pass works on private
MIDI copies and adds decay time there. The evaluation renderer shares that
pass. The skill has no dependency on the evaluation directory.

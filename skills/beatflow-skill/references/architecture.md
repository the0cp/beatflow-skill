# Architecture

BeatFlow 3.1 has one public musical model and one render path:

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

The CLI surface is intentionally limited to `compose`, `analyze`, `compare`,
`inspect`, and `self-check`. Outputs use sibling temporary files and atomic
replacement. The source script remains the durable checkpoint.

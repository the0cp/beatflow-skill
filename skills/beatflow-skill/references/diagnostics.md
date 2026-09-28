# Diagnostics

Validation and diagnostics have different authority.

Validation rejects unsafe or ambiguous structure: broken references, duplicate
IDs, timeline/harmony gaps, out-of-bounds or unrepresentable timing,
unsupported chords, invalid functional degrees, monophonic overlap, and
inconsistent voice/counterpoint ownership.

Diagnostics are advisory and run only against explicit intent:

- target duration;
- function-overlap contracts;
- declared silence;
- phrase continuity and stage attack/polyphony budgets;
- arrival hold and post-arrival budgets;
- declared counterpoint scopes;
- declared thematic relationships.

There are no global genre, density, syncopation, or melodic-quality scores.
A warning means “the authored result conflicts with its own contract,” not
“the music is bad.”

Use `analyze composition.json` for validation plus diagnostics. Use `compare`
for candidate fingerprints across rhythm, harmony, phrasing, voice
coordination, themes, and form. Similarity is descriptive and has no quality
score. Use `compare --revision before.json after.json` to list resolved,
introduced, and persistent findings.

Revise from the highest causal layer: shared clock, role ownership, phrase and
arrival, harmony/bass/voicing, contour, then articulation. If a warning exposes
a bad contract rather than bad music, revise the contract explicitly.

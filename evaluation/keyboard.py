# SPDX-License-Identifier: GPL-3.0-only
"""One four-bar Neo-soul sketch, twice. Only the left hand changes on the repeat."""

from fractions import Fraction

from beatflow_core.composer import SongBuilder, midi


def build():
    song = SongBuilder("neo_soul_84_b_flat_keyboard_balance", intent=__doc__, bpm=84, tonic="Bb", mode="major")
    song.track("keys", "Electric piano", program=4, volume=.95, low=38, center=63, high=85)
    song.track("bass", "Finger bass", program=33, volume=.66, monophonic=True, low=28, center=39, high=57)
    song.track("kit", "Kit", percussion=True, volume=.71)
    song.voice("right", "Singing line")
    section = song.section("take", "Opening phrase", bars=4, energy=.55)
    for start, length, chord in [
        (0, 4, "Ebmaj9"), (4, 2, "Dm9"), (6, 2, "G7b9"), (8, 2, "Cm9"), (10, 2, "F13"), (12, 4, "Bbmaj9"),
    ]:
        section.harmony_span(start, length, chord)
    section.phrase("theme", 0, 16, attention="foreground")

    # Both hands share a patch. Only the melody needs a monophonic voice.
    tune = section.segment("tune", "Melody", track="keys", voice="right", functions=["foreground"], start=0, duration=16)
    comp = section.segment("comp", "Chords", track="keys", functions=["harmony"], start=0, duration=16)
    roots = section.segment("roots", "Bass", track="bass", functions=["low"], start=0, duration=16)
    kit = section.segment("pocket", "Drums", track="kit", functions=["pulse"], start=0, duration=16)

    # Offset and gate in sixteenths from the start of the phrase, MIDI key, touch.
    for t, gate, key, touch in [
        (2, 1, 65, 24), (3, 3, 67, 49), (6, 6, 74, 90), (12, 2, 72, 43), (14, 1, 70, 32), (15, 4, 69, 56),
        (20, 2, 65, 36), (22, 1, 67, 41), (23, 3, 69, 63), (26, 1, 70, 21), (27, 5, 71, 64),
        (32, 7, 72, 82), (41, 1, 70, 15), (42, 2, 67, 39), (44, 2, 65, 33), (46, 1, 63, 17), (47, 3, 62, 68),
        (50, 2, 60, 31), (52, 6, 58, 18),
    ]:
        tune.note(Fraction(t, 4), Fraction(gate, 4), midi(key), accent=touch / 100)
    for t, gate, chord in [
        (0, 5, (50, 55, 58)), (9, 2, (50, 55, 58)), (13, 2, (50, 55, 58)),
        (17, 5, (48, 53, 57)), (24, 6, (47, 53, 56)),
        (32, 3, (51, 55, 58)), (37, 2, (51, 55, 58)), (40, 6, (45, 51, 55)),
        (48, 6, (45, 50, 53)), (59, 3, (45, 50, 53)),
    ]:
        for i, key in enumerate(chord):
            comp.note(Fraction(t, 4), Fraction(gate, 4), midi(key), accent=.12 + .05 * i)
    for t, gate, key in [
        (0, 5, 39), (7, 1, 46), (10, 2, 50), (13, 2, 45), (15, 1, 37),
        (16, 4, 38), (22, 2, 45), (24, 4, 31), (30, 2, 35),
        (32, 6, 36), (39, 1, 43), (40, 3, 41), (45, 2, 36), (47, 1, 33),
        (48, 6, 34), (55, 2, 41), (58, 2, 45), (60, 3, 46),
    ]:
        roots.note(Fraction(t, 4), Fraction(gate, 4), midi(key), accent=.77 if gate >= 3 else .34)
    for bar, kicks in enumerate([(0, 7, 10), (0, 6, 8, 14), (0, 3, 10), (0, 7, 12)]):
        downbeat = 4 * bar
        for t in kicks:
            kit.drum(downbeat + Fraction(t, 4), Fraction(1, 4), 36, velocity=99 if t == 0 else 75)
        for t in (4, 12):
            kit.drum(downbeat + Fraction(t, 4), Fraction(1, 4), 38, velocity=87 if t == 4 else 96)
        for t, velocity in [(0, 54), (2, 41), (4, 51), (6, 38), (7, 23), (8, 57), (10, 42), (12, 53), (14, 35)]:
            kit.drum(downbeat + Fraction(t, 4), Fraction(1, 4), 42, velocity=velocity)
        if bar in (0, 2):
            kit.drum(downbeat + Fraction(11, 4), Fraction(1, 4), 38, velocity=26)
    for part in (tune, comp, roots, kit):
        part.end()
    section.end()
    song.play("draft", "take").play("lighter", "take")
    song.arrange("lighter", "comp", velocity=.68)
    return song.build()

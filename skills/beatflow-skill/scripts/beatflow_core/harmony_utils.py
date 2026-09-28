# SPDX-License-Identifier: GPL-3.0-only
"""Compact lead-sheet chord parsing without a notation-framework runtime."""

from __future__ import annotations

import re
from dataclasses import dataclass

ROOT_PC = {
    "C": 0, "C#": 1, "D-": 1, "D": 2, "D#": 3, "E-": 3,
    "E": 4, "F": 5, "F#": 6, "G-": 6, "G": 7, "G#": 8,
    "A-": 8, "A": 9, "A#": 10, "B-": 10, "B": 11,
}


@dataclass(frozen=True)
class ChordInfo:
    symbol: str
    root_pc: int
    degrees: dict[int, int]
    bass_pc: int | None = None

    @property
    def intervals(self) -> tuple[int, ...]:
        return tuple(sorted(set(self.degrees.values())))

    @property
    def pitch_classes(self) -> tuple[int, ...]:
        return tuple((self.root_pc + item) % 12 for item in self.intervals)


def normalize_chord_symbol(symbol: str) -> str:
    normalized = symbol.strip().replace("♭", "b").replace("♯", "#")
    normalized = re.sub(r"^([A-G])b", r"\1-", normalized)
    normalized = re.sub(r"/([A-G])b$", r"/\1-", normalized)
    return normalized


def parse_chord_symbol(symbol: str) -> ChordInfo:
    """Parse the common lead-sheet qualities used by BeatFlow."""

    normalized = (
        normalize_chord_symbol(symbol)
        .replace("△", "maj")
        .replace("Δ", "maj")
        .replace("ø", "m7b5")
    )
    match = re.fullmatch(
        r"([A-G](?:#|-)?)([^/]*)(?:/([A-G](?:#|-)?))?",
        normalized,
    )
    if match is None or match.group(1) not in ROOT_PC:
        raise ValueError(f"unsupported chord symbol '{symbol}'")
    suffix = match.group(2).replace("(", "").replace(")", "").replace(" ", "")
    tokens: list[str] = []
    remainder = suffix
    token_pattern = re.compile(
        r"^(maj|min|dim|aug|sus2|sus4|sus|add(?:2|4|6|9|11|13)|"
        r"(?:no|omit)(?:3|5)|M|m|[+o°]|[#b](?:5|9|11|13)|13|11|9|7|6)"
    )
    while remainder:
        token = token_pattern.match(remainder)
        if token is None:
            raise ValueError(f"unsupported chord symbol '{symbol}'")
        tokens.append(token.group(1))
        remainder = remainder[token.end():]

    lower = suffix.lower()
    degrees = {1: 0, 3: 4, 5: 7}

    minor = (
        suffix.startswith("m") and not lower.startswith("maj")
    ) or lower.startswith("min")
    if minor:
        degrees[3] = 3
    if "dim" in lower or "°" in suffix or lower.startswith("o"):
        degrees[3], degrees[5] = 3, 6
    if "aug" in lower or "+" in suffix:
        degrees[5] = 8
    if "sus2" in lower:
        degrees.pop(3, None)
        degrees[2] = 2
    elif "sus" in lower:
        degrees.pop(3, None)
        degrees[4] = 5

    major_seventh = lower.startswith("maj") or suffix.startswith("M")
    bare_extensions = {token for token in tokens if token in {"7", "9", "11", "13"}}
    if bare_extensions:
        degrees[7] = 11 if major_seventh else 10
    if "dim7" in lower or "°7" in suffix:
        degrees[7] = 9
    if re.search(r"(?:^|[^0-9])6(?:[^0-9]|$)", suffix):
        degrees[6] = 9
    if "9" in bare_extensions or "add9" in tokens:
        degrees[2] = 2
    if "11" in bare_extensions or "add11" in tokens:
        degrees[4] = 5
    if "13" in bare_extensions or "add13" in tokens:
        degrees[6] = 9
    if "add2" in tokens:
        degrees[2] = 2
    if "add4" in tokens:
        degrees[4] = 5
    if "add6" in tokens:
        degrees[6] = 9

    for accidental, degree_text in re.findall(r"([b#])(5|9|11|13)", suffix):
        degree = {"5": 5, "9": 2, "11": 4, "13": 6}[degree_text]
        natural = {2: 2, 4: 5, 5: 7, 6: 9}[degree]
        degrees[degree] = natural + (-1 if accidental == "b" else 1)
    for degree_text in re.findall(r"(?:no|omit)(3|5)", lower):
        degrees.pop(int(degree_text), None)

    return ChordInfo(
        symbol=normalized,
        root_pc=ROOT_PC[match.group(1)],
        degrees={key: value % 12 for key, value in degrees.items()},
        bass_pc=ROOT_PC[match.group(3)] if match.group(3) else None,
    )

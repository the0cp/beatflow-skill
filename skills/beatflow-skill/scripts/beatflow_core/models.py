# SPDX-License-Identifier: GPL-3.0-only
"""Small shared types used by the Composition schema."""

from __future__ import annotations

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Mode(str, Enum):
    MAJOR = "major"
    MINOR = "minor"
    DORIAN = "dorian"
    PHRYGIAN = "phrygian"
    LYDIAN = "lydian"
    MIXOLYDIAN = "mixolydian"
    LOCRIAN = "locrian"


class TimeSignature(StrictModel):
    numerator: int = Field(default=4, ge=1, le=32)
    denominator: int = 4

    @field_validator("denominator")
    @classmethod
    def denominator_must_be_power_of_two(cls, value: int) -> int:
        if value not in {1, 2, 4, 8, 16, 32}:
            raise ValueError("denominator must be one of 1, 2, 4, 8, 16, 32")
        return value


class KeySignature(StrictModel):
    tonic: str = Field(default="C", pattern=r"^[A-G](?:#|b)?$")
    mode: Mode = Mode.MAJOR

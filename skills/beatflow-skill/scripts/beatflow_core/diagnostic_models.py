# SPDX-License-Identifier: GPL-3.0-only
"""Shared diagnostic report models and source locations."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DiagnosticLocation(BaseModel):
    """One authored location that contributed to a diagnostic finding."""

    model_config = ConfigDict(extra="forbid")

    path: str | None = None
    occurrence_id: str | None = None
    section_id: str | None = None
    segment_id: str | None = None
    voice_id: str | None = None
    onset: str | None = None


class DiagnosticIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["warning", "info"]
    dimension: str
    code: str
    message: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    suggestion: str | None = None
    locations: list[DiagnosticLocation] = Field(default_factory=list)


class DiagnosticReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structurally_valid: bool
    warnings: int
    infos: int
    issues: list[DiagnosticIssue]
    metrics: dict[str, Any] = Field(default_factory=dict)

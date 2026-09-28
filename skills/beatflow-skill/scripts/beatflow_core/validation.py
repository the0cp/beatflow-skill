# SPDX-License-Identifier: GPL-3.0-only
"""Small shared report types used by validation and diagnostics."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning"]
    code: str
    path: str
    message: str
    hint: str | None = None


class ValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    errors: int
    warnings: int
    issues: list[Issue]
    stats: dict[str, Any] = Field(default_factory=dict)


def report(issues: list[Issue], **stats: Any) -> ValidationReport:
    errors = sum(issue.severity == "error" for issue in issues)
    warnings = sum(issue.severity == "warning" for issue in issues)
    return ValidationReport(
        valid=errors == 0,
        errors=errors,
        warnings=warnings,
        issues=issues,
        stats=stats,
    )

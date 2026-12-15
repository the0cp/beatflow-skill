# SPDX-License-Identifier: GPL-3.0-only
"""BeatFlow's compact composition and MIDI core."""

from .composition_compiler import realize_composition
from .composition_diagnostics import compare_compositions, compare_revisions, diagnose_composition
from .composition_models import Composition
from .composition_validation import validate_composition
from .counterpoint_diagnostics import analyze_counterpoint
from .renderer import render_composition
from .revision import revise
from .thematic_diagnostics import analyze_thematic_relations
from .validation import ValidationReport

__all__ = [
    "Composition",
    "ValidationReport",
    "__version__",
    "analyze_counterpoint",
    "analyze_thematic_relations",
    "compare_compositions",
    "compare_revisions",
    "diagnose_composition",
    "realize_composition",
    "render_composition",
    "revise",
    "validate_composition",
]

__version__ = "3.1.0"

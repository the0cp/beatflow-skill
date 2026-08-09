# SPDX-License-Identifier: GPL-3.0-only
"""BeatFlow's relational composition and MIDI rendering core."""

from .audition import create_audition_pack
from .composition_compiler import compile_composition
from .composition_diagnostics import diagnose_composition
from .composition_models import Composition
from .composition_validation import validate_composition
from .midi_profile import benchmark_midi, profile_midi, profile_midis
from .models import Project
from .renderer import render_project
from .validation import ValidationReport, validate_project

__all__ = [
    "Composition",
    "Project",
    "ValidationReport",
    "__version__",
    "benchmark_midi",
    "compile_composition",
    "create_audition_pack",
    "diagnose_composition",
    "profile_midi",
    "profile_midis",
    "render_project",
    "validate_composition",
    "validate_project",
]
__version__ = "2.0"

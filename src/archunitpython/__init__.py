"""ArchUnitPython - Architecture testing library for Python projects."""

__version__ = "1.9.0"

# Files API
# Common
from archunitpython.common import (
    CheckOptions,
    EmptyTestViolation,
    LoggingOptions,
    TechnicalError,
    UnparsableFileViolation,
    UserError,
    Violation,
)
from archunitpython.common.extraction import clear_graph_cache, extract_graph
from archunitpython.config import ConfiguredRule, rules_from_config
from archunitpython.files import files, project_files
from archunitpython.graph import dependency_graph, project_graph
from archunitpython.layers import layers, project_layers

# Metrics API
from archunitpython.metrics import metrics

# Slices API
from archunitpython.slices import project_slices

# Testing
from archunitpython.testing import assert_passes, format_violations

__all__ = [
    # Files
    "project_files",
    "files",
    # Graph
    "project_graph",
    "dependency_graph",
    # Layers
    "project_layers",
    "layers",
    # Config
    "rules_from_config",
    "ConfiguredRule",
    # Slices
    "project_slices",
    # Metrics
    "metrics",
    # Testing
    "assert_passes",
    "format_violations",
    # Common
    "Violation",
    "EmptyTestViolation",
    "UnparsableFileViolation",
    "CheckOptions",
    "LoggingOptions",
    "TechnicalError",
    "UserError",
    "extract_graph",
    "clear_graph_cache",
]

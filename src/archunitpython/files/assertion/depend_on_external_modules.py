"""Violation gathering for external module dependency rules."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from archunitpython.common.assertion.violation import Violation
from archunitpython.common.pattern_matching import matches_pattern
from archunitpython.common.projection.types import ProjectedEdge
from archunitpython.common.types import Filter

# The standard library of the running Python, plus the modules that the other
# supported versions add or have removed, so results do not depend on the Python
# version that runs the tests.
_STANDARD_LIBRARY = frozenset(sys.stdlib_module_names) | {
    "annotationlib",
    "compression",
    "profiling",
    "tomllib",
    "aifc",
    "asynchat",
    "asyncore",
    "audioop",
    "binhex",
    "cgi",
    "cgitb",
    "chunk",
    "crypt",
    "distutils",
    "imghdr",
    "imp",
    "lib2to3",
    "mailcap",
    "msilib",
    "nis",
    "nntplib",
    "ossaudiodev",
    "pipes",
    "smtpd",
    "sndhdr",
    "spwd",
    "sre_compile",
    "sre_constants",
    "sre_parse",
    "sunau",
    "telnetlib",
    "uu",
    "xdrlib",
}


def _is_standard_library_module(module_name: str) -> bool:
    """Return whether a dotted module name belongs to Python's standard library."""
    return module_name.split(".", 1)[0] in _STANDARD_LIBRARY


@dataclass
class ViolatingExternalModuleDependency(Violation):
    """An external module dependency that violates a rule."""

    dependency: ProjectedEdge
    is_negated: bool = False


def gather_depend_on_external_module_violations(
    edges: list[ProjectedEdge],
    subject_filters: list[Filter],
    module_filters: list[Filter],
    is_negated: bool,
    *,
    standard_library: bool = False,
) -> list[Violation]:
    """Check if files depend on forbidden/allowed external modules.

    Subject filters use AND semantics. Module filters use OR semantics, which
    makes it possible to express useful allowlists or blocklists for external
    module names. With ``standard_library``, every standard library module
    matches as well: an allowlist allows it, a blocklist forbids it.
    """
    violations: list[Violation] = []

    for edge in edges:
        source_matches = all(
            matches_pattern(edge.source_label, filter_) for filter_ in subject_filters
        )
        if not source_matches:
            continue

        target_matches = any(
            matches_pattern(edge.target_label, filter_) for filter_ in module_filters
        ) or (standard_library and _is_standard_library_module(edge.target_label))

        if is_negated:
            if target_matches:
                violations.append(
                    ViolatingExternalModuleDependency(dependency=edge, is_negated=True)
                )
        else:
            if not target_matches:
                violations.append(
                    ViolatingExternalModuleDependency(dependency=edge, is_negated=False)
                )

    return violations

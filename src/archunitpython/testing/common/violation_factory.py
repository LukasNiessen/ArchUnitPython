"""Convert violations to human-readable test messages.

Each violation starts with where it is (``path:line:col`` when known), so people
and tools can jump to it. What the rule demands is said once, in the header that
``format_violations`` writes above the violations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields, is_dataclass

from archunitpython.common.assertion.empty_test import checked_nouns, plural
from archunitpython.common.assertion.violation import EmptyTestViolation, Violation
from archunitpython.common.extraction.graph import Edge, ImportLocation
from archunitpython.common.fluentapi.rule_description import (
    display_path,
    format_number,
    written_pattern,
)
from archunitpython.common.projection.types import ProjectedEdge
from archunitpython.common.types import Filter
from archunitpython.files.assertion.custom_file_logic import CustomFileViolation
from archunitpython.files.assertion.cycle_free import ViolatingCycle
from archunitpython.files.assertion.depend_on_external_modules import (
    ViolatingExternalModuleDependency,
)
from archunitpython.files.assertion.depend_on_files import ViolatingFileDependency
from archunitpython.files.assertion.matching_files import ViolatingNode
from archunitpython.layers.assertion.layer_dependencies import LayerDependencyViolation
from archunitpython.metrics.assertion.metric_thresholds import (
    FileCountViolation,
    MetricViolation,
)
from archunitpython.slices.assertion.admissible_edges import ViolatingEdge

Segment = tuple[str, str]
"""A piece of a line and its style: ``path``, ``muted``, ``reference``, ``warning`` or ``text``."""

Line = tuple[Segment, ...]

_ARROW: tuple[Segment, ...] = (("text", " "), ("muted", "->"), ("text", " "))
_DEFAULT_REPR = re.compile(r" at 0x[0-9a-fA-F]+>")


@dataclass
class TestViolation:
    """A test-friendly violation representation.

    Attributes:
        message: The first line of the violation, as plain text.
        details: Further lines, as plain text, separated by newlines.
        lines: All lines as styled segments, for colored output.
    """

    message: str
    details: str
    lines: tuple[Line, ...] = ()


class ViolationFactory:
    """Convert violations to test-friendly format."""

    @staticmethod
    def from_violation(violation: Violation) -> TestViolation:
        lines = _describe(violation)
        plain = ["".join(text for _, text in line) for line in lines]
        return TestViolation(message=plain[0], details="\n".join(plain[1:]), lines=tuple(lines))


def _describe(violation: Violation) -> list[Line]:
    if isinstance(violation, EmptyTestViolation):
        return _empty_test(violation)
    if isinstance(violation, (ViolatingFileDependency, ViolatingExternalModuleDependency)):
        return _projected_edges([violation.dependency])
    if isinstance(violation, ViolatingCycle):
        return _projected_edges(violation.cycle)
    if isinstance(violation, LayerDependencyViolation):
        header = _aggregate_header(violation.source_layer, violation.target_layer)
        return [header, *_projected_edges([violation.dependency])]
    if isinstance(violation, ViolatingEdge):
        edge = violation.projected_edge
        return [_aggregate_header(edge.source_label, edge.target_label), *_projected_edges([edge])]
    if isinstance(violation, ViolatingNode):
        return [(("path", display_path(violation.projected_node.label)),)]
    if isinstance(violation, CustomFileViolation):
        return [(("path", display_path(violation.file_info.path)),)]
    if isinstance(violation, MetricViolation):
        return [_measured(violation.file_path, _metric_measurement(violation))]
    if isinstance(violation, FileCountViolation):
        measurement = f"{violation.metric_name} = {format_number(violation.metric_value)}"
        return [_measured(violation.file_path, measurement)]
    return [(("text", _unknown(violation)),)]


def _empty_test(violation: EmptyTestViolation) -> list[Line]:
    noun = violation.noun
    nouns = plural(noun)
    selection = (
        " and ".join(_written(item) for item in violation.filters) if violation.filters else None
    )
    first = (
        f"Empty test: no {noun} matches {selection} (the {checked_nouns(noun)} this rule checks), "
        "so it checks nothing."
        if selection is not None
        else f"Empty test: this rule found no {nouns} to check, so it checks nothing."
    )
    rest = [
        f"This check is deliberate: a rule that selects no {nouns} always passes "
        "and protects nothing.",
        f"Usually the pattern has a typo, or the {nouns} were moved or renamed.",
        "If the selection is meant to be empty, or you have another clear reason, "
        "you can turn this check off with CheckOptions(allow_empty_tests=True).",
    ]
    return [(("warning", first),), *((("text", line),) for line in rest)]


def _written(item: object) -> str:
    if isinstance(item, (Filter, str, re.Pattern)):
        return written_pattern(item)
    return str(item)


def _projected_edges(edges: list[ProjectedEdge]) -> list[Line]:
    """One line per reference behind the given dependencies.

    A reference that reaches several files (``from app.db import models`` reaches
    the package and its submodule) is one line with the targets comma-separated.
    """
    references: dict[tuple[str, ImportLocation | None], list[str]] = {}
    for edge in edges:
        raw_edges = edge.cumulated_edges or [
            Edge(source=edge.source_label, target=edge.target_label, external=False)
        ]
        for raw_edge in raw_edges:
            for location in raw_edge.locations or (None,):
                references.setdefault((raw_edge.source, location), []).append(raw_edge.target)
    return [
        _reference_line(source, location, targets)
        for (source, location), targets in references.items()
    ]


def _reference_line(source: str, location: ImportLocation | None, targets: list[str]) -> Line:
    target_segments: list[Segment] = []
    for target in dict.fromkeys(targets):
        if target_segments:
            target_segments.append(("text", ", "))
        target_segments.append(("path", display_path(target)))
    if location is None:
        return (("path", display_path(source)), *_ARROW, *target_segments)
    return (
        ("path", display_path(source)),
        ("muted", f":{location.line}:{location.column}"),
        *_ARROW,
        *target_segments,
        ("text", "   "),
        ("reference", location.specifier),
    )


def _aggregate_header(source: str, target: str) -> Line:
    return (("text", source), *_ARROW, ("text", target))


def _measured(file_path: str, measurement: str) -> Line:
    return (("path", display_path(file_path)), ("text", f"   {measurement}"))


def _metric_measurement(violation: MetricViolation) -> str:
    if violation.metric_name.startswith("zone_of_") and not violation.class_name:
        return f"in the zone of {violation.metric_name.removeprefix('zone_of_')}"
    measurement = f"{violation.metric_name} = {format_number(violation.metric_value)}"
    if violation.class_name:
        return f"class '{violation.class_name}', {measurement}"
    return measurement


def _unknown(violation: Violation) -> str:
    """Describe a violation of a custom checkable by its kind and its own message or fields."""
    kind = type(violation).__name__
    message = getattr(violation, "message", None)
    if isinstance(message, str) and message.strip():
        return f"{kind}: {message.strip()}"
    if type(violation).__str__ is not object.__str__:
        return f"{kind}: {violation}"
    if is_dataclass(violation):
        values = {field.name: getattr(violation, field.name) for field in fields(violation)}
    else:
        values = {
            name: value
            for name, value in getattr(violation, "__dict__", {}).items()
            if not name.startswith("_")
        }
    if not values:
        return f"{kind} (no message or fields)"
    return f"{kind}: " + ", ".join(f"{name}={_field_repr(value)}" for name, value in values.items())


def _field_repr(value: object) -> str:
    text = repr(value)
    return f"<{type(value).__name__}>" if _DEFAULT_REPR.search(text) else text

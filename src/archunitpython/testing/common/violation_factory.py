"""Convert violations to human-readable test messages.

Each violation starts with its kind (``File dependency violation``), followed by
where it is: one line per reference, starting with ``path:line:col`` when known,
so people and tools can jump to it. What the rule demands is said once, in the
header that ``format_violations`` writes above the violations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields, is_dataclass

from archunitpython.common.assertion.empty_test import DEPENDENCY_BETWEEN_FILES, plural
from archunitpython.common.assertion.violation import (
    EmptyTestViolation,
    UnparsableFileViolation,
    Violation,
)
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
from archunitpython.files.assertion.transitive_dependencies import (
    ViolatingTransitiveFileDependency,
)
from archunitpython.layers.assertion.layer_dependencies import LayerDependencyViolation
from archunitpython.metrics.assertion.metric_thresholds import (
    FileCountViolation,
    MetricViolation,
)
from archunitpython.slices.assertion.admissible_edges import ViolatingEdge

Segment = tuple[str, str]
"""A piece of a line and its style: ``kind``, ``path``, ``muted``, ``reference``,
``warning`` or ``text``."""

Line = tuple[Segment, ...]

_ARROW: tuple[Segment, ...] = (("text", " "), ("muted", "->"), ("text", " "))
_DEFAULT_REPR = re.compile(r" at 0x[0-9a-fA-F]+>")


@dataclass
class TestViolation:
    """A test-friendly violation representation.

    Attributes:
        message: The first line of the violation, its kind, as plain text.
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
    if isinstance(violation, UnparsableFileViolation):
        return _unparsable(violation)
    if isinstance(violation, ViolatingFileDependency):
        return [_kind("File dependency violation"), *_projected_edges([violation.dependency])]
    if isinstance(violation, ViolatingExternalModuleDependency):
        return [
            _kind("External module dependency violation"),
            *_projected_edges([violation.dependency]),
        ]
    if isinstance(violation, ViolatingTransitiveFileDependency):
        # One line per import on the chain, from the checked file to the forbidden one.
        return [
            _kind("Transitive file dependency violation"),
            *_projected_edges(violation.chain),
        ]
    if isinstance(violation, ViolatingCycle):
        return [_kind("Circular dependency detected"), *_projected_edges(violation.cycle)]
    if isinstance(violation, LayerDependencyViolation):
        header = _aggregate_header(
            "Layer dependency violation", violation.source_layer, violation.target_layer
        )
        return [header, *_projected_edges([violation.dependency])]
    if isinstance(violation, ViolatingEdge):
        edge = violation.projected_edge
        header = _aggregate_header(
            "Slice dependency violation", edge.source_label, edge.target_label
        )
        return [header, *_projected_edges([edge])]
    if isinstance(violation, ViolatingNode):
        return [
            _kind("File pattern violation"),
            (("path", display_path(violation.projected_node.label)),),
        ]
    if isinstance(violation, CustomFileViolation):
        kind = violation.message.strip() or "Custom condition violation"
        return [_kind(kind), (("path", display_path(violation.file_info.path)),)]
    if isinstance(violation, MetricViolation):
        return [
            _kind(f"Metric '{violation.metric_name}' violation"),
            _measured(violation.file_path, _metric_measurement(violation)),
        ]
    if isinstance(violation, FileCountViolation):
        measurement = f"{violation.metric_name} = {format_number(violation.metric_value)}"
        return [
            _kind(f"File metric '{violation.metric_name}' violation"),
            _measured(violation.file_path, measurement),
        ]
    return [_kind("Architecture violation"), (("text", _unknown(violation)),)]


def _kind(text: str) -> Line:
    """The first line of a violation: what kind of violation it is."""
    return (("kind", text),)


def _empty_test(violation: EmptyTestViolation) -> list[Line]:
    selection = (
        " and ".join(_written(item) for item in violation.filters) if violation.filters else None
    )
    if violation.noun == DEPENDENCY_BETWEEN_FILES:
        # A cycle rule whose files do not depend on each other: files match, so the
        # pattern is not the likely problem.
        first = (
            f"Empty test: none of the files matching {selection} depends on another of them, "
            "so this rule checks nothing."
            if selection is not None
            else "Empty test: no file of the project depends on another one, "
            "so this rule checks nothing."
        )
        rest = [
            "This check is deliberate: a rule with nothing to check always passes "
            "and protects nothing.",
            "If that is expected, or you have another clear reason, "
            "you can turn this check off with CheckOptions(allow_empty_tests=True).",
        ]
        return [(("warning", first),), *((("text", line),) for line in rest)]

    noun = violation.noun
    nouns = plural(noun)
    role = violation.role or f"the {nouns} this rule checks"
    first = (
        f"Empty test: no {noun} matches {selection} ({role}), so it checks nothing."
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


def _next_minor_version(version: str) -> str:
    """The version after the minor version of ``version``, as a tuple: "(3, 14)" for
    "3.13.2". A file that does not parse on 3.13 but is meant for newer versions
    needs 3.14 or later."""
    try:
        major, minor = (int(part) for part in version.split(".")[:2])
    except ValueError:
        return "(3, 14)"
    return f"({major}, {minor + 1})"


def _unparsable(violation: UnparsableFileViolation) -> list[Line]:
    """The kind, the file and the parser's message, then the advice as the last line."""
    location = ""
    if violation.line is not None:
        location = f":{violation.line}"
        if violation.column is not None:
            location += f":{violation.column}"
    if violation.message.startswith("cannot read"):
        hint = "Make the file readable, or exclude it in .archignore."
    else:
        hint = (
            f"Python {violation.python_version} cannot parse this file. Run the tests with "
            "the Python version the project targets, fix the file, or exclude it in "
            ".archignore. If the file is meant for newer Python versions only, skip files "
            "that do not parse on the older versions: CheckOptions(allow_unparsable_files="
            f"sys.version_info < {_next_minor_version(violation.python_version)})."
        )
    return [
        _kind("Unparsable file: this rule cannot check it"),
        (
            ("path", display_path(violation.file_path)),
            ("muted", location),
            ("text", f"   {violation.message}"),
        ),
        (("text", hint),),
    ]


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


def _aggregate_header(kind: str, source: str, target: str) -> Line:
    """``Layer dependency violation: ui -> db``: the kind, then the layers or slices."""
    return _kind(f"{kind}: {source} -> {target}")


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

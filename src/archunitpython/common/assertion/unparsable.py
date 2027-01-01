"""Report the files a rule has to analyse but cannot, because they do not parse."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from archunitpython.common.assertion.violation import UnparsableFileViolation
from archunitpython.common.extraction.graph import Edge, ParseError
from archunitpython.common.fluentapi.checkable import CheckOptions


def reports_unparsable_files(options: CheckOptions | None) -> bool:
    """Return whether files that do not parse are reported, not skipped
    (``CheckOptions(allow_unparsable_files=True)`` skips them)."""
    return options is None or not options.allow_unparsable_files


def unparsable_file(file_path: str, error: ParseError) -> UnparsableFileViolation:
    """Return the violation for one file that could not be analysed."""
    return UnparsableFileViolation(
        file_path=file_path.replace("\\", "/"),
        message=error.message,
        line=error.line,
        column=error.column,
    )


def selected_unparsable_files(
    graph: Iterable[Edge], is_checked: Callable[[str], bool]
) -> list[UnparsableFileViolation]:
    """Return a violation for each file of the graph that did not parse and that the
    rule checks (``is_checked(path)``), also when the options skip such files: a
    skipped file is still part of the selection, so it is no empty test."""
    return [
        unparsable_file(edge.source, edge.parse_error)
        for edge in graph
        if edge.parse_error is not None and edge.source == edge.target and is_checked(edge.source)
    ]


def unparsable_files(
    graph: Iterable[Edge],
    is_checked: Callable[[str], bool],
    options: CheckOptions | None,
) -> list[UnparsableFileViolation]:
    """Return a violation for each file of the graph that did not parse and that the
    rule checks (``is_checked(path)``); none if the options skip such files."""
    if not reports_unparsable_files(options):
        return []
    return selected_unparsable_files(graph, is_checked)

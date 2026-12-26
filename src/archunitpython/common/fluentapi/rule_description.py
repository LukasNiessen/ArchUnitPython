"""Describe built-in rules in failure messages.

Internal: rule terminals define a private ``_describe()`` that returns a
:class:`RuleDescription`; the testing layer prints it above the violations as
the ``Rule:`` and ``Compiled:`` lines. Neither the sentence nor this module is
public API.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from archunitpython.common.types import Filter, Pattern

_QUALIFIERS = {
    "filename": "with name",
    "path": "in path",
    "path-no-filename": "in folder",
    "classname": "matching",
    "module": "matching",
}

_EXPECTATIONS = {
    "filename": "have name",
    "path": "be in path",
    "path-no-filename": "be in folder",
    "classname": "match",
    "module": "match",
}

_COMPARISONS = {
    "below": "below",
    "above": "above",
    "equal": "equal to",
    "below_equal": "at most",
    "above_equal": "at least",
}


@dataclass(frozen=True)
class RuleDescription:
    """What a failure message says about the rule that failed."""

    sentence: str
    """The rule as one sentence with its patterns as written."""
    compiled: tuple[tuple[str, str], ...] = ()
    """(pattern as written, regex it was compiled to) for each glob of the rule."""


def written_pattern(pattern: Filter | Pattern) -> str:
    """Return a pattern as the user wrote it: a quoted glob, or a regex in slashes."""
    if isinstance(pattern, Filter):
        pattern = pattern.source if pattern.source is not None else pattern.regexp
    if isinstance(pattern, str):
        return f"'{pattern}'"
    return f"/{pattern.pattern}/"


def written_patterns(patterns: Iterable[Filter | Pattern]) -> str:
    """Return several patterns as written, joined with ``and``."""
    return " and ".join(written_pattern(pattern) for pattern in patterns)


def describe_filter(filter_: Filter) -> str:
    """Return a filter as a phrase, e.g. ``in folder '**/ui/**'``."""
    return f"{_QUALIFIERS[filter_.options.target]} {written_pattern(filter_)}"


def describe_expectation(filter_: Filter) -> str:
    """Return what a file should match, as a phrase after "should", e.g. ``have name '*.py'``."""
    return f"{_EXPECTATIONS[filter_.options.target]} {written_pattern(filter_)}"


def describe_selection(noun: str, filters: Sequence[Filter]) -> str:
    """Return what a rule selects, e.g. ``files in folder '**/ui/**'``, or just ``files``."""
    if not filters:
        return noun
    return f"{noun} {' and '.join(describe_filter(filter_) for filter_ in filters)}"


def describe_threshold(comparison: str, threshold: float) -> str:
    """Return a threshold as a phrase, e.g. ``below 0.8`` or ``at most 20``."""
    return f"{_COMPARISONS.get(comparison, comparison)} {format_number(threshold)}"


def format_number(value: float) -> str:
    """Return a number with at most three decimals, and integers without any."""
    rounded = round(float(value), 3)
    return str(int(rounded)) if rounded.is_integer() else str(rounded)


def compiled_globs(filters: Iterable[Filter]) -> tuple[tuple[str, str], ...]:
    """Return the glob patterns among the filters with the regex each was compiled to.

    Patterns written as a regex and literal patterns without wildcards are left out.
    """
    return unique_compiled(
        (filter_.source, filter_.regexp.pattern)
        for filter_ in filters
        if isinstance(filter_.source, str) and re.search(r"[*?\[]", filter_.source)
    )


def unique_compiled(
    compiled: Iterable[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    """Return compiled patterns without duplicates, in order."""
    return tuple(dict.fromkeys(compiled))


def display_path(path: str) -> str:
    """Return a path relative to the working directory when it lies inside it."""
    normalized = path.replace("\\", "/")
    if not os.path.isabs(path):
        return normalized
    try:
        relative = os.path.relpath(path, os.getcwd())
    except ValueError:
        return normalized
    outside = relative == os.pardir or relative.startswith(os.pardir + os.sep)
    if relative == os.curdir or outside or os.path.isabs(relative):
        return normalized
    return relative.replace("\\", "/")

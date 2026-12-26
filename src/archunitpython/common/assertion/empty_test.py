"""Guard against rules that have nothing to check."""

from __future__ import annotations

from collections.abc import Sequence

from archunitpython.common.assertion.violation import EmptyTestViolation
from archunitpython.common.fluentapi.checkable import CheckOptions

FILE = "file"
"""Noun of an empty test whose selection matches no file."""

CLASS = "class"
"""Noun of an empty test whose selection matches no class."""

DEPENDENCY_BETWEEN_FILES = "dependency between files"
"""Noun of an empty test of a cycle rule: no selected file depends on another one."""

DEPENDENCY_TARGETS = "the dependencies this rule targets"
"""Role of the files a dependency rule's dependencies must (not) point to."""


def plural(noun: str) -> str:
    """Return the plural of a noun such as ``file`` or ``class``."""
    return f"{noun}es" if noun.endswith("s") else f"{noun}s"


def empty_selection(
    is_empty: bool,
    filters: Sequence[object],
    options: CheckOptions | None,
    *,
    noun: str = FILE,
    is_negated: bool = False,
    role: str | None = None,
) -> EmptyTestViolation | None:
    """Return a violation if a rule has nothing to check, unless empty tests are allowed.

    A rule with nothing to check always passes and so protects nothing, which is
    why it is a violation by default.

    Args:
        is_empty: Whether the rule has nothing to check.
        filters: The filters or patterns of the rule's selection.
        options: Check options; ``allow_empty_tests`` turns the guard off.
        noun: What the rule found none of, in singular: ``FILE``, ``CLASS`` or
            ``DEPENDENCY_BETWEEN_FILES``.
        is_negated: Whether the rule was negated.
        role: What the selection is for, e.g. ``DEPENDENCY_TARGETS``; None for the
            files (or classes) the rule checks.
    """
    if not is_empty or (options is not None and options.allow_empty_tests):
        return None
    return EmptyTestViolation(
        filters=list(filters),
        # The message of earlier versions, kept for code that reads it; the report
        # of format_violations() is worded from the noun and the filters instead.
        message="No files found matching the specified patterns",
        is_negated=is_negated,
        noun=noun,
        role=role,
    )

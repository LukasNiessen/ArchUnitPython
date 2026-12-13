"""Guard against rules whose selection is empty."""

from __future__ import annotations

from collections.abc import Sequence

from archunitpython.common.assertion.violation import EmptyTestViolation
from archunitpython.common.fluentapi.checkable import CheckOptions

FILE_WITH_A_CLASS = "file with a class"
"""Noun of a selection that counts only files that declare a class (distance metrics)."""


def plural(noun: str) -> str:
    """Return the plural of a selection noun (``file``, ``class`` or ``file with a class``)."""
    if noun == FILE_WITH_A_CLASS:
        return "files with classes"
    return f"{noun}es" if noun.endswith("s") else f"{noun}s"


def checked_nouns(noun: str) -> str:
    """Return what a rule with this selection checks, in plural: a file with a class is a file."""
    return "files" if noun == FILE_WITH_A_CLASS else plural(noun)


def empty_selection(
    is_empty: bool,
    filters: Sequence[object],
    options: CheckOptions | None,
    *,
    noun: str = "file",
    is_negated: bool = False,
) -> EmptyTestViolation | None:
    """Return a violation for an empty selection, unless empty tests are allowed.

    A rule that selects nothing always passes and so protects nothing, which is
    why an empty selection is a violation by default.

    Args:
        is_empty: Whether the selection matched nothing.
        filters: The filters or patterns of the selection.
        options: Check options; ``allow_empty_tests`` turns the guard off.
        noun: What the selection selects, in singular.
        is_negated: Whether the rule was negated.
    """
    if not is_empty or (options is not None and options.allow_empty_tests):
        return None
    if filters:
        message = f"No {plural(noun)} found matching the specified patterns"
    else:
        message = f"No {plural(noun)} found"
    return EmptyTestViolation(
        filters=list(filters),
        message=message,
        is_negated=is_negated,
        noun=noun,
    )

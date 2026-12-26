"""Base violation types for architecture rule checks."""

from __future__ import annotations

import platform
from dataclasses import dataclass, field
from typing import Any


class Violation:
    """Base class for all architecture violations."""

    pass


@dataclass
class EmptyTestViolation(Violation):
    """Violation raised when a rule has nothing to check.

    That is, when no file matches the specified filter patterns or, for a cycle
    rule, when no matching file depends on another one.

    Attributes:
        filters: The filters (or patterns) of the rule's selection.
        message: Short description of the empty test.
        is_negated: Whether the rule was negated.
        noun: What the rule found none of, in singular: ``"file"``, ``"class"``, or
            ``"dependency between files"`` for a cycle rule.
        role: What the selection is for in the rule, e.g. ``"the dependencies this
            rule targets"``; None for the default, the files (or classes) the rule
            checks.
    """

    filters: list[Any]
    message: str
    is_negated: bool = False
    noun: str = "file"
    role: str | None = None


@dataclass
class UnparsableFileViolation(Violation):
    """A file that a rule has to analyse but that does not parse or cannot be read.

    The rule cannot check such a file, so it reports the file instead of passing
    over it. Exclude the file in ``.archignore`` if it is not meant to be analysed.

    Attributes:
        file_path: The file.
        message: What went wrong, e.g. ``SyntaxError: invalid syntax``.
        line: 1-based line of the error, if known.
        column: 1-based column of the error, if known.
        python_version: The Python version that tried to parse the file.
    """

    file_path: str
    message: str
    line: int | None = None
    column: int | None = None
    python_version: str = field(default_factory=platform.python_version)

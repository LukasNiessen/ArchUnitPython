"""Base violation types for architecture rule checks."""

from __future__ import annotations

from dataclasses import dataclass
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
        noun: What the rule found none of, in singular: ``"file"``, or
            ``"dependency between files"`` for a cycle rule.
    """

    filters: list[Any]
    message: str
    is_negated: bool = False
    noun: str = "file"

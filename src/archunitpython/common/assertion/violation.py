"""Base violation types for architecture rule checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class Violation:
    """Base class for all architecture violations."""

    pass


@dataclass
class EmptyTestViolation(Violation):
    """Violation raised when a rule's selection matches nothing.

    Attributes:
        filters: The filters (or patterns) of the empty selection.
        message: Short description of the empty selection.
        is_negated: Whether the rule was negated.
        noun: What the selection selects, in singular (``"file"``, ``"class"`` or
            ``"file with a class"``).
    """

    filters: list[Any]
    message: str
    is_negated: bool = False
    noun: str = "file"

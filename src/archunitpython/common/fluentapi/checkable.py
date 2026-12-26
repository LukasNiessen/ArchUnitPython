"""Checkable protocol and CheckOptions for architecture rule execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

from archunitpython.common.assertion.violation import Violation
from archunitpython.common.logging.types import LoggingOptions


@dataclass(frozen=True, slots=True)
class CheckOptions:
    """Options for controlling rule check execution."""

    allow_empty_tests: bool = False
    logging: LoggingOptions | None = None
    clear_cache: bool = False
    ignore_type_checking_imports: bool = False
    extended_dependencies: bool = False
    """Also find dependencies that the default analysis does not: more forms of dynamic
    imports, attribute chains through imported packages (``app.db.query()`` after
    ``import app``), and ``from package import module`` as a dependency on the module
    rather than on the package's ``__init__.py``. Off by default, so that results stay
    as in earlier versions."""


T = TypeVar("T", bound="RuleRationaleMixin")


class RuleRationaleMixin:
    """Mixin for checkable rules that can carry a human-readable rationale."""

    _because_reason: str | None = None

    def because(self: T, reason: str) -> T:
        """Attach a rationale explaining why the rule exists.

        The rationale is printed as ``Because:`` when the rule fails.

        Args:
            reason: Why the rule exists. Surrounding whitespace is removed.

        Returns:
            The same rule, so the chain can continue.

        Raises:
            ValueError: If the reason is not a string or is empty after trimming.
        """
        if not isinstance(reason, str):
            raise ValueError(f"Rule rationale must be a string, got {type(reason).__name__}.")
        reason = reason.strip()
        if not reason:
            raise ValueError("Rule rationale must not be empty.")
        self._because_reason = reason
        return self

    @property
    def because_reason(self) -> str | None:
        """Return the rationale attached with because(), if any."""
        return self._because_reason


class Checkable(Protocol):
    """Protocol for any architecture rule that can be checked.

    All fluent API chains ultimately produce a Checkable whose check()
    method executes the rule and returns a list of violations (empty = pass).
    """

    def check(self, options: CheckOptions | None = None) -> list[Violation]: ...

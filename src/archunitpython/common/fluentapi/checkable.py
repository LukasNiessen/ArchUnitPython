"""Checkable protocol and CheckOptions for architecture rule execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

from archunitpython.common.assertion.violation import Violation
from archunitpython.common.logging.types import LoggingOptions


@dataclass(frozen=True)
class CheckOptions:
    """Options for controlling rule check execution."""

    allow_empty_tests: bool = False
    logging: LoggingOptions | None = None
    clear_cache: bool = False
    ignore_type_checking_imports: bool = False
    extended_dependencies: bool = False
    """Also find dependencies that the default analysis does not: more forms of dynamic
    imports, and attribute chains through imported packages (``app.db.query()`` after
    ``import app``). Off by default, since rules that pass without it can fail with
    it."""
    allow_unparsable_files: bool = False
    """Skip files that cannot be read or that the running Python cannot parse, as if
    they had no dependencies, instead of reporting each one as a violation. It skips
    every such file, also one with a real syntax error, so for files that need a
    newer Python, turn it on for the older versions only:
    ``CheckOptions(allow_unparsable_files=sys.version_info < (3, 14))``."""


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

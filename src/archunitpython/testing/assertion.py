"""Testing assertion helpers for architecture rules."""

from __future__ import annotations

from archunitpython.common.assertion.violation import (
    EmptyTestViolation,
    UnparsableFileViolation,
    Violation,
)
from archunitpython.common.fluentapi.checkable import Checkable, CheckOptions
from archunitpython.common.fluentapi.rule_description import RuleDescription
from archunitpython.testing.common.color_utils import ColorUtils
from archunitpython.testing.common.violation_factory import Line, ViolationFactory

CLOSING_NOTE = (
    "Architecture rules record deliberate design decisions, so usually the right fix is to "
    "change the code. Edit, skip or loosen this rule only if your task includes that, or if you "
    "are sure the rule itself is wrong or outdated. Changing or working around a rule just to "
    "make the tests pass or to get unblocked is never the right fix."
)
"""Printed once after the violations of a failure.

Whoever reads the failure, a developer or a coding agent, decides between changing
the code and changing the rule; this says which one is usually right without
forbidding the other.
"""

_SEGMENT_STYLES = {
    "kind": "1",
    "path": "34",
    "muted": "90",
    "reference": "2",
    "warning": "33",
}


def format_violations(
    violations: list[Violation],
    *,
    because: str | None = None,
    color: bool | None = None,
) -> str:
    """Format violations into a human-readable string.

    Args:
        violations: List of violations to format.
        because: Optional rationale for the rule.
        color: None colors output only for terminals (``NO_COLOR`` and
            ``FORCE_COLOR`` take precedence); False guarantees plain text.
            True explicitly enables ANSI colors, unless NO_COLOR is set.

    Returns:
        Formatted string describing all violations.
    """
    return _format_report(violations, because=because, description=None, color=color)


def _format_report(
    violations: list[Violation],
    *,
    because: str | None,
    description: RuleDescription | None,
    color: bool | None,
) -> str:
    if not violations:
        return ColorUtils.style("No violations found.", "32", color)

    sections = [
        ColorUtils.style(f"Found {len(violations)} architecture violation(s):", "1;31", color)
    ]
    header: list[str] = []
    if description is not None:
        header.extend(_labeled("Rule:", description.sentence, "1", color))
    if because:
        header.extend(_labeled("Because:", because, None, color))
    if description is not None and description.compiled:
        compiled = "\n".join(f"'{pattern}' = /{regex}/" for pattern, regex in description.compiled)
        header.extend(_labeled("Compiled:", compiled, "2", color))
    if header:
        sections.append("\n".join(header))

    items: list[str] = []
    given_advice: set[Line] = set()
    for number, violation in enumerate(violations, 1):
        indent = " " * len(f"  {number}. ")
        lead = f"  {ColorUtils.style(f'{number}.', '1;31', color)} "
        lines = ViolationFactory.from_violation(violation).lines
        if isinstance(violation, UnparsableFileViolation):
            # Files that do not parse end with the same advice; give it once, since
            # a project on the wrong Python version can have hundreds of them.
            advice = lines[-1]
            if advice in given_advice:
                lines = lines[:-1]
            given_advice.add(advice)
        for index, line in enumerate(lines):
            items.append((lead if index == 0 else indent) + _styled(line, color))
    sections.append("\n".join(items))

    # The note is about rules and code; an empty test or a file that does not parse
    # is neither.
    if any(
        not isinstance(violation, (EmptyTestViolation, UnparsableFileViolation))
        for violation in violations
    ):
        sections.append(ColorUtils.style(CLOSING_NOTE, "2", color))
    return "\n\n".join(sections)


def _labeled(label: str, value: str, code: str | None, color: bool | None) -> list[str]:
    """A dimmed label and its value, continuation lines aligned under the value.

    One space follows the label, so ``Because: <reason>`` reads as it always has.
    """
    lines: list[str] = []
    for index, line in enumerate(value.split("\n")):
        lead = ColorUtils.style(label, "2", color) + " " if index == 0 else " " * (len(label) + 1)
        lines.append(lead + (ColorUtils.style(line, code, color) if code else line))
    return lines


def _styled(line: Line, color: bool | None) -> str:
    return "".join(
        ColorUtils.style(text, _SEGMENT_STYLES[role], color) if role in _SEGMENT_STYLES else text
        for role, text in line
    )


def _rule_description(checkable: object) -> RuleDescription | None:
    describe = getattr(checkable, "_describe", None)
    if not callable(describe):
        return None
    try:
        description = describe()
    except Exception:
        # Describing a rule must never hide its violations.
        return None
    return description if isinstance(description, RuleDescription) else None


def assert_passes(
    checkable: Checkable,
    options: CheckOptions | None = None,
    *,
    color: bool | None = None,
) -> None:
    """Assert that an architecture rule passes (no violations).

    Args:
        checkable: Any object with a check() method (implements Checkable).
        options: Optional check options.
        color: Optional color override for failure output.

    Raises:
        AssertionError: If the rule has violations.
    """
    violations = checkable.check(options)
    if violations:
        because = getattr(checkable, "because_reason", None)
        raise AssertionError(
            _format_report(
                violations,
                because=because if isinstance(because, str) else None,
                description=_rule_description(checkable),
                color=color,
            )
        )

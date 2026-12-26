"""Load common architecture rules from a JSON configuration file."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from archunitpython.common.assertion.violation import Violation
from archunitpython.common.error.errors import UserError
from archunitpython.common.fluentapi.checkable import (
    Checkable,
    CheckOptions,
    RuleRationaleMixin,
)
from archunitpython.common.fluentapi.rule_description import RuleDescription
from archunitpython.files.fluentapi.files import (
    CycleFreeFileCondition,
    DependOnExternalModuleCondition,
    DependOnFileCondition,
    project_files,
)


@dataclass(frozen=True)
class ConfiguredRule:
    """A named rule loaded from a configuration file."""

    name: str
    rule: Checkable

    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        """Run the configured rule."""
        return self.rule.check(options)

    def because(self, reason: str) -> ConfiguredRule:
        """Return a copy of this rule with a rationale, printed as ``Because:`` on failure.

        Args:
            reason: Why the rule exists. Surrounding whitespace is removed.

        Returns:
            A new configured rule; this one is unchanged.

        Raises:
            ValueError: If the reason is not a string or is empty after trimming.
            TypeError: If the wrapped rule cannot carry a rationale.
        """
        if not isinstance(self.rule, RuleRationaleMixin):
            raise TypeError(f"{type(self.rule).__name__} cannot carry a rationale.")
        return replace(self, rule=copy.copy(self.rule).because(reason))

    @property
    def because_reason(self) -> str | None:
        """Return the rationale of the wrapped rule, if any."""
        reason = getattr(self.rule, "because_reason", None)
        return reason if isinstance(reason, str) else None

    def _describe(self) -> RuleDescription | None:
        describe = getattr(self.rule, "_describe", None)
        description = describe() if callable(describe) else None
        return description if isinstance(description, RuleDescription) else None


def rules_from_config(config_path: str) -> list[ConfiguredRule]:
    """Load common architecture rules from a JSON config file.

    The fluent Python API remains the primary interface. Config files provide a
    lightweight way to share straightforward rules across projects or teams.
    """
    path = Path(config_path)
    try:
        raw_config = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise UserError(f"Could not read config file: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise UserError(f"Invalid JSON config file: {config_path}") from exc

    if not isinstance(raw_config, dict):
        raise UserError("Architecture config must be a JSON object.")

    project_paths = _project_paths(raw_config)
    rules = raw_config.get("rules")
    if not isinstance(rules, list):
        raise UserError("Architecture config must define a 'rules' list.")

    base_dir = str(path.parent if path.parent != Path("") else Path.cwd())
    resolved = [_resolve_project_path(base_dir, project_path) for project_path in project_paths]
    resolved_project_path: str | list[str] = resolved[0] if len(resolved) == 1 else resolved

    return [_build_rule(resolved_project_path, item, index) for index, item in enumerate(rules, 1)]


def _project_paths(raw_config: dict[str, Any]) -> list[str]:
    """Return the configured project roots: one string, or a list of source roots."""
    value = raw_config.get("project_path")
    if isinstance(value, list):
        if not value or not all(isinstance(item, str) and item.strip() for item in value):
            raise UserError("'project_path' must be a string or a non-empty list of strings.")
        return value
    return [_optional_string(raw_config, "project_path") or os.getcwd()]


def _build_rule(project_path: str | list[str], item: Any, index: int) -> ConfiguredRule:
    if not isinstance(item, dict):
        raise UserError(f"Rule #{index} must be a JSON object.")

    rule_type = _required_string(item, "type", index)
    name = _optional_string(item, "name") or f"{rule_type} rule #{index}"
    because = item.get("because")
    rule: CycleFreeFileCondition | DependOnFileCondition | DependOnExternalModuleCondition
    if rule_type == "no_cycles":
        subject = _optional_string(item, "subject")
        builder = project_files(project_path)
        if subject is not None:
            rule = builder.in_path(subject).should().have_no_cycles()
        else:
            rule = builder.should().have_no_cycles()
    elif rule_type == "forbidden_dependency":
        source = _required_string(item, "source", index)
        target = _required_string(item, "target", index)
        rule = (
            project_files(project_path)
            .in_path(source)
            .should_not()
            .depend_on_files()
            .in_path(target)
        )
    elif rule_type == "forbidden_external_dependency":
        source = _required_string(item, "source", index)
        module = _required_string(item, "module", index)
        rule = (
            project_files(project_path)
            .in_path(source)
            .should_not()
            .depend_on_external_modules()
            .matching(module)
        )
    else:
        raise UserError(
            f"Unsupported rule type '{rule_type}'. Supported types: "
            "no_cycles, forbidden_dependency, forbidden_external_dependency."
        )

    # Other keys are ignored, as "because" was before it had a meaning, so a value
    # that is not a usable reason is ignored too rather than rejected.
    if isinstance(because, str) and because.strip():
        rule = rule.because(because)
    return ConfiguredRule(name=name, rule=rule)


def _resolve_project_path(base_dir: str, project_path: str) -> str:
    if os.path.isabs(project_path):
        return project_path
    return os.path.abspath(os.path.join(base_dir, project_path))


def _required_string(rule: dict[str, Any], key: str, index: int) -> str:
    value = rule.get(key)
    if not isinstance(value, str) or not value.strip():
        raise UserError(f"Rule #{index} must define a non-empty string '{key}'.")
    return value


def _optional_string(rule: dict[str, Any], key: str) -> str | None:
    value = rule.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise UserError(f"Config value '{key}' must be a non-empty string.")
    return value

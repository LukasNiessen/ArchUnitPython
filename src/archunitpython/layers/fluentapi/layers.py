"""Fluent API builder chain for layer-level architecture rules."""

from __future__ import annotations

import difflib

from archunitpython.common.assertion.empty_test import empty_selection
from archunitpython.common.assertion.unparsable import unparsable_files
from archunitpython.common.assertion.violation import Violation
from archunitpython.common.error.errors import UserError
from archunitpython.common.extraction.extract_graph import analysed_files, extract_graph
from archunitpython.common.fluentapi.checkable import CheckOptions, RuleRationaleMixin
from archunitpython.common.fluentapi.inspection import inspect_check
from archunitpython.common.fluentapi.rule_description import (
    RuleDescription,
    compiled_globs,
    describe_filter,
)
from archunitpython.common.pattern_matching import matches_any_pattern, matches_pattern
from archunitpython.common.projection.edge_projections import per_internal_edge
from archunitpython.common.projection.project_edges import project_edges
from archunitpython.common.regex_factory import RegexFactory
from archunitpython.common.types import Filter, Pattern, ProjectPath
from archunitpython.layers.assertion.layer_dependencies import (
    LayerDefinition,
    gather_layer_dependency_violations,
)


def project_layers(project_path: ProjectPath = None) -> "LayeredArchitecture":
    """Entry point for layer-level architecture rules.

    Args:
        project_path: Root directory of the project to analyze, or a list of
            source roots to analyze as one project.
    """
    return LayeredArchitecture(project_path)


layers = project_layers


class LayeredArchitecture(RuleRationaleMixin):
    """Builder and checkable for named layer dependency policies."""

    def __init__(self, project_path: ProjectPath = None) -> None:
        self._project_path = project_path
        self._layers: dict[str, list[Filter]] = {}
        self._allowed_dependencies: dict[str, set[str]] = {}
        self._forbidden_dependencies: dict[str, set[str]] = {}

    def layer(self, name: str) -> "LayerDefinitionBuilder":
        """Start defining a named layer."""
        self._layers.setdefault(name, [])
        return LayerDefinitionBuilder(self, name)

    def where_layer(self, name: str) -> "LayerDependencyRuleBuilder":
        """Start defining dependency rules for a named layer."""
        self._layers.setdefault(name, [])
        return LayerDependencyRuleBuilder(self, name)

    def _describe(self) -> RuleDescription:
        mentioned: set[str] = set()

        def mention(name: str) -> str:
            if name in mentioned:
                return f"layer '{name}'"
            mentioned.add(name)
            filters = self._layers.get(name, [])
            if not filters:
                # A layer without patterns has no files, so its policies check nothing.
                return f"layer '{name}' (not defined)"
            return f"layer '{name}' ({' or '.join(describe_filter(f) for f in filters)})"

        policies: list[str] = []
        for name in self._layer_names():
            if name in self._allowed_dependencies:
                targets = sorted(self._allowed_dependencies[name])
                subject = mention(name)
                allowed = " and ".join(mention(target) for target in targets)
                policies.append(
                    f"{subject} may only depend on {allowed}"
                    if targets
                    else f"{subject} may not depend on any other layer"
                )
            forbidden = sorted(self._forbidden_dependencies.get(name, ()))
            if forbidden:
                subject = mention(name)
                targets_text = " or ".join(mention(target) for target in forbidden)
                policies.append(f"{subject} may not depend on {targets_text}")
        sentence = "; ".join(policies) or ", ".join(mention(name) for name in self._layer_names())
        return RuleDescription(
            sentence,
            compiled_globs(f for name in self._layer_names() for f in self._layers.get(name, [])),
        )

    def _layer_names(self) -> list[str]:
        """Return defined and referenced layers, in the order they first appear."""
        names = dict.fromkeys(self._layers)
        for policies in (self._allowed_dependencies, self._forbidden_dependencies):
            for targets in policies.values():
                names.update(dict.fromkeys(sorted(targets)))
        return list(names)

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        self._fail_on_undefined_layers()
        graph = extract_graph(self._project_path, options=options)
        edges = project_edges(graph, per_internal_edge())
        layer_definitions = [
            LayerDefinition(name=name, filters=tuple(filters))
            for name, filters in self._layers.items()
            if filters
        ]
        layer_filters = [f for definition in layer_definitions for f in definition.filters]

        # A pattern that matches no file, usually a typo, leaves its layer without
        # the files it was meant to have, and the rules on that layer check nothing.
        files = analysed_files(self._project_path, options=options)
        empty = [
            violation
            for definition in layer_definitions
            for filter_ in definition.filters
            if (
                violation := empty_selection(
                    not any(matches_pattern(f, filter_) for f in files),
                    [filter_],
                    options,
                    role=f"the files of layer '{definition.name}'",
                )
            )
            is not None
        ]

        return [
            *unparsable_files(
                graph, lambda path: matches_any_pattern(path, layer_filters), options
            ),
            *empty,
            *gather_layer_dependency_violations(
                edges,
                layer_definitions,
                self._allowed_dependencies,
                self._forbidden_dependencies,
            ),
        ]

    def _fail_on_undefined_layers(self) -> None:
        """Raise for layers that rules use but no ``.layer(...).defined_by...`` defines."""
        undefined = [name for name in self._layer_names() if not self._layers.get(name)]
        if not undefined:
            return
        defined = [name for name, filters in self._layers.items() if filters]
        details = []
        for name in undefined:
            close = difflib.get_close_matches(name, defined, n=1)
            details.append(f"'{name}'" + (f" (did you mean '{close[0]}'?)" if close else ""))
        raise UserError(
            f"{'Layer' if len(undefined) == 1 else 'Layers'} {', '.join(details)} "
            f"{'is' if len(undefined) == 1 else 'are'} used in this rule but not defined. "
            "Define each layer with .layer(name).defined_by(...) or "
            ".defined_by_folder(...)."
        )

    def _add_layer_filter(self, name: str, filter_: Filter) -> None:
        self._layers.setdefault(name, []).append(filter_)

    def _allow_only(self, source_layer: str, target_layers: tuple[str, ...]) -> None:
        self._allowed_dependencies[source_layer] = set(target_layers)

    def _forbid(self, source_layer: str, target_layers: tuple[str, ...]) -> None:
        self._forbidden_dependencies.setdefault(source_layer, set()).update(target_layers)


class LayerDefinitionBuilder:
    """Configure the file patterns that make up one layer."""

    def __init__(self, architecture: LayeredArchitecture, layer_name: str) -> None:
        self._architecture = architecture
        self._layer_name = layer_name

    def defined_by(self, path: Pattern) -> LayeredArchitecture:
        """Define this layer by a full path pattern."""
        self._architecture._add_layer_filter(
            self._layer_name,
            RegexFactory.path_matcher(path),
        )
        return self._architecture

    def defined_by_folder(self, folder: Pattern) -> LayeredArchitecture:
        """Define this layer by a folder pattern."""
        self._architecture._add_layer_filter(
            self._layer_name,
            RegexFactory.folder_matcher(folder),
        )
        return self._architecture


class LayerDependencyRuleBuilder:
    """Configure allowed or forbidden dependencies for one layer."""

    def __init__(self, architecture: LayeredArchitecture, layer_name: str) -> None:
        self._architecture = architecture
        self._layer_name = layer_name

    def may_only_depend_on_layers(
        self,
        *layer_names: str,
    ) -> LayeredArchitecture:
        """Allow this layer to depend only on the listed other layers."""
        self._architecture._allow_only(self._layer_name, layer_names)
        return self._architecture

    def may_not_depend_on_layers(
        self,
        *layer_names: str,
    ) -> LayeredArchitecture:
        """Forbid this layer from depending on the listed other layers."""
        self._architecture._forbid(self._layer_name, layer_names)
        return self._architecture

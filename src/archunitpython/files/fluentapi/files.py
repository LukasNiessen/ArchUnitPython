"""Fluent API builder chain for file-level architecture rules.

Usage:
    project_files('src/')
        .in_folder('**/services/**')
        .should()
        .have_no_cycles()
        .check()
"""

from __future__ import annotations

from archunitpython.common.assertion.empty_test import (
    DEPENDENCY_BETWEEN_FILES,
    DEPENDENCY_TARGETS,
    FILE,
    empty_selection,
)
from archunitpython.common.assertion.unparsable import (
    reports_unparsable_files,
    selected_unparsable_files,
    unparsable_files,
)
from archunitpython.common.assertion.violation import Violation
from archunitpython.common.extraction.extract_graph import (
    analysed_files,
    extract_graph,
    extract_graph_for_sources,
)
from archunitpython.common.extraction.graph import Graph
from archunitpython.common.fluentapi.checkable import CheckOptions, RuleRationaleMixin
from archunitpython.common.fluentapi.inspection import inspect_check
from archunitpython.common.fluentapi.rule_description import (
    RuleDescription,
    compiled_globs,
    describe_expectation,
    describe_selection,
    written_pattern,
)
from archunitpython.common.pattern_matching import matches_all_patterns
from archunitpython.common.projection.edge_projections import (
    per_external_edge,
    per_internal_edge,
)
from archunitpython.common.projection.project_cycles import project_shortest_cycles
from archunitpython.common.projection.project_edges import project_edges
from archunitpython.common.projection.project_nodes import project_to_nodes
from archunitpython.common.projection.types import ProjectedNode
from archunitpython.common.regex_factory import RegexFactory
from archunitpython.common.types import Filter, Pattern, ProjectPath
from archunitpython.files.assertion.custom_file_logic import (
    CustomFileCondition,
    gather_custom_file_violations,
)
from archunitpython.files.assertion.cycle_free import gather_cycle_violations
from archunitpython.files.assertion.depend_on_external_modules import (
    gather_depend_on_external_module_violations,
)
from archunitpython.files.assertion.depend_on_files import gather_depend_on_file_violations
from archunitpython.files.assertion.matching_files import gather_regex_matching_violations
from archunitpython.files.assertion.transitive_dependencies import (
    gather_transitive_dependency_violations,
)


def project_files(project_path: ProjectPath = None) -> "FileConditionBuilder":
    """Entry point for file-level architecture rules.

    Args:
        project_path: Root directory of the project to analyze, or a list of
            source roots (``["src", "libs/common/src"]``) to analyze as one
            project. Defaults to current working directory.
    """
    return FileConditionBuilder(project_path)


# Alias
files = project_files


class FileConditionBuilder:
    """Initial builder for file rules - select files to apply rules to."""

    def __init__(self, project_path: ProjectPath = None) -> None:
        self._project_path = project_path
        self._filters: list[Filter] = []

    def with_name(self, name: Pattern) -> "FilesShouldCondition":
        """Filter files by filename pattern."""
        self._filters.append(RegexFactory.filename_matcher(name))
        return FilesShouldCondition(self._project_path, list(self._filters))

    def in_folder(self, folder: Pattern) -> "FilesShouldCondition":
        """Filter files by folder pattern."""
        self._filters.append(RegexFactory.folder_matcher(folder))
        return FilesShouldCondition(self._project_path, list(self._filters))

    def in_path(self, path: Pattern) -> "FilesShouldCondition":
        """Filter files by full path pattern."""
        self._filters.append(RegexFactory.path_matcher(path))
        return FilesShouldCondition(self._project_path, list(self._filters))

    def should(self) -> "PositiveMatchPatternFileConditionBuilder":
        """Begin positive assertion (files SHOULD ...)."""
        return PositiveMatchPatternFileConditionBuilder(self._project_path, list(self._filters))

    def should_not(self) -> "NegatedMatchPatternFileConditionBuilder":
        """Begin negative assertion (files SHOULD NOT ...)."""
        return NegatedMatchPatternFileConditionBuilder(self._project_path, list(self._filters))


class FilesShouldCondition:
    """Intermediate builder that allows adding more filters or moving to assertions."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def with_name(self, name: Pattern) -> "FilesShouldCondition":
        """Add a filename pattern filter."""
        self._filters.append(RegexFactory.filename_matcher(name))
        return self

    def in_folder(self, folder: Pattern) -> "FilesShouldCondition":
        """Add a folder pattern filter."""
        self._filters.append(RegexFactory.folder_matcher(folder))
        return self

    def in_path(self, path: Pattern) -> "FilesShouldCondition":
        """Add a full path pattern filter."""
        self._filters.append(RegexFactory.path_matcher(path))
        return self

    def should(self) -> "PositiveMatchPatternFileConditionBuilder":
        """Begin positive assertion (files SHOULD ...)."""
        return PositiveMatchPatternFileConditionBuilder(self._project_path, list(self._filters))

    def should_not(self) -> "NegatedMatchPatternFileConditionBuilder":
        """Begin negative assertion (files SHOULD NOT ...)."""
        return NegatedMatchPatternFileConditionBuilder(self._project_path, list(self._filters))


class PositiveMatchPatternFileConditionBuilder:
    """Positive assertion builder - files SHOULD have certain properties."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def have_no_cycles(self) -> "CycleFreeFileCondition":
        """Assert that files have no circular dependencies."""
        return CycleFreeFileCondition(self._project_path, self._filters)

    def depend_on_files(self) -> "DependOnFileConditionBuilder":
        """Begin dependency assertion - files SHOULD depend on ..."""
        return DependOnFileConditionBuilder(self._project_path, self._filters, is_negated=False)

    def depend_on_external_modules(
        self,
    ) -> "DependOnExternalModuleConditionBuilder":
        """Begin external dependency assertion for module names."""
        return DependOnExternalModuleConditionBuilder(
            self._project_path, self._filters, is_negated=False
        )

    def be_in_folder(self, folder: Pattern) -> "MatchPatternFileCondition":
        """Assert that files are in a certain folder."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.folder_matcher(folder)],
            is_negated=False,
        )

    def have_name(self, name: Pattern) -> "MatchPatternFileCondition":
        """Assert that files match a name pattern."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.filename_matcher(name)],
            is_negated=False,
        )

    def be_in_path(self, path: Pattern) -> "MatchPatternFileCondition":
        """Assert that files match a path pattern."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.path_matcher(path)],
            is_negated=False,
        )

    def adhere_to(
        self, condition: CustomFileCondition, message: str
    ) -> "CustomFileCheckableCondition":
        """Assert that files satisfy a custom condition."""
        return CustomFileCheckableCondition(
            self._project_path, self._filters, condition, message, is_negated=False
        )


class NegatedMatchPatternFileConditionBuilder:
    """Negative assertion builder - files SHOULD NOT have certain properties."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def depend_on_files(self) -> "DependOnFileConditionBuilder":
        """Begin dependency assertion - files SHOULD NOT depend on ..."""
        return DependOnFileConditionBuilder(self._project_path, self._filters, is_negated=True)

    def transitively_depend_on_files(self) -> "TransitiveDependOnFileConditionBuilder":
        """Begin a transitive dependency assertion - files SHOULD NOT reach ...

        A file reaches another one when it depends on it directly or through other
        files. A violation shows the shortest chain of imports, one line per import.
        """
        return TransitiveDependOnFileConditionBuilder(self._project_path, self._filters)

    def depend_on_external_modules(
        self,
    ) -> "DependOnExternalModuleConditionBuilder":
        """Begin negative external dependency assertion for module names."""
        return DependOnExternalModuleConditionBuilder(
            self._project_path, self._filters, is_negated=True
        )

    def be_in_folder(self, folder: Pattern) -> "MatchPatternFileCondition":
        """Assert that files are NOT in a certain folder."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.folder_matcher(folder)],
            is_negated=True,
        )

    def have_name(self, name: Pattern) -> "MatchPatternFileCondition":
        """Assert that files do NOT match a name pattern."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.filename_matcher(name)],
            is_negated=True,
        )

    def be_in_path(self, path: Pattern) -> "MatchPatternFileCondition":
        """Assert that files do NOT match a path pattern."""
        return MatchPatternFileCondition(
            self._project_path,
            self._filters,
            [RegexFactory.path_matcher(path)],
            is_negated=True,
        )

    def adhere_to(
        self, condition: CustomFileCondition, message: str
    ) -> "CustomFileCheckableCondition":
        """Assert that files do NOT satisfy a custom condition."""
        return CustomFileCheckableCondition(
            self._project_path, self._filters, condition, message, is_negated=True
        )


class DependOnFileConditionBuilder:
    """Configure dependency target patterns."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter], is_negated: bool) -> None:
        self._project_path = project_path
        self._filters = filters
        self._is_negated = is_negated
        self._object_filters: list[Filter] = []

    def with_name(self, name: Pattern) -> "DependOnFileCondition":
        """Target files matching a name pattern."""
        self._object_filters.append(RegexFactory.filename_matcher(name))
        return DependOnFileCondition(
            self._project_path,
            self._filters,
            list(self._object_filters),
            self._is_negated,
        )

    def in_folder(self, folder: Pattern) -> "DependOnFileCondition":
        """Target files in a folder pattern."""
        self._object_filters.append(RegexFactory.folder_matcher(folder))
        return DependOnFileCondition(
            self._project_path,
            self._filters,
            list(self._object_filters),
            self._is_negated,
        )

    def in_path(self, path: Pattern) -> "DependOnFileCondition":
        """Target files matching a path pattern."""
        self._object_filters.append(RegexFactory.path_matcher(path))
        return DependOnFileCondition(
            self._project_path,
            self._filters,
            list(self._object_filters),
            self._is_negated,
        )


class TransitiveDependOnFileConditionBuilder:
    """Configure the files that files must not reach, directly or through other files."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def with_name(self, name: Pattern) -> "TransitiveDependOnFileCondition":
        """Target files matching a name pattern."""
        return TransitiveDependOnFileCondition(
            self._project_path, self._filters, [RegexFactory.filename_matcher(name)]
        )

    def in_folder(self, folder: Pattern) -> "TransitiveDependOnFileCondition":
        """Target files in a folder pattern."""
        return TransitiveDependOnFileCondition(
            self._project_path, self._filters, [RegexFactory.folder_matcher(folder)]
        )

    def in_path(self, path: Pattern) -> "TransitiveDependOnFileCondition":
        """Target files matching a path pattern."""
        return TransitiveDependOnFileCondition(
            self._project_path, self._filters, [RegexFactory.path_matcher(path)]
        )


class DependOnExternalModuleConditionBuilder:
    """Configure external module dependency target patterns."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter], is_negated: bool) -> None:
        self._project_path = project_path
        self._filters = filters
        self._is_negated = is_negated
        self._module_filters: list[Filter] = []

    def matching(self, module_name: Pattern) -> "DependOnExternalModuleCondition":
        """Target external modules by dotted module name pattern.

        A glob matches whole module names and their submodules: ``requests``
        matches ``requests`` and ``requests.adapters``, not ``grequests``; ``*``
        stays within one dotted segment. A compiled regex is searched in the module
        name. Multiple calls are combined with OR semantics.
        """
        self._module_filters.append(RegexFactory.module_matcher(module_name))
        return DependOnExternalModuleCondition(
            self._project_path,
            self._filters,
            list(self._module_filters),
            self._is_negated,
        )


def _get_filtered_nodes(
    project_path: ProjectPath,
    filters: list[Filter],
    options: CheckOptions | None,
) -> list[ProjectedNode]:
    """Extract graph and get nodes matching filters."""
    graph = extract_graph(project_path, options=options)
    nodes = project_to_nodes(graph)
    if not filters:
        return nodes
    return [n for n in nodes if matches_all_patterns(n.label, filters)]


def _selected_files(graph: Graph, filters: list[Filter]) -> list[str]:
    """Return the analysed files (each has a self-edge) that match all filters."""
    return [
        edge.source
        for edge in graph
        if edge.source == edge.target and matches_all_patterns(edge.source, filters)
    ]


class CycleFreeFileCondition(RuleRationaleMixin):
    """Checkable that verifies no cycles exist among filtered files."""

    def __init__(self, project_path: ProjectPath, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def _describe(self) -> RuleDescription:
        return RuleDescription(
            f"{describe_selection('files', self._filters)} should have no cycles",
            compiled_globs(self._filters),
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        graph = extract_graph(self._project_path, options=options)
        selected_unparsable = selected_unparsable_files(
            graph, lambda path: matches_all_patterns(path, self._filters)
        )
        unparsable: list[Violation] = (
            list(selected_unparsable) if reports_unparsable_files(options) else []
        )
        edges = project_edges(graph, per_internal_edge())

        # Filter edges to only those involving our filtered files
        if self._filters:
            edges = [
                e
                for e in edges
                if matches_all_patterns(e.source_label, self._filters)
                and matches_all_patterns(e.target_label, self._filters)
            ]

        # Nothing to check if no matching file depends on another one; say which
        # it is: no file matches, or the files that match do not depend on each other.
        # The dependencies of a file that does not parse are unknown, also when the
        # options skip it: no empty test then.
        if not edges and not selected_unparsable:
            noun = DEPENDENCY_BETWEEN_FILES if _selected_files(graph, self._filters) else FILE
            empty = empty_selection(True, self._filters, options, noun=noun)
            if empty is not None:
                return [empty]

        # One violation per distinct shortest cycle through a file. Every simple cycle
        # could mean thousands of overlapping cycles (and a search that does not end)
        # for a few package imports; these still show every file that is on a cycle.
        cycles = project_shortest_cycles(edges)
        return [*unparsable, *gather_cycle_violations(cycles)]


class DependOnFileCondition(RuleRationaleMixin):
    """Checkable that verifies file dependency rules."""

    def __init__(
        self,
        project_path: ProjectPath,
        subject_filters: list[Filter],
        object_filters: list[Filter],
        is_negated: bool,
    ) -> None:
        self._project_path = project_path
        self._subject_filters = subject_filters
        self._object_filters = object_filters
        self._is_negated = is_negated

    def _describe(self) -> RuleDescription:
        verb = "should not depend on" if self._is_negated else "should only depend on"
        subjects = describe_selection("files", self._subject_filters)
        objects = describe_selection("files", self._object_filters)
        return RuleDescription(
            f"{subjects} {verb} {objects}",
            compiled_globs([*self._subject_filters, *self._object_filters]),
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        graph = extract_graph_for_sources(
            self._project_path, self._subject_filters, options=options
        )
        unparsable = unparsable_files(
            graph, lambda path: matches_all_patterns(path, self._subject_filters), options
        )
        # A typo in either selection would make the rule check nothing.
        files = analysed_files(self._project_path, options=options)
        empty = [
            violation
            for violation in (
                empty_selection(
                    not any(matches_all_patterns(f, self._subject_filters) for f in files),
                    self._subject_filters,
                    options,
                    is_negated=self._is_negated,
                ),
                empty_selection(
                    not any(matches_all_patterns(f, self._object_filters) for f in files),
                    self._object_filters,
                    options,
                    is_negated=self._is_negated,
                    role=DEPENDENCY_TARGETS,
                ),
            )
            if violation is not None
        ]
        if empty:
            return [*unparsable, *empty]

        edges = project_edges(graph, per_internal_edge())
        return [
            *unparsable,
            *gather_depend_on_file_violations(
                edges,
                self._subject_filters,
                self._object_filters,
                self._is_negated,
            ),
        ]


class TransitiveDependOnFileCondition(RuleRationaleMixin):
    """Checkable that verifies files do not reach others, directly or through other files."""

    def __init__(
        self,
        project_path: ProjectPath,
        subject_filters: list[Filter],
        object_filters: list[Filter],
    ) -> None:
        self._project_path = project_path
        self._subject_filters = subject_filters
        self._object_filters = object_filters

    def _describe(self) -> RuleDescription:
        subjects = describe_selection("files", self._subject_filters)
        objects = describe_selection("files", self._object_filters)
        return RuleDescription(
            f"{subjects} should not transitively depend on {objects}",
            compiled_globs([*self._subject_filters, *self._object_filters]),
        )

    def _is_subject(self, path: str) -> bool:
        return matches_all_patterns(path, self._subject_filters)

    def _is_object(self, path: str) -> bool:
        return matches_all_patterns(path, self._object_filters)

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        graph = extract_graph(self._project_path, options=options)
        files = [edge.source for edge in graph if edge.source == edge.target]
        subjects = [path for path in files if self._is_subject(path)]
        unknown_files = frozenset(
            edge.source
            for edge in graph
            if edge.parse_error is not None and edge.source == edge.target
        )
        # A typo in either selection would make the rule check nothing.
        empty = [
            violation
            for violation in (
                empty_selection(not subjects, self._subject_filters, options, is_negated=True),
                empty_selection(
                    not any(self._is_object(path) for path in files),
                    self._object_filters,
                    options,
                    is_negated=True,
                    role=DEPENDENCY_TARGETS,
                ),
            )
            if violation is not None
        ]
        if empty:
            unparsable = unparsable_files(
                graph, lambda path: path in unknown_files and self._is_subject(path), options
            )
            return [*unparsable, *empty]

        search = gather_transitive_dependency_violations(
            project_edges(graph, per_internal_edge()),
            subjects,
            self._is_subject,
            self._is_object,
            unknown_files,
        )
        # A file on the way whose dependencies are unknown could hide a chain.
        unparsable = unparsable_files(graph, lambda path: path in search.unknown_files, options)
        return [*unparsable, *search.violations]


class DependOnExternalModuleCondition(RuleRationaleMixin):
    """Checkable that verifies external module dependency rules."""

    def __init__(
        self,
        project_path: ProjectPath,
        subject_filters: list[Filter],
        module_filters: list[Filter],
        is_negated: bool,
    ) -> None:
        self._project_path = project_path
        self._subject_filters = subject_filters
        self._module_filters = module_filters
        self._is_negated = is_negated
        self._standard_library = False

    def matching(self, module_name: Pattern) -> "DependOnExternalModuleCondition":
        """Add another external module pattern using OR semantics."""
        self._module_filters.append(RegexFactory.module_matcher(module_name))
        return self

    def or_standard_library(self) -> "DependOnExternalModuleCondition":
        """Also match every module of Python's standard library.

        In an allow-list, files may then use the standard library as well as the
        listed modules: ``should().depend_on_external_modules().matching("pydantic")
        .or_standard_library()``. In a ``should_not()`` rule, the standard library is
        forbidden as well. The standard library is the running Python's, plus the
        modules that the other supported versions add or have removed.
        """
        self._standard_library = True
        return self

    def _describe(self) -> RuleDescription:
        verb = "should not depend on" if self._is_negated else "should only depend on"
        modules = " or ".join(written_pattern(filter_) for filter_ in self._module_filters)
        if self._standard_library:
            modules += " or the standard library"
        subjects = describe_selection("files", self._subject_filters)
        return RuleDescription(
            f"{subjects} {verb} external modules matching {modules}",
            compiled_globs([*self._subject_filters, *self._module_filters]),
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        graph = extract_graph(self._project_path, options=options)
        # An external module that no file imports is fine (a rule can keep a package
        # out before anyone uses it), but a selection of no files checks nothing.
        empty = empty_selection(
            not _selected_files(graph, self._subject_filters),
            self._subject_filters,
            options,
            is_negated=self._is_negated,
        )
        if empty is not None:
            return [empty]
        edges = project_edges(graph, per_external_edge())

        return [
            *unparsable_files(
                graph, lambda path: matches_all_patterns(path, self._subject_filters), options
            ),
            *gather_depend_on_external_module_violations(
                edges,
                self._subject_filters,
                self._module_filters,
                self._is_negated,
                standard_library=self._standard_library,
            ),
        ]


class MatchPatternFileCondition(RuleRationaleMixin):
    """Checkable that verifies files match/don't match patterns."""

    def __init__(
        self,
        project_path: ProjectPath,
        pre_filters: list[Filter],
        check_filters: list[Filter],
        is_negated: bool,
    ) -> None:
        self._project_path = project_path
        self._pre_filters = pre_filters
        self._check_filters = check_filters
        self._is_negated = is_negated

    def _describe(self) -> RuleDescription:
        verb = "should not" if self._is_negated else "should"
        expectation = " and ".join(describe_expectation(f) for f in self._check_filters)
        return RuleDescription(
            f"{describe_selection('files', self._pre_filters)} {verb} {expectation}",
            compiled_globs([*self._pre_filters, *self._check_filters]),
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        nodes = _get_filtered_nodes(self._project_path, self._pre_filters, options)

        empty = empty_selection(not nodes, self._pre_filters, options, is_negated=self._is_negated)
        if empty is not None:
            return [empty]

        return gather_regex_matching_violations(nodes, self._check_filters, self._is_negated)


class CustomFileCheckableCondition(RuleRationaleMixin):
    """Checkable that evaluates a custom condition on files."""

    def __init__(
        self,
        project_path: ProjectPath,
        filters: list[Filter],
        condition: CustomFileCondition,
        message: str,
        is_negated: bool,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._condition = condition
        self._message = message
        self._is_negated = is_negated

    def _describe(self) -> RuleDescription:
        verb = "should not adhere to" if self._is_negated else "should adhere to"
        return RuleDescription(
            f"{describe_selection('files', self._filters)} {verb} '{self._message}'",
            compiled_globs(self._filters),
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        graph = extract_graph(self._project_path, options=options)
        empty = empty_selection(
            not _selected_files(graph, self._filters),
            self._filters,
            options,
            is_negated=self._is_negated,
        )
        if empty is not None:
            return [empty]
        nodes = project_to_nodes(graph)

        return gather_custom_file_violations(
            nodes,
            self._condition,
            self._message,
            self._is_negated,
            self._filters,
        )

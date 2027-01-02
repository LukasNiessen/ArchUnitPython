"""Fluent API builders for metrics rules.

Usage:
    metrics('src/').count().lines_of_code().should_be_below(500).check()
    metrics('src/').lcom().lcom96b().should_be_below(0.5).check()
    metrics('src/').distance().abstractness().should_be_below(0.8).check()
"""

from __future__ import annotations

from typing import Any, Callable

from archunitpython.common.assertion.empty_test import CLASS, FILE, empty_selection
from archunitpython.common.assertion.unparsable import reports_unparsable_files, unparsable_file
from archunitpython.common.assertion.violation import Violation
from archunitpython.common.extraction.extract_graph import require_single_root
from archunitpython.common.extraction.graph import ParseError
from archunitpython.common.extraction.source import UnparsableFileError, parse_source
from archunitpython.common.fluentapi.checkable import CheckOptions, RuleRationaleMixin
from archunitpython.common.fluentapi.inspection import inspect_check
from archunitpython.common.fluentapi.rule_description import (
    RuleDescription,
    compiled_globs,
    describe_selection,
    describe_threshold,
    written_patterns,
)
from archunitpython.common.logging.inspection import debug, debug_enabled
from archunitpython.common.pattern_matching import matches_pattern, matches_pattern_classname
from archunitpython.common.regex_factory import RegexFactory
from archunitpython.common.types import Filter, Pattern
from archunitpython.metrics.assertion.metric_thresholds import (
    FileCountViolation,
    MetricViolation,
    check_threshold,
)
from archunitpython.metrics.calculation.count import (
    ClassCountMetric,
    FieldCountMetric,
    FunctionCountMetric,
    ImportCountMetric,
    LinesOfCodeMetric,
    MethodCountMetric,
    StatementCountMetric,
)
from archunitpython.metrics.calculation.distance import (
    calculate_file_distance_metrics,
)
from archunitpython.metrics.calculation.lcom import (
    LCOM1,
    LCOM2,
    LCOM3,
    LCOM4,
    LCOM5,
    LCOM96a,
    LCOM96b,
    LCOMStar,
)
from archunitpython.metrics.common.types import ClassInfo, MetricComparison
from archunitpython.metrics.extraction.extract_class_info import (
    _extract_class_info,
    _extract_enhanced_class_info,
)


def metrics(project_path: str | None = None) -> "MetricsBuilder":
    """Entry point for metrics rules.

    Raises:
        UserError: If ``project_path`` is not one path; metrics take one root.
    """
    require_single_root(project_path, "metrics()")
    return MetricsBuilder(project_path)


class MetricsBuilder:
    """Top-level metrics builder with filter methods."""

    def __init__(self, project_path: str | None = None) -> None:
        self._project_path = project_path
        self._filters: list[Filter] = []

    def with_name(self, name: Pattern) -> "MetricsBuilder":
        self._filters.append(RegexFactory.filename_matcher(name))
        return self

    def in_folder(self, folder: Pattern) -> "MetricsBuilder":
        self._filters.append(RegexFactory.folder_matcher(folder))
        return self

    def in_path(self, path: Pattern) -> "MetricsBuilder":
        self._filters.append(RegexFactory.path_matcher(path))
        return self

    def for_classes_matching(self, pattern: Pattern) -> "MetricsBuilder":
        self._filters.append(RegexFactory.classname_matcher(pattern))
        return self

    def count(self) -> "CountMetricsBuilder":
        return CountMetricsBuilder(self._project_path, list(self._filters))

    def lcom(self) -> "LCOMMetricsBuilder":
        return LCOMMetricsBuilder(self._project_path, list(self._filters))

    def distance(self) -> "DistanceMetricsBuilder":
        return DistanceMetricsBuilder(self._project_path, list(self._filters))

    def cumulative(self) -> "CumulativeMetricsBuilder":
        return CumulativeMetricsBuilder(self._project_path, list(self._filters))

    def custom_metric(
        self,
        name: str,
        description: str,
        calculation: Callable[[ClassInfo], float],
    ) -> "CustomMetricsBuilder":
        return CustomMetricsBuilder(
            self._project_path, list(self._filters), name, description, calculation
        )


def _log_metric_value(
    metric: Any, subject: str, value: float, threshold: float, comparison: MetricComparison
) -> None:
    if not debug_enabled():
        return
    try:
        name = metric.name
    except Exception:
        name = type(metric).__name__
    debug(
        "Metric %s for %s: value=%s; threshold=%s (%s)", name, subject, value, threshold, comparison
    )


def _get_filtered_classes(
    project_path: str | None, filters: list[Filter], options: CheckOptions | None
) -> tuple[list[ClassInfo], list[Violation], bool]:
    """Return the selected classes, a violation for each selected file that does not
    parse unless the options skip such files, and whether any selected file does not
    parse, skipped or not. The classes of such a file are unknown, so class-name
    filters do not apply to it, and a selection with one is no empty test."""
    classes, errors = _extract_class_info(project_path)
    file_filters = [f for f in filters if f.options.target != "classname"]
    selected_unparsable = _unparsable(errors, file_filters)
    reported = selected_unparsable if reports_unparsable_files(options) else []
    if filters:
        classes = [
            c
            for c in classes
            if all(matches_pattern_classname(c.name, c.file_path, f) for f in filters)
        ]
    return classes, reported, bool(selected_unparsable)


def _unparsable(errors: dict[str, ParseError], filters: list[Filter]) -> list[Violation]:
    """Return a violation for each file that does not parse and matches the filters."""
    return [
        unparsable_file(path, error)
        for path, error in errors.items()
        if all(matches_pattern(path, f) for f in filters)
    ]


def _reported_unparsable(
    errors: dict[str, ParseError], options: CheckOptions | None
) -> list[Violation]:
    """Return a violation for each file that does not parse, unless the options skip them."""
    return _unparsable(errors, []) if reports_unparsable_files(options) else []


def _describe_metric(noun: str, filters: list[Filter], expectation: str) -> RuleDescription:
    return RuleDescription(
        f"{describe_selection(noun, filters)} should {expectation}",
        compiled_globs(filters),
    )


def _describe_distance_metric(filters: list[Filter], expectation: str) -> RuleDescription:
    """Describe a distance metric rule, which checks every file: it does not apply filters."""
    sentence = f"files should {expectation}"
    if filters:
        sentence += f" (distance metrics do not apply the filters {written_patterns(filters)})"
    return RuleDescription(sentence)


_DISTANCE_METRIC_NAMES = {
    "abstractness": "abstractness",
    "instability": "instability",
    "distance": "distance from the main sequence",
}


# --- Count Metrics ---


class CountMetricsBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def method_count(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, MethodCountMetric())

    def field_count(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, FieldCountMetric())

    def lines_of_code(self) -> "FileMetricThresholdBuilder":
        return FileMetricThresholdBuilder(self._project_path, self._filters, LinesOfCodeMetric())

    def statements(self) -> "FileMetricThresholdBuilder":
        return FileMetricThresholdBuilder(self._project_path, self._filters, StatementCountMetric())

    def imports(self) -> "FileMetricThresholdBuilder":
        return FileMetricThresholdBuilder(self._project_path, self._filters, ImportCountMetric())

    def classes(self) -> "FileMetricThresholdBuilder":
        return FileMetricThresholdBuilder(self._project_path, self._filters, ClassCountMetric())

    def functions(self) -> "FileMetricThresholdBuilder":
        return FileMetricThresholdBuilder(self._project_path, self._filters, FunctionCountMetric())


class ClassMetricThresholdBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter], metric: Any) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric = metric

    def should_be_below(self, threshold: float) -> "ClassMetricCondition":
        return ClassMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "below"
        )

    def should_be_above(self, threshold: float) -> "ClassMetricCondition":
        return ClassMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "above"
        )

    def should_be(self, threshold: float) -> "ClassMetricCondition":
        return ClassMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "equal"
        )

    def should_be_below_or_equal(self, threshold: float) -> "ClassMetricCondition":
        return ClassMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "below_equal"
        )

    def should_be_above_or_equal(self, threshold: float) -> "ClassMetricCondition":
        return ClassMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "above_equal"
        )


class ClassMetricCondition(RuleRationaleMixin):
    """Checkable that verifies a class-level metric threshold."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        metric: Any,
        threshold: float,
        comparison: MetricComparison,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric = metric
        self._threshold = threshold
        self._comparison = comparison

    def _describe(self) -> RuleDescription:
        threshold = describe_threshold(self._comparison, self._threshold)
        return _describe_metric("classes", self._filters, f"have {self._metric.name} {threshold}")

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        classes, violations, unparsable = _get_filtered_classes(
            self._project_path, self._filters, options
        )
        # The classes of a file that does not parse are unknown: no empty test then.
        empty = empty_selection(not classes and not unparsable, self._filters, options, noun=CLASS)
        if empty is not None:
            return [empty]

        for cls in classes:
            value = self._metric.calculate(cls)
            _log_metric_value(
                self._metric,
                cls.name,
                value,
                self._threshold,
                self._comparison,
            )
            if check_threshold(value, self._threshold, self._comparison):
                violations.append(
                    MetricViolation(
                        class_name=cls.name,
                        file_path=cls.file_path,
                        metric_name=self._metric.name,
                        metric_value=value,
                        threshold=self._threshold,
                        comparison=self._comparison,
                    )
                )

        return violations


class FileMetricThresholdBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter], metric: Any) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric = metric

    def should_be_below(self, threshold: float) -> "FileMetricCondition":
        return FileMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "below"
        )

    def should_be_above(self, threshold: float) -> "FileMetricCondition":
        return FileMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "above"
        )

    def should_be_below_or_equal(self, threshold: float) -> "FileMetricCondition":
        return FileMetricCondition(
            self._project_path, self._filters, self._metric, threshold, "below_equal"
        )


class FileMetricCondition(RuleRationaleMixin):
    """Checkable that verifies a file-level metric threshold."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        metric: Any,
        threshold: float,
        comparison: MetricComparison,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric = metric
        self._threshold = threshold
        self._comparison: MetricComparison = comparison

    def _describe(self) -> RuleDescription:
        threshold = describe_threshold(self._comparison, self._threshold)
        return _describe_metric("files", self._filters, f"have {self._metric.name} {threshold}")

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        import os

        from archunitpython.common.extraction.extract_graph import (
            _find_python_files,
            _resolve_exclude_patterns,
        )

        project = self._project_path or os.getcwd()
        project = os.path.abspath(project)
        files = _find_python_files(project, _resolve_exclude_patterns(project, None))
        violations: list[Violation] = []
        selected = 0

        for file_path in files:
            norm = file_path.replace("\\", "/")
            if self._filters and not all(
                matches_pattern_classname("", norm, f) for f in self._filters
            ):
                continue
            selected += 1

            calculate_from_tree = getattr(self._metric, "calculate_from_tree", None)
            if calculate_from_tree is None:
                value = self._metric.calculate_from_file(file_path)
            else:
                try:
                    _, tree = parse_source(file_path)
                except UnparsableFileError as unparsable:
                    if reports_unparsable_files(options):
                        violations.append(unparsable_file(file_path, unparsable.error))
                    continue
                value = calculate_from_tree(tree)
            _log_metric_value(
                self._metric,
                file_path,
                value,
                self._threshold,
                self._comparison,
            )
            if check_threshold(value, self._threshold, self._comparison):
                violations.append(
                    FileCountViolation(
                        file_path=norm,
                        metric_name=self._metric.name,
                        metric_value=value,
                        threshold=self._threshold,
                        comparison=self._comparison,
                    )
                )

        empty = empty_selection(not selected, self._filters, options, noun=FILE)
        return [empty] if empty is not None else violations


# --- LCOM Metrics ---


class LCOMMetricsBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def lcom96a(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM96a())

    def lcom96b(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM96b())

    def lcom1(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM1())

    def lcom2(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM2())

    def lcom3(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM3())

    def lcom4(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM4())

    def lcom5(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOM5())

    def lcomstar(self) -> "ClassMetricThresholdBuilder":
        return ClassMetricThresholdBuilder(self._project_path, self._filters, LCOMStar())


# --- Distance Metrics ---


class DistanceMetricsBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def abstractness(self) -> "DistanceThresholdBuilder":
        return DistanceThresholdBuilder(self._project_path, self._filters, "abstractness")

    def instability(self) -> "DistanceThresholdBuilder":
        return DistanceThresholdBuilder(self._project_path, self._filters, "instability")

    def distance_from_main_sequence(self) -> "DistanceThresholdBuilder":
        return DistanceThresholdBuilder(self._project_path, self._filters, "distance")

    def not_in_zone_of_pain(self) -> "ZoneCondition":
        return ZoneCondition(self._project_path, self._filters, "pain")

    def not_in_zone_of_uselessness(self) -> "ZoneCondition":
        return ZoneCondition(self._project_path, self._filters, "uselessness")


class DistanceThresholdBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter], metric_attr: str) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric_attr = metric_attr

    def should_be_below(self, threshold: float) -> "DistanceCondition":
        return DistanceCondition(
            self._project_path,
            self._filters,
            self._metric_attr,
            threshold,
            "below",
        )

    def should_be_above(self, threshold: float) -> "DistanceCondition":
        return DistanceCondition(
            self._project_path,
            self._filters,
            self._metric_attr,
            threshold,
            "above",
        )


class DistanceCondition(RuleRationaleMixin):
    """Checkable for distance metric thresholds."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        metric_attr: str,
        threshold: float,
        comparison: MetricComparison,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric_attr = metric_attr
        self._threshold = threshold
        self._comparison: MetricComparison = comparison

    def _describe(self) -> RuleDescription:
        metric = _DISTANCE_METRIC_NAMES.get(self._metric_attr, self._metric_attr)
        threshold = describe_threshold(self._comparison, self._threshold)
        return _describe_distance_metric(self._filters, f"have {metric} {threshold}")

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        files, errors = _extract_enhanced_class_info(self._project_path)
        violations = _reported_unparsable(errors, options)

        for file_result in files:
            dm = calculate_file_distance_metrics(file_result, files)
            value = getattr(dm, self._metric_attr)
            debug(
                "Metric %s for %s: value=%s; threshold=%s (%s)",
                self._metric_attr,
                file_result.file_path,
                value,
                self._threshold,
                self._comparison,
            )

            if check_threshold(value, self._threshold, self._comparison):
                violations.append(
                    MetricViolation(
                        class_name="",
                        file_path=file_result.file_path,
                        metric_name=self._metric_attr,
                        metric_value=value,
                        threshold=self._threshold,
                        comparison=self._comparison,
                    )
                )

        return violations


class ZoneCondition(RuleRationaleMixin):
    """Checkable for zone detection (pain/uselessness)."""

    def __init__(self, project_path: str | None, filters: list[Filter], zone_type: str) -> None:
        self._project_path = project_path
        self._filters = filters
        self._zone_type = zone_type

    def _describe(self) -> RuleDescription:
        return _describe_distance_metric(self._filters, f"not be in the zone of {self._zone_type}")

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        files, errors = _extract_enhanced_class_info(self._project_path)
        violations = _reported_unparsable(errors, options)

        for file_result in files:
            dm = calculate_file_distance_metrics(file_result, files)
            in_zone = dm.in_zone_of_pain if self._zone_type == "pain" else dm.in_zone_of_uselessness

            debug("Zone %s for %s: in_zone=%s", self._zone_type, file_result.file_path, in_zone)
            if in_zone:
                violations.append(
                    MetricViolation(
                        class_name="",
                        file_path=file_result.file_path,
                        metric_name=f"zone_of_{self._zone_type}",
                        metric_value=1.0,
                        threshold=0.0,
                        comparison="equal",
                    )
                )

        return violations


# --- Cumulative dependency metrics ---


_CUMULATIVE_METRIC_NAMES = {
    "ccd": "cumulative component dependency",
    "acd": "average component dependency",
    "racd": "relative average component dependency",
    "nccd": "normalized cumulative component dependency",
}


class CumulativeMetricsBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter]) -> None:
        self._project_path = project_path
        self._filters = filters

    def ccd(self) -> "CumulativeThresholdBuilder":
        return CumulativeThresholdBuilder(self._project_path, self._filters, "ccd")

    def acd(self) -> "CumulativeThresholdBuilder":
        return CumulativeThresholdBuilder(self._project_path, self._filters, "acd")

    def racd(self) -> "CumulativeThresholdBuilder":
        return CumulativeThresholdBuilder(self._project_path, self._filters, "racd")

    def nccd(self) -> "CumulativeThresholdBuilder":
        return CumulativeThresholdBuilder(self._project_path, self._filters, "nccd")


class CumulativeThresholdBuilder:
    def __init__(self, project_path: str | None, filters: list[Filter], metric_attr: str) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric_attr = metric_attr

    def should_be_below(self, threshold: float) -> "CumulativeCondition":
        return CumulativeCondition(
            self._project_path, self._filters, self._metric_attr, threshold, "below"
        )

    def should_be_above(self, threshold: float) -> "CumulativeCondition":
        return CumulativeCondition(
            self._project_path, self._filters, self._metric_attr, threshold, "above"
        )

    def should_be(self, threshold: float) -> "CumulativeCondition":
        return CumulativeCondition(
            self._project_path, self._filters, self._metric_attr, threshold, "equal"
        )


class CumulativeCondition(RuleRationaleMixin):
    """Checkable for one whole-graph cumulative dependency metric."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        metric_attr: str,
        threshold: float,
        comparison: MetricComparison,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._metric_attr = metric_attr
        self._threshold = threshold
        self._comparison: MetricComparison = comparison

    def _describe(self) -> RuleDescription:
        metric = _CUMULATIVE_METRIC_NAMES.get(self._metric_attr, self._metric_attr)
        threshold = describe_threshold(self._comparison, self._threshold)
        return _describe_metric("the component graph", self._filters, f"have {metric} {threshold}")

    def value(self) -> float:
        """Return the metric for the selected internal components."""
        return float(getattr(self._metrics(), self._metric_attr))

    def as_report(self) -> dict[str, float]:
        """Return CCD, ACD, RACD and NCCD for the existing report export."""
        metrics = self._metrics()
        return {
            "CCD": metrics.ccd,
            "ACD": metrics.acd,
            "RACD": metrics.racd,
            "NCCD": metrics.nccd,
        }

    def _metrics(self) -> Any:
        from archunitpython.metrics.calculation.cumulative import (
            calculate_cumulative_dependency_metrics,
        )

        graph = _component_edges(self._project_path, self._filters)
        return calculate_cumulative_dependency_metrics(graph)

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        del options
        value = self.value()
        debug(
            "Metric %s for the component graph: value=%s; threshold=%s (%s)",
            self._metric_attr,
            value,
            self._threshold,
            self._comparison,
        )
        if not check_threshold(value, self._threshold, self._comparison):
            return []
        return [
            MetricViolation(
                class_name="",
                file_path=self._project_path or "",
                metric_name=self._metric_attr,
                metric_value=value,
                threshold=self._threshold,
                comparison=self._comparison,
            )
        ]


def _component_edges(project_path: str | None, filters: list[Filter]) -> dict[str, set[str]]:
    """Return internal file dependencies, keeping only files that match the filters."""
    from archunitpython.common.extraction.extract_graph import extract_graph

    graph = extract_graph(project_path)
    selected: set[str] = set()
    for edge in graph:
        if edge.external:
            continue
        path = edge.source.replace("\\", "/")
        if not filters or all(matches_pattern(path, item) for item in filters):
            selected.add(path)
    edges = {path: set() for path in selected}
    for edge in graph:
        if edge.external or edge.source == edge.target:
            continue
        source = edge.source.replace("\\", "/")
        target = edge.target.replace("\\", "/")
        if source in selected and target in selected:
            edges[source].add(target)
    return edges


# --- Custom Metrics ---


class CustomMetricsBuilder:
    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        name: str,
        description: str,
        calculation: Callable[[ClassInfo], float],
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._name = name
        self._description = description
        self._calculation = calculation

    def should_be_below(self, threshold: float) -> "CustomMetricCondition":
        return CustomMetricCondition(
            self._project_path,
            self._filters,
            self._name,
            self._calculation,
            threshold,
            "below",
        )

    def should_be_above(self, threshold: float) -> "CustomMetricCondition":
        return CustomMetricCondition(
            self._project_path,
            self._filters,
            self._name,
            self._calculation,
            threshold,
            "above",
        )

    def should_satisfy(
        self, assertion: Callable[[float, ClassInfo], bool]
    ) -> "CustomAssertionCondition":
        return CustomAssertionCondition(
            self._project_path,
            self._filters,
            self._name,
            self._calculation,
            assertion,
        )


class CustomMetricCondition(RuleRationaleMixin):
    """Checkable for custom metric thresholds."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        name: str,
        calculation: Callable[[ClassInfo], float],
        threshold: float,
        comparison: MetricComparison,
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._name = name
        self._calculation = calculation
        self._threshold = threshold
        self._comparison = comparison

    def _describe(self) -> RuleDescription:
        threshold = describe_threshold(self._comparison, self._threshold)
        return _describe_metric("classes", self._filters, f"have {self._name} {threshold}")

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        classes, violations, unparsable = _get_filtered_classes(
            self._project_path, self._filters, options
        )
        # The classes of a file that does not parse are unknown: no empty test then.
        empty = empty_selection(not classes and not unparsable, self._filters, options, noun=CLASS)
        if empty is not None:
            return [empty]

        for cls in classes:
            value = self._calculation(cls)
            debug("Custom metric %s for %s: value=%s", self._name, cls.name, value)
            if check_threshold(value, self._threshold, self._comparison):
                violations.append(
                    MetricViolation(
                        class_name=cls.name,
                        file_path=cls.file_path,
                        metric_name=self._name,
                        metric_value=value,
                        threshold=self._threshold,
                        comparison=self._comparison,
                    )
                )

        return violations


class CustomAssertionCondition(RuleRationaleMixin):
    """Checkable for custom metric assertions."""

    def __init__(
        self,
        project_path: str | None,
        filters: list[Filter],
        name: str,
        calculation: Callable[[ClassInfo], float],
        assertion: Callable[[float, ClassInfo], bool],
    ) -> None:
        self._project_path = project_path
        self._filters = filters
        self._name = name
        self._calculation = calculation
        self._assertion = assertion

    def _describe(self) -> RuleDescription:
        return _describe_metric(
            "classes", self._filters, f"satisfy the custom assertion on {self._name}"
        )

    @inspect_check
    def check(self, options: CheckOptions | None = None) -> list[Violation]:
        classes, violations, unparsable = _get_filtered_classes(
            self._project_path, self._filters, options
        )
        # The classes of a file that does not parse are unknown: no empty test then.
        empty = empty_selection(not classes and not unparsable, self._filters, options, noun=CLASS)
        if empty is not None:
            return [empty]

        for cls in classes:
            value = self._calculation(cls)
            debug("Custom metric %s for %s: value=%s", self._name, cls.name, value)
            if not self._assertion(value, cls):
                violations.append(
                    MetricViolation(
                        class_name=cls.name,
                        file_path=cls.file_path,
                        metric_name=self._name,
                        metric_value=value,
                        threshold=0,
                        comparison="equal",
                    )
                )

        return violations

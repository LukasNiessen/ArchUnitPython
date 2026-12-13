"""Tests for the metrics fluent API."""

import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from archunitpython.common.assertion.violation import EmptyTestViolation
from archunitpython.common.fluentapi.checkable import CheckOptions
from archunitpython.metrics.assertion.metric_thresholds import (
    FileCountViolation,
    MetricViolation,
)
from archunitpython.metrics.fluentapi.metrics import metrics
from archunitpython.testing.assertion import format_violations

FIXTURES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "fixtures", "metrics_project"
)


class TestCountMetricsFluentAPI:
    def test_method_count_below(self):
        violations = metrics(FIXTURES_DIR).count().method_count().should_be_below(50).check()
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) == 0

    def test_method_count_violation(self):
        violations = metrics(FIXTURES_DIR).count().method_count().should_be_below(2).check()
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) > 0

    def test_field_count_below(self):
        violations = metrics(FIXTURES_DIR).count().field_count().should_be_below(20).check()
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) == 0

    def test_lines_of_code_below(self):
        violations = metrics(FIXTURES_DIR).count().lines_of_code().should_be_below(5000).check()
        file_violations = [v for v in violations if isinstance(v, FileCountViolation)]
        assert len(file_violations) == 0

    def test_lines_of_code_violation(self):
        violations = metrics(FIXTURES_DIR).count().lines_of_code().should_be_below(5).check()
        file_violations = [v for v in violations if isinstance(v, FileCountViolation)]
        assert len(file_violations) > 0


class TestMetricsArchignore:
    def setup_method(self):
        self._temp_dir = Path(__file__).resolve().parent / ".tmp" / f"project_{uuid4().hex}"
        self._temp_dir.mkdir(parents=True)

    def teardown_method(self):
        shutil.rmtree(self._temp_dir, ignore_errors=True)

    def test_file_metrics_respect_archignore(self):
        (self._temp_dir / ".archignore").write_text("ignored.py\n", encoding="utf-8")
        (self._temp_dir / "keep.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self._temp_dir / "ignored.py").write_text(
            "\n".join(f"VALUE_{i} = {i}" for i in range(20)),
            encoding="utf-8",
        )

        violations = (
            metrics(str(self._temp_dir)).count().lines_of_code().should_be_below(5).check()
        )

        assert violations == []


class TestLCOMMetricsFluentAPI:
    def test_lcom96b_below(self):
        violations = metrics(FIXTURES_DIR).lcom().lcom96b().should_be_below(1.0).check()
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) == 0

    def test_lcom4_below(self):
        violations = metrics(FIXTURES_DIR).lcom().lcom4().should_be_below(10).check()
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) == 0


class TestDistanceMetricsFluentAPI:
    def test_abstractness_below(self):
        violations = (
            metrics(FIXTURES_DIR)
            .distance()
            .abstractness()
            .should_be_below(1.0)
            .check()
        )
        assert violations == []

    def test_abstractness_violation_reports_exact_metric(self):
        violations = (
            metrics(FIXTURES_DIR)
            .distance()
            .abstractness()
            .should_be_below(0.5)
            .check()
        )
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]

        assert len(metric_violations) == 1
        assert metric_violations[0].file_path.endswith("service.py")
        assert metric_violations[0].metric_name == "abstractness"
        assert metric_violations[0].metric_value == 0.5
        assert metric_violations[0].threshold == 0.5
        assert metric_violations[0].comparison == "below"

    def test_instability_violation_reports_exact_metric(self):
        violations = (
            metrics(FIXTURES_DIR)
            .distance()
            .instability()
            .should_be_above(0.6)
            .check()
        )
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]

        assert len(metric_violations) == 1
        assert metric_violations[0].file_path.endswith("service.py")
        assert metric_violations[0].metric_name == "instability"
        assert metric_violations[0].metric_value == 0.5
        assert metric_violations[0].threshold == 0.6
        assert metric_violations[0].comparison == "above"

    def test_distance_from_main_sequence_uses_exact_fixture_value(self):
        violations = (
            metrics(FIXTURES_DIR)
            .distance()
            .distance_from_main_sequence()
            .should_be_below(0.1)
            .check()
        )
        assert violations == []

    def test_not_in_zone_of_uselessness(self):
        violations = (
            metrics(FIXTURES_DIR)
            .distance()
            .not_in_zone_of_uselessness()
            .check()
        )
        assert violations == []


class TestCustomMetrics:
    def test_custom_metric_below(self):
        violations = (
            metrics(FIXTURES_DIR)
            .custom_metric(
                "MethodFieldRatio",
                "Ratio of methods to fields",
                lambda ci: len(ci.methods) / max(len(ci.fields), 1),
            )
            .should_be_below(100)
            .check()
        )
        assert len(violations) == 0

    def test_custom_metric_satisfy(self):
        violations = (
            metrics(FIXTURES_DIR)
            .custom_metric(
                "HasMethods",
                "Class should have methods",
                lambda ci: float(len(ci.methods)),
            )
            .should_satisfy(lambda value, ci: value >= 0)
            .check()
        )
        assert len(violations) == 0


class TestMetricsFiltering:
    def test_filter_by_class_name(self):
        violations = (
            metrics(FIXTURES_DIR)
            .for_classes_matching("*Service*")
            .count()
            .method_count()
            .should_be_below(50)
            .check()
        )
        metric_violations = [v for v in violations if isinstance(v, MetricViolation)]
        assert len(metric_violations) == 0


class TestMetricsEmptySelection:
    @pytest.mark.parametrize(
        ("rule_for", "noun"),
        [
            (lambda m: m.count().method_count().should_be_below(5), "class"),
            (lambda m: m.lcom().lcom96b().should_be_below(1), "class"),
            (lambda m: m.count().lines_of_code().should_be_below(5), "file"),
            (lambda m: m.distance().abstractness().should_be_below(1), "file with a class"),
            (lambda m: m.distance().not_in_zone_of_pain(), "file with a class"),
            (lambda m: m.custom_metric("Size", "", lambda c: 1.0).should_be_below(5), "class"),
            (
                lambda m: m.custom_metric("Size", "", lambda c: 1.0).should_satisfy(
                    lambda value, c: True
                ),
                "class",
            ),
        ],
        ids=["class", "lcom", "file", "distance", "zone", "custom", "custom assertion"],
    )
    def test_every_metric_rule_reports_an_empty_selection(self, rule_for, noun):
        rule = rule_for(metrics(FIXTURES_DIR).in_folder("**/nonexistent"))

        violations = rule.check()

        assert len(violations) == 1
        assert isinstance(violations[0], EmptyTestViolation)
        assert violations[0].noun == noun
        assert rule.check(CheckOptions(allow_empty_tests=True)) == []


class TestDistanceFilters:
    def _project(self, tmp_path):
        for folder in ("core", "edge"):
            path = tmp_path / folder / "service.py"
            path.parent.mkdir(parents=True)
            path.write_text(
                "from abc import ABC\n\n\nclass Base(ABC):\n    pass\n\n\n"
                "class Impl(Base):\n    pass\n",
                encoding="utf-8",
            )
        return str(tmp_path)

    def test_distance_rules_check_only_selected_files(self, tmp_path):
        project = self._project(tmp_path)
        builder = metrics(project)

        def folders(rule):
            return sorted(os.path.basename(os.path.dirname(v.file_path)) for v in rule.check())

        assert folders(builder.distance().abstractness().should_be_below(0.5)) == ["core", "edge"]
        assert folders(
            builder.in_folder("**/core").distance().abstractness().should_be_below(0.5)
        ) == ["core"]

    @pytest.mark.parametrize(
        "rule_for",
        [
            lambda m: m.distance().abstractness().should_be_below(0.5),
            lambda m: m.distance().not_in_zone_of_pain(),
        ],
        ids=["distance", "zone"],
    )
    def test_files_without_classes_are_not_measured(self, tmp_path, rule_for):
        path = tmp_path / "utils" / "helpers.py"
        path.parent.mkdir()
        path.write_text("def helper():\n    return 1\n", encoding="utf-8")

        violations = rule_for(metrics(str(tmp_path)).in_folder("**/utils")).check()

        assert format_violations(violations, color=False).splitlines()[2] == (
            "  1. Empty test: no file with a class matches '**/utils' "
            "(the files this rule checks), so it checks nothing."
        )


class TestByteOrderMark:
    def test_files_with_a_byte_order_mark_are_measured(self, tmp_path):
        (tmp_path / "model.py").write_bytes(
            b"\xef\xbb\xbf# model\nclass Model:\n    def save(self):\n        pass\n"
        )
        selected = metrics(str(tmp_path)).count()

        methods = selected.method_count().should_be_below(1).check()
        classes = selected.classes().should_be_below(1).check()
        lines = selected.lines_of_code().should_be_below(3).check()

        assert [(v.class_name, v.metric_value) for v in methods] == [("Model", 1.0)]
        assert [v.metric_value for v in classes] == [1.0]
        assert [v.metric_value for v in lines] == [3.0]


class TestMetricRuleSentences:
    def test_sentences_state_the_threshold(self):
        selected = metrics(FIXTURES_DIR).in_folder("**/metrics_project")

        assert (
            selected.lcom().lcom96b().should_be_below_or_equal(0.8)._describe().sentence
            == "classes in folder '**/metrics_project' should have LCOM96b at most 0.8"
        )
        assert (
            selected.distance()
            .distance_from_main_sequence()
            .should_be_below(0.3)
            ._describe()
            .sentence
            == "files in folder '**/metrics_project' should have distance from the main "
            "sequence below 0.3"
        )
        assert (
            selected.distance().not_in_zone_of_pain()._describe().sentence
            == "files in folder '**/metrics_project' should not be in the zone of pain"
        )
        assert (
            metrics(FIXTURES_DIR)
            .custom_metric("Size", "", lambda c: 1.0)
            .should_satisfy(lambda value, c: True)
            ._describe()
            .sentence
            == "classes should satisfy the custom assertion on Size"
        )

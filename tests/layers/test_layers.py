"""Tests for layer-level architecture rules."""

import os

import pytest

from archunitpython.common.assertion.violation import EmptyTestViolation
from archunitpython.common.fluentapi.checkable import CheckOptions
from archunitpython.layers.assertion.layer_dependencies import LayerDependencyViolation
from archunitpython.layers.fluentapi.layers import project_layers
from archunitpython.testing.assertion import format_violations

FIXTURES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "fixtures", "sample_project"
)


def _sample_layers():
    return (
        project_layers(FIXTURES_DIR)
        .layer("controllers")
        .defined_by_folder("**/controllers*")
        .layer("services")
        .defined_by_folder("**/services*")
        .layer("models")
        .defined_by_folder("**/models*")
    )


class TestLayeredArchitecture:
    def test_layer_allowlist_passes_for_sample_project(self):
        violations = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("services")
            .where_layer("services")
            .may_only_depend_on_layers("models")
            .where_layer("models")
            .may_only_depend_on_layers()
            .check()
        )

        assert violations == []

    def test_layer_allowlist_reports_disallowed_dependency(self):
        violations = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("models")
            .check()
        )

        layer_violations = [
            violation
            for violation in violations
            if isinstance(violation, LayerDependencyViolation)
        ]
        assert len(layer_violations) == 1
        assert layer_violations[0].source_layer == "controllers"
        assert layer_violations[0].target_layer == "services"

    def test_layer_blocklist_reports_forbidden_dependency(self):
        violations = (
            _sample_layers()
            .where_layer("services")
            .may_not_depend_on_layers("models")
            .check()
        )

        layer_violations = [
            violation
            for violation in violations
            if isinstance(violation, LayerDependencyViolation)
        ]
        assert len(layer_violations) == 1
        assert layer_violations[0].source_layer == "services"
        assert layer_violations[0].target_layer == "models"

    def test_layer_violations_format_cleanly(self):
        violations = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("models")
            .check()
        )

        result = format_violations(violations, color=False)
        assert "  1. controllers -> services\n" in result
        assert "controllers/controller.py:" in result

    def test_because_is_available_on_layered_architectures(self):
        rule = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("services")
            .because("controllers delegate to services")
        )

        assert rule.because_reason == "controllers delegate to services"
        with pytest.raises(ValueError):
            rule.because("")

    def test_each_empty_layer_a_rule_checks_is_reported(self):
        violations = (
            _sample_layers()
            .layer("legacy")
            .defined_by_folder("**/legacy*")
            .layer("gateways")
            .defined_by_folder("**/gateways*")
            .where_layer("legacy")
            .may_not_depend_on_layers("models")
            .where_layer("gateways")
            .may_only_depend_on_layers("models")
            .where_layer("controllers")
            .may_only_depend_on_layers("services")
            .check()
        )

        empty = [v for v in violations if isinstance(v, EmptyTestViolation)]
        assert [[f.source for f in v.filters] for v in empty] == [
            ["**/legacy*"],
            ["**/gateways*"],
        ]
        assert not [v for v in violations if isinstance(v, LayerDependencyViolation)]

    def test_empty_target_layers_are_not_reported(self):
        # Keeping a layer away from one with no files yet still protects.
        violations = (
            _sample_layers()
            .layer("legacy")
            .defined_by_folder("**/legacy*")
            .where_layer("controllers")
            .may_not_depend_on_layers("legacy")
            .check()
        )

        assert violations == []

    def test_empty_layers_can_be_allowed(self):
        violations = (
            _sample_layers()
            .layer("legacy")
            .defined_by_folder("**/legacy*")
            .where_layer("legacy")
            .may_not_depend_on_layers("models")
            .check(CheckOptions(allow_empty_tests=True))
        )

        assert violations == []

    @pytest.mark.parametrize(
        ("rule", "message"),
        [
            (
                lambda layers: layers.where_layer("controllers").may_only_depend_on_layers(
                    "services", "gateways"
                ),
                "layer 'gateways' is not defined: define it with "
                ".layer('gateways').defined_by_folder(...) or .defined_by(...)",
            ),
            (
                lambda layers: layers.where_layer("ghost").may_not_depend_on_layers("gateways"),
                "layers 'ghost', 'gateways' are not defined: define each with "
                ".layer(name).defined_by_folder(...) or .defined_by(...)",
            ),
        ],
        ids=["one", "several"],
    )
    def test_undefined_layers_are_an_error(self, rule, message):
        with pytest.raises(ValueError) as error:
            rule(_sample_layers()).check()

        assert str(error.value) == message

    def test_rule_sentence_names_layers_with_their_patterns_once(self):
        rule = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("services")
            .where_layer("models")
            .may_only_depend_on_layers()
            .where_layer("services")
            .may_not_depend_on_layers("controllers")
        )

        assert rule._describe().sentence == (
            "layer 'controllers' (in folder '**/controllers*') may only depend on "
            "layer 'services' (in folder '**/services*'); "
            "layer 'services' may not depend on layer 'controllers'; "
            "layer 'models' (in folder '**/models*') may not depend on any other layer"
        )

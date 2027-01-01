"""Tests for layer-level architecture rules."""

import os

import pytest

from archunitpython.common.assertion.violation import (
    EmptyTestViolation,
    UnparsableFileViolation,
)
from archunitpython.common.error.errors import UserError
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

    def test_readme_folder_globs_put_files_directly_in_the_folder_into_the_layer(
        self, tmp_path
    ):
        # '**/api/**' used to need a subfolder, so api/routes.py was in no layer.
        for relative_path, content in {
            "app/__init__.py": "",
            "app/api/__init__.py": "",
            "app/api/routes.py": "import app.infra.db\n",
            "app/infra/__init__.py": "",
            "app/infra/db.py": "",
        }.items():
            path = tmp_path / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        violations = (
            project_layers(str(tmp_path))
            .layer("api")
            .defined_by_folder("**/api/**")
            .layer("infra")
            .defined_by_folder("**/infra/**")
            .where_layer("api")
            .may_not_depend_on_layers("infra")
            .check()
        )

        assert [
            (v.source_layer, v.target_layer, os.path.basename(v.dependency.source_label))
            for v in violations
            if isinstance(v, LayerDependencyViolation)
        ] == [("api", "infra", "routes.py")]

    @pytest.mark.parametrize(
        ("options", "reported"),
        [(None, ["routes.py"]), (CheckOptions(allow_unparsable_files=True), [])],
        ids=["reported", "allowed"],
    )
    def test_a_file_in_a_layer_that_does_not_parse_is_reported(
        self, tmp_path, options, reported
    ):
        for relative_path, content in {
            "app/__init__.py": "",
            "app/api/__init__.py": "",
            "app/api/routes.py": "import app.infra.db\n\ndef broken(:\n    pass\n",
            "app/infra/__init__.py": "",
            "app/infra/db.py": "",
            "app/scripts/tool.py": "def broken(:\n    pass\n",
        }.items():
            path = tmp_path / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        violations = (
            project_layers(str(tmp_path))
            .layer("api")
            .defined_by_folder("**/api/**")
            .layer("infra")
            .defined_by_folder("**/infra/**")
            .where_layer("api")
            .may_not_depend_on_layers("infra")
            .check(options)
        )

        # tool.py is in no layer, so this rule does not need it.
        assert [
            os.path.basename(v.file_path)
            for v in violations
            if isinstance(v, UnparsableFileViolation)
        ] == reported

    def test_layer_violations_format_cleanly(self):
        violations = (
            _sample_layers()
            .where_layer("controllers")
            .may_only_depend_on_layers("models")
            .check()
        )

        result = format_violations(violations, color=False)
        assert "Layer dependency violation" in result
        assert "  1. Layer dependency violation: controllers -> services\n" in result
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

    def test_a_layer_pattern_that_matches_no_file_is_an_empty_test(self):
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

        assert [(type(v), v.role) for v in violations] == [
            (EmptyTestViolation, "the files of layer 'legacy'"),
            (EmptyTestViolation, "the files of layer 'gateways'"),
        ]
        assert (
            "Empty test: no file matches '**/legacy*' (the files of layer 'legacy'), "
            "so it checks nothing."
        ) in format_violations(violations, color=False)

    def test_a_typo_in_a_target_layer_is_an_empty_test(self):
        violations = (
            _sample_layers()
            .layer("repositories")
            .defined_by_folder("**/repositoriez/**")
            .where_layer("controllers")
            .may_not_depend_on_layers("repositories")
            .check()
        )

        assert [type(v) for v in violations] == [EmptyTestViolation]

    def test_every_pattern_of_a_layer_must_match_a_file(self):
        violations = (
            project_layers(FIXTURES_DIR)
            .layer("controllers")
            .defined_by_folder("**/controllers*")
            .layer("services")
            .defined_by_folder("**/services*")
            .layer("services")
            .defined_by_folder("**/servicez*")
            .where_layer("controllers")
            .may_only_depend_on_layers("services")
            .check()
        )

        assert [v.filters[0].source for v in violations] == ["**/servicez*"]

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
        ("rule", "undefined"),
        [
            (
                lambda layers: layers.where_layer("controllers").may_only_depend_on_layers(
                    "services", "gateways"
                ),
                ["gateways"],
            ),
            (
                lambda layers: layers.where_layer("ghost").may_not_depend_on_layers("gateways"),
                ["ghost", "gateways"],
            ),
        ],
        ids=["one", "several"],
    )
    def test_undefined_layers_are_an_error(self, rule, undefined):
        architecture = rule(_sample_layers())

        with pytest.raises(UserError) as raised:
            architecture.check(CheckOptions(allow_empty_tests=True))

        for name in undefined:
            assert f"'{name}'" in str(raised.value)
            assert f"layer '{name}' (not defined)" in architecture._describe().sentence

    def test_an_undefined_layer_error_suggests_a_defined_one(self):
        architecture = (
            _sample_layers().where_layer("controllers").may_only_depend_on_layers("servises")
        )

        with pytest.raises(UserError, match=r"'servises' \(did you mean 'services'\?\)"):
            architecture.check()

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

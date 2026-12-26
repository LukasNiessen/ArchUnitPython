"""Integration tests for the files fluent API."""

import os
import re
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from archunitpython.common.assertion.violation import EmptyTestViolation
from archunitpython.common.extraction.extract_graph import clear_graph_cache
from archunitpython.files.assertion.custom_file_logic import CustomFileViolation
from archunitpython.files.assertion.cycle_free import ViolatingCycle
from archunitpython.files.assertion.depend_on_external_modules import (
    ViolatingExternalModuleDependency,
)
from archunitpython.files.assertion.depend_on_files import ViolatingFileDependency
from archunitpython.files.fluentapi.files import project_files
from archunitpython.testing.assertion import assert_passes, format_violations

FIXTURES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "fixtures", "sample_project"
)


class TestCycleFree:
    def setup_method(self):
        clear_graph_cache()

    def test_no_cycles_in_sample_project(self):
        rule = project_files(FIXTURES_DIR).should().have_no_cycles()
        violations = rule.check()
        # Our sample project has no cycles
        cycle_violations = [v for v in violations if isinstance(v, ViolatingCycle)]
        assert len(cycle_violations) == 0

    def test_cycle_detection_with_filter(self):
        rule = project_files(FIXTURES_DIR).in_folder("**/services*").should().have_no_cycles()
        violations = rule.check()
        cycle_violations = [v for v in violations if isinstance(v, ViolatingCycle)]
        assert len(cycle_violations) == 0


class TestDependOnFiles:
    def setup_method(self):
        clear_graph_cache()

    def test_should_not_depend(self):
        # controllers should not depend on utils
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/controllers*")
            .should_not()
            .depend_on_files()
            .in_folder("**/utils*")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingFileDependency)]
        assert len(dep_violations) == 0

    def test_should_not_depend_violation(self):
        # controllers should not depend on services (but they do!)
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/controllers*")
            .should_not()
            .depend_on_files()
            .in_folder("**/services*")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingFileDependency)]
        assert len(dep_violations) > 0

    def test_readme_folder_globs_select_files_directly_in_the_folder(self, tmp_path):
        # '**/presentation/**' used to need a subfolder, so this README rule passed.
        _write(
            tmp_path,
            {
                "app/__init__.py": "",
                "app/presentation/__init__.py": "",
                "app/presentation/view.py": "import app.database.repository\n",
                "app/database/__init__.py": "",
                "app/database/repository.py": "",
            },
        )
        rule = (
            project_files(str(tmp_path))
            .in_folder("**/presentation/**")
            .should_not()
            .depend_on_files()
            .in_folder("**/database/**")
        )

        violations = rule.check()

        assert [
            (
                os.path.relpath(v.dependency.source_label, tmp_path),
                os.path.relpath(v.dependency.target_label, tmp_path),
            )
            for v in violations
            if isinstance(v, ViolatingFileDependency)
        ] == [
            (
                os.path.join("app", "presentation", "view.py"),
                os.path.join("app", "database", "repository.py"),
            )
        ]

    def test_readme_path_glob_selects_files_at_any_depth(self, tmp_path):
        _write(
            tmp_path,
            {
                "src/app/__init__.py": "",
                "src/app/api/__init__.py": "",
                "src/app/api/handler.py": "import app.infra.db\n",
                "src/app/infra/__init__.py": "",
                "src/app/infra/db.py": "",
            },
        )
        rule = (
            project_files(str(tmp_path / "src"))
            .in_path("src/app/api/**/*.py")
            .should_not()
            .depend_on_files()
            .in_path("**/infra/*.py")
        )

        violations = rule.check()

        assert [
            os.path.basename(v.dependency.source_label)
            for v in violations
            if isinstance(v, ViolatingFileDependency)
        ] == ["handler.py"]


def _write(root: Path, files: dict[str, str]) -> None:
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class TestDependOnExternalModules:
    def setup_method(self):
        clear_graph_cache()

    def test_should_not_depend_on_specific_external_module(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/utils*")
            .should_not()
            .depend_on_external_modules()
            .matching("json")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingExternalModuleDependency)]
        assert len(dep_violations) == 1
        assert dep_violations[0].dependency.target_label == "json"

    def test_should_not_depend_on_unmatched_external_module(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/utils*")
            .should_not()
            .depend_on_external_modules()
            .matching("requests")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingExternalModuleDependency)]
        assert len(dep_violations) == 0

    def test_matching_multiple_external_modules_uses_or_semantics(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/utils*")
            .should_not()
            .depend_on_external_modules()
            .matching("json")
            .matching("typing")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingExternalModuleDependency)]
        assert {v.dependency.target_label for v in dep_violations} == {
            "json",
            "typing",
        }

    def test_positive_external_dependency_rule_acts_as_allowlist(self, tmp_path):
        _write(
            tmp_path,
            {
                "app/__init__.py": "",
                "app/client.py": "import requests\nimport httpx\nfrom requests import Session\n",
            },
        )
        rule = (
            project_files(str(tmp_path))
            .should()
            .depend_on_external_modules()
            .matching("requests")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingExternalModuleDependency)]
        assert {v.dependency.target_label for v in dep_violations} == {"httpx"}

    def test_an_allowlist_always_allows_the_standard_library(self, tmp_path):
        _write(
            tmp_path,
            {
                "app/__init__.py": "",
                "app/models.py": "from __future__ import annotations\n"
                "import dataclasses\nimport os.path\nfrom typing import Any\n"
                "import importlib\nimport tomllib\nimport distutils\nimport attrs\n",
            },
        )
        rule = (
            project_files(str(tmp_path))
            .should()
            .depend_on_external_modules()
            .matching("pydantic")
        )
        violations = rule.check()
        assert [
            v.dependency.target_label
            for v in violations
            if isinstance(v, ViolatingExternalModuleDependency)
        ] == ["attrs"]
        with pytest.raises(AssertionError) as failure:
            assert_passes(rule, color=False)
        assert (
            "Rule: files should only depend on external modules matching 'pydantic' or the "
            "standard library\n"
        ) in str(failure.value)

    def test_a_denylist_can_forbid_standard_library_modules(self, tmp_path):
        _write(tmp_path, {"app/__init__.py": "", "app/shell.py": "import subprocess\n"})
        rule = (
            project_files(str(tmp_path))
            .should_not()
            .depend_on_external_modules()
            .matching("subprocess")
        )
        assert [v.dependency.target_label for v in rule.check()] == ["subprocess"]

    def test_a_module_pattern_matches_submodules_but_not_other_names(self, tmp_path):
        _write(
            tmp_path,
            {
                "shop/__init__.py": "",
                "shop/domain/__init__.py": "",
                "shop/domain/client.py": "from requests.adapters import HTTPAdapter\n",
                "shop/domain/models.py": "import sqlalchemy.orm\n",
                "shop/domain/fetch.py": "import grequests\nimport requests_toolbelt\n",
            },
        )
        rule = (
            project_files(str(tmp_path))
            .in_folder("**/domain/**")
            .should_not()
            .depend_on_external_modules()
            .matching("requests")
            .matching("sqlalchemy")
        )

        violations = rule.check()

        assert sorted(
            (os.path.basename(v.dependency.source_label), v.dependency.target_label)
            for v in violations
            if isinstance(v, ViolatingExternalModuleDependency)
        ) == [("client.py", "requests.adapters"), ("models.py", "sqlalchemy.orm")]

    def test_a_library_rule_catches_imports_of_the_application_package(self, tmp_path):
        # A second source root imports the application, which is external to it.
        _write(
            tmp_path,
            {
                "libs/common/src/common/__init__.py": "",
                "libs/common/src/common/util.py": "from shop.api.routes import router\n",
            },
        )
        rule = (
            project_files(str(tmp_path / "libs" / "common" / "src"))
            .should_not()
            .depend_on_external_modules()
            .matching("shop")
        )

        violations = rule.check()

        assert [
            v.dependency.target_label
            for v in violations
            if isinstance(v, ViolatingExternalModuleDependency)
        ] == ["shop.api.routes"]

    def test_external_dependency_violations_format_cleanly(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/utils*")
            .should_not()
            .depend_on_external_modules()
            .matching("json")
        )
        violations = rule.check()
        result = format_violations(violations, color=False)
        assert "  1. External module dependency violation\n" in result
        assert re.search(r"utils/helpers\.py:\d+:1 -> json   import json\n", result)


class TestCustomCondition:
    def setup_method(self):
        clear_graph_cache()

    def test_lines_of_code_limit(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/services*")
            .should()
            .adhere_to(lambda f: f.lines_of_code < 1000, "File too long")
        )
        violations = rule.check()
        custom_violations = [v for v in violations if isinstance(v, CustomFileViolation)]
        assert len(custom_violations) == 0

    def test_extension_check(self):
        rule = (
            project_files(FIXTURES_DIR)
            .should()
            .adhere_to(lambda f: f.extension == ".py", "Must be Python files")
        )
        violations = rule.check()
        custom_violations = [v for v in violations if isinstance(v, CustomFileViolation)]
        assert len(custom_violations) == 0

    def test_content_keeps_a_byte_order_mark_as_before(self, tmp_path):
        (tmp_path / "module.py").write_bytes(b"\xef\xbb\xbfimport os\n")
        rule = (
            project_files(str(tmp_path))
            .should()
            .adhere_to(lambda f: f.content == "\ufeffimport os\n", "Content as read so far")
        )

        assert rule.check() == []


class TestEmptyTestDetection:
    def setup_method(self):
        clear_graph_cache()

    def test_empty_test_violation(self):
        rule = project_files(FIXTURES_DIR).in_folder("**/nonexistent*").should().have_no_cycles()
        violations = rule.check()
        empty_violations = [v for v in violations if isinstance(v, EmptyTestViolation)]
        assert len(empty_violations) == 1

    def test_empty_test_allowed(self):
        from archunitpython.common.fluentapi.checkable import CheckOptions

        rule = project_files(FIXTURES_DIR).in_folder("**/nonexistent*").should().have_no_cycles()
        violations = rule.check(CheckOptions(allow_empty_tests=True))
        assert len(violations) == 0

    @pytest.mark.parametrize("negated", [False, True])
    def test_naming_rule_reports_an_empty_subject(self, negated):
        from archunitpython.common.fluentapi.checkable import CheckOptions

        files = project_files(FIXTURES_DIR).in_folder("**/nonexistent*")
        rule = (files.should_not() if negated else files.should()).have_name("*.py")

        violations = rule.check()
        assert len(violations) == 1
        assert isinstance(violations[0], EmptyTestViolation)
        assert violations[0].noun == "file"
        assert violations[0].is_negated is negated
        assert violations[0].message == "No files found matching the specified patterns"
        assert rule.check(CheckOptions(allow_empty_tests=True)) == []

    @pytest.mark.parametrize(
        "rule_for",
        [
            lambda files: files.should_not().depend_on_files().in_folder("**/models*"),
            lambda files: files.should().depend_on_files().in_folder("**/models*"),
            lambda files: files.should_not().depend_on_external_modules().matching("json"),
            lambda files: files.should().depend_on_external_modules().matching("json"),
            lambda files: files.should().adhere_to(lambda f: False, "anything"),
            lambda files: files.should_not().adhere_to(lambda f: True, "anything"),
        ],
        ids=[
            "depend on files",
            "only depend on files",
            "external",
            "only external",
            "custom",
            "negated custom",
        ],
    )
    def test_other_rules_with_an_empty_subject_pass_as_before(self, rule_for):
        rule = rule_for(project_files(FIXTURES_DIR).in_folder("**/nonexistent*"))

        assert rule.check() == []

    def test_cycle_rule_on_files_without_internal_imports_is_an_empty_test(self):
        from archunitpython.common.assertion.empty_test import DEPENDENCY_BETWEEN_FILES
        from archunitpython.common.fluentapi.checkable import CheckOptions

        rule = project_files(FIXTURES_DIR).in_folder("**/utils*").should().have_no_cycles()

        violations = rule.check()
        assert len(violations) == 1
        assert isinstance(violations[0], EmptyTestViolation)
        assert violations[0].noun == DEPENDENCY_BETWEEN_FILES
        assert violations[0].message == "No files found matching the specified patterns"
        assert "none of the files matching '**/utils*' depends on another of them" in (
            format_violations(violations, color=False)
        )
        assert rule.check(CheckOptions(allow_empty_tests=True)) == []

    def test_cycle_rule_matching_no_file_says_so(self):
        violations = (
            project_files(FIXTURES_DIR).in_folder("**/nonexistent*").should().have_no_cycles()
        ).check()

        assert violations[0].noun == "file"
        assert "no file matches '**/nonexistent*'" in format_violations(violations, color=False)

    def test_dependency_targets_matching_nothing_are_not_an_empty_test(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/utils*")
            .should_not()
            .depend_on_external_modules()
            .matching("not_imported_yet")
        )

        assert rule.check() == []


class TestMethodChaining:
    def setup_method(self):
        clear_graph_cache()

    def test_full_chain_no_cycles(self):
        violations = (
            project_files(FIXTURES_DIR).in_folder("**/services*").should().have_no_cycles().check()
        )
        cycle_violations = [v for v in violations if isinstance(v, ViolatingCycle)]
        assert len(cycle_violations) == 0

    def test_full_chain_depend_on(self):
        violations = (
            project_files(FIXTURES_DIR)
            .in_folder("**/controllers*")
            .should_not()
            .depend_on_files()
            .in_folder("**/utils*")
            .check()
        )
        dep_violations = [v for v in violations if isinstance(v, ViolatingFileDependency)]
        assert len(dep_violations) == 0

    def test_builder_with_multiple_filters(self):
        violations = (
            project_files(FIXTURES_DIR)
            .in_folder("**/services*")
            .with_name("service*")
            .should()
            .have_no_cycles()
            .check()
        )
        cycle_violations = [v for v in violations if isinstance(v, ViolatingCycle)]
        assert len(cycle_violations) == 0

    def test_because_adds_rule_rationale(self):
        rule = (
            project_files(FIXTURES_DIR)
            .in_folder("**/services*")
            .should()
            .have_no_cycles()
            .because("service cycles are hard to refactor")
        )

        assert rule.because_reason == "service cycles are hard to refactor"

    def test_because_rejects_empty_rationale(self):
        rule = project_files(FIXTURES_DIR).should().have_no_cycles()

        with pytest.raises(ValueError, match="must not be empty"):
            rule.because("  ")

    def test_because_trims_and_rejects_non_strings(self):
        rule = project_files(FIXTURES_DIR).should().have_no_cycles()

        assert rule.because("  keep it acyclic \n").because_reason == "keep it acyclic"
        with pytest.raises(ValueError, match="must be a string"):
            rule.because(None)  # type: ignore[arg-type]

    def test_because_survives_further_chaining(self):
        rule = (
            project_files(FIXTURES_DIR)
            .should_not()
            .depend_on_external_modules()
            .matching("json")
            .because("utilities stay dependency free")
            .matching("os")
        )

        assert rule.because_reason == "utilities stay dependency free"


class TestTypeCheckingImports:
    def setup_method(self):
        clear_graph_cache()

    def _build_type_checking_project(self) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()

        services_dir = project_root / "sample_project" / "services"
        models_dir = project_root / "sample_project" / "models"
        services_dir.mkdir(parents=True, exist_ok=True)
        models_dir.mkdir(parents=True, exist_ok=True)

        for package_dir in (
            project_root / "sample_project",
            services_dir,
            models_dir,
        ):
            (package_dir / "__init__.py").write_text("", encoding="utf-8")

        (models_dir / "model.py").write_text(
            "class User:\n    pass\n",
            encoding="utf-8",
        )
        (services_dir / "service.py").write_text(
            "\n".join(
                [
                    "from typing import TYPE_CHECKING",
                    "",
                    "if TYPE_CHECKING:",
                    "    from sample_project.models.model import User",
                    "",
                    "def get_user() -> str:",
                    '    return "ok"',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        self._temp_dir = project_root
        return str(project_root)

    def teardown_method(self):
        temp_dir = getattr(self, "_temp_dir", None)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_type_checking_imports_affect_rules_by_default(self):
        project_root = self._build_type_checking_project()
        rule = (
            project_files(project_root)
            .in_folder("**/services*")
            .should_not()
            .depend_on_files()
            .in_folder("**/models*")
        )
        violations = rule.check()
        dep_violations = [v for v in violations if isinstance(v, ViolatingFileDependency)]
        assert len(dep_violations) == 1

    def test_type_checking_imports_can_be_ignored_for_rules(self):
        from archunitpython.common.fluentapi.checkable import CheckOptions

        project_root = self._build_type_checking_project()
        rule = (
            project_files(project_root)
            .in_folder("**/services*")
            .should_not()
            .depend_on_files()
            .in_folder("**/models*")
        )
        violations = rule.check(CheckOptions(ignore_type_checking_imports=True))
        dep_violations = [v for v in violations if isinstance(v, ViolatingFileDependency)]
        assert len(dep_violations) == 0

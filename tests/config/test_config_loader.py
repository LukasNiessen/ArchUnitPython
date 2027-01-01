"""Tests for loading architecture rules from JSON config files."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from archunitpython.common.error.errors import UserError
from archunitpython.config import rules_from_config
from archunitpython.files.assertion.depend_on_external_modules import (
    ViolatingExternalModuleDependency,
)
from archunitpython.files.assertion.depend_on_files import ViolatingFileDependency
from archunitpython.testing import assert_passes


class TestRulesFromConfig:
    def setup_method(self):
        self._temp_dir = Path(__file__).resolve().parent / ".tmp" / f"project_{uuid4().hex}"
        self._temp_dir.mkdir(parents=True)

    def teardown_method(self):
        shutil.rmtree(self._temp_dir, ignore_errors=True)

    def _write(self, relative_path: str, content: str) -> None:
        path = self._temp_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _write_config(self, config: dict[str, object]) -> str:
        path = self._temp_dir / "archunitpython.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return str(path)

    def test_loads_no_cycles_rule(self):
        self._write("src/model.py", "class Model:\n    pass\n")
        self._write("src/service.py", "from model import Model\n")
        config_path = self._write_config(
            {
                "project_path": "src",
                "rules": [
                    {
                        "name": "source files have no cycles",
                        "type": "no_cycles",
                    }
                ],
            }
        )

        rules = rules_from_config(config_path)

        assert [rule.name for rule in rules] == ["source files have no cycles"]
        assert rules[0].check() == []

    def test_loads_forbidden_dependency_rule(self):
        self._write("src/controllers/controller.py", "from services.service import Service\n")
        self._write("src/services/service.py", "class Service:\n    pass\n")
        config_path = self._write_config(
            {
                "project_path": "src",
                "rules": [
                    {
                        "type": "forbidden_dependency",
                        "source": "**/controllers/**",
                        "target": "**/services/**",
                    }
                ],
            }
        )

        rules = rules_from_config(config_path)
        violations = rules[0].check()

        assert any(isinstance(v, ViolatingFileDependency) for v in violations)

    def test_loads_forbidden_external_dependency_rule(self):
        self._write("src/utils/helpers.py", "import json\n")
        config_path = self._write_config(
            {
                "project_path": "src",
                "rules": [
                    {
                        "type": "forbidden_external_dependency",
                        "source": "**/utils/**",
                        "module": "json",
                    }
                ],
            }
        )

        rules = rules_from_config(config_path)
        violations = rules[0].check()

        assert any(isinstance(v, ViolatingExternalModuleDependency) for v in violations)

    def test_forbidden_external_dependency_matches_submodules_only(self):
        self._write("src/utils/client.py", "import requests.adapters\nimport grequests\n")
        config_path = self._write_config(
            {
                "project_path": "src",
                "rules": [
                    {
                        "type": "forbidden_external_dependency",
                        "source": "**/utils/**",
                        "module": "requests",
                    }
                ],
            }
        )

        violations = rules_from_config(config_path)[0].check()

        assert [
            v.dependency.target_label
            for v in violations
            if isinstance(v, ViolatingExternalModuleDependency)
        ] == ["requests.adapters"]

    def test_project_path_may_list_several_source_roots(self):
        self._write("services/orders/src/orders/api.py", "from billing.invoices import create\n")
        self._write("services/billing/src/billing/invoices.py", "def create(): ...\n")
        config_path = self._write_config(
            {
                "project_path": ["services/orders/src", "services/billing/src"],
                "rules": [
                    {
                        "type": "forbidden_dependency",
                        "source": "**/orders/**",
                        "target": "**/billing/**",
                    }
                ],
            }
        )

        violations = rules_from_config(config_path)[0].check()

        assert [
            v.dependency.target_label.rsplit("/services/", 1)[-1]
            for v in violations
            if isinstance(v, ViolatingFileDependency)
        ] == ["billing/src/billing/invoices.py"]

    @pytest.mark.parametrize("project_path", [[], ["src", ""], ["src", 1]])
    def test_rejects_a_list_of_project_paths_that_is_not_all_paths(self, project_path):
        config_path = self._write_config({"project_path": project_path, "rules": []})

        with pytest.raises(UserError, match="'project_path' must be a string or a non-empty list"):
            rules_from_config(config_path)

    def test_rejects_missing_rules_list(self):
        config_path = self._write_config({"project_path": "src"})

        with pytest.raises(UserError, match="rules"):
            rules_from_config(config_path)

    def test_rejects_unknown_rule_type(self):
        config_path = self._write_config(
            {
                "rules": [
                    {
                        "type": "unknown",
                    }
                ]
            }
        )

        with pytest.raises(UserError, match="Unsupported rule type"):
            rules_from_config(config_path)

    def _forbidden_dependency_config(self, **extra: object) -> str:
        self._write("src/controllers/controller.py", "from services.service import Service\n")
        self._write("src/services/service.py", "class Service:\n    pass\n")
        return self._write_config(
            {
                "project_path": "src",
                "rules": [
                    {
                        "type": "forbidden_dependency",
                        "source": "**/controllers/**",
                        "target": "**/services/**",
                        **extra,
                    }
                ],
            }
        )

    def test_because_key_is_printed_with_the_failure(self):
        config_path = self._forbidden_dependency_config(
            because="  Controllers must go through the API layer.  "
        )

        rule = rules_from_config(config_path)[0]

        assert rule.because_reason == "Controllers must go through the API layer."
        with pytest.raises(AssertionError) as error:
            assert_passes(rule, color=False)
        message = str(error.value)
        assert (
            "Rule: files in path '**/controllers/**' should not depend on files in path "
            "'**/services/**'\n"
            "Because: Controllers must go through the API layer.\n"
        ) in message
        assert "controllers/controller.py:1:1 -> " in message

    @pytest.mark.parametrize("because", ["", "   ", 42, ["reason"], None])
    def test_ignores_a_because_that_is_no_reason_as_before(self, because):
        # Configs could carry any value under keys the loader did not know yet.
        config_path = self._forbidden_dependency_config(because=because)

        rule = rules_from_config(config_path)[0]

        assert rule.because_reason is None
        assert len(rule.check()) == 1

    def test_configured_rule_because_returns_a_new_rule(self):
        rule = rules_from_config(self._forbidden_dependency_config())[0]

        explained = rule.because("Keep controllers thin.")

        assert explained.because_reason == "Keep controllers thin."
        assert explained.name == rule.name
        assert rule.because_reason is None
        with pytest.raises(ValueError):
            rule.because("  ")

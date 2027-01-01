"""Tests for several source roots analysed as one project (monorepos, src layouts)."""

import re
from pathlib import Path

import pytest

from archunitpython import (
    CheckOptions,
    metrics,
    project_files,
    project_graph,
    project_layers,
    project_slices,
)
from archunitpython.common.error.errors import UserError
from archunitpython.common.extraction.extract_graph import (
    analysed_files,
    clear_graph_cache,
    extract_graph,
    project_roots,
)
from archunitpython.files.assertion.cycle_free import ViolatingCycle
from archunitpython.files.assertion.depend_on_external_modules import (
    ViolatingExternalModuleDependency,
)
from archunitpython.files.assertion.depend_on_files import ViolatingFileDependency
from archunitpython.layers.assertion.layer_dependencies import LayerDependencyViolation

MONOREPO = {
    "services/orders/src/orders/__init__.py": "",
    "services/orders/src/orders/api.py": (
        "from billing.invoices import create\nfrom shared.models import Money\n"
    ),
    "services/billing/src/billing/__init__.py": "",
    "services/billing/src/billing/invoices.py": "from orders.api import x\n",
    "libs/shared/src/shared/__init__.py": "",
    "libs/shared/src/shared/models.py": "class Money: ...\n",
}

ROOTS = ["services/orders/src", "services/billing/src", "libs/shared/src"]


@pytest.fixture(autouse=True)
def _fresh_cache():
    clear_graph_cache()
    yield
    clear_graph_cache()


def _write(root: Path, files: dict[str, str]) -> Path:
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def _roots(root: Path, relative_roots: list[str]) -> list[str]:
    return [str(root / relative_root) for relative_root in relative_roots]


def _relative(root: Path, path: str) -> str:
    return path.removeprefix(str(root).replace("\\", "/") + "/")


def _dependencies(root: Path, project_path) -> set[tuple[str, str, bool]]:
    return {
        (
            _relative(root, edge.source),
            edge.target if edge.external else _relative(root, edge.target),
            edge.external,
        )
        for edge in extract_graph(project_path)
        if edge.source != edge.target
    }


class TestGraphOverSeveralRoots:
    def test_imports_between_roots_are_project_dependencies(self, tmp_path):
        _write(tmp_path, MONOREPO)

        assert _dependencies(tmp_path, _roots(tmp_path, ROOTS)) == {
            (
                "services/orders/src/orders/api.py",
                "services/billing/src/billing/invoices.py",
                False,
            ),
            ("services/orders/src/orders/api.py", "libs/shared/src/shared/models.py", False),
            (
                "services/billing/src/billing/invoices.py",
                "services/orders/src/orders/api.py",
                False,
            ),
        }

    def test_one_root_sees_the_other_roots_as_external(self, tmp_path):
        _write(tmp_path, MONOREPO)

        assert _dependencies(tmp_path, str(tmp_path / "services/orders/src")) == {
            ("services/orders/src/orders/api.py", "billing.invoices", True),
            ("services/orders/src/orders/api.py", "shared.models", True),
        }

    def test_a_module_in_one_root_resolves_in_any_root_order(self, tmp_path):
        _write(tmp_path, {"a/app.py": "import util\n", "b/util.py": ""})

        for order in (["a", "b"], ["b", "a"]):
            clear_graph_cache()
            assert _dependencies(tmp_path, _roots(tmp_path, order)) == {
                ("a/app.py", "b/util.py", False)
            }

    def test_a_module_in_two_roots_raises_a_user_error(self, tmp_path):
        _write(tmp_path, {"a/app.py": "import util\n", "a/util.py": "", "b/util.py": ""})

        # Python imports the first root's util.py, also for code that means the other:
        # a false red for one rule and a false green for another.
        for order in (["a", "b"], ["b", "a"]):
            clear_graph_cache()
            with pytest.raises(UserError) as raised:
                extract_graph(_roots(tmp_path, order))
            message = str(raised.value)
            assert "a/app.py' imports 'util', which two project roots contain" in message
            assert "share one import namespace" in message

    def test_the_longest_module_path_wins_across_roots(self, tmp_path):
        _write(
            tmp_path,
            {
                "a/main.py": "import shop.api.missing\n",
                "a/shop/api.py": "",
                "b/shop/api/missing.py": "",
            },
        )

        assert _dependencies(tmp_path, _roots(tmp_path, ["a", "b"])) == {
            ("a/main.py", "b/shop/api/missing.py", False)
        }

    def test_attribute_chains_resolve_into_every_root(self, tmp_path):
        _write(
            tmp_path,
            {
                "a/main.py": "import shared\n\nshared.models.Money()\n",
                "b/shared/__init__.py": "",
                "b/shared/models.py": "class Money: ...\n",
            },
        )
        options = CheckOptions(extended_dependencies=True)

        targets = {
            _relative(tmp_path, edge.target)
            for edge in extract_graph(_roots(tmp_path, ["a", "b"]), options=options)
            if edge.source != edge.target
        }

        assert targets == {"b/shared/__init__.py", "b/shared/models.py"}

    def test_an_attribute_chain_into_a_module_in_two_roots_raises_a_user_error(self, tmp_path):
        _write(
            tmp_path,
            {"a/main.py": "import lib\n\nlib.db.connect()\n", "a/lib/db.py": "", "b/lib/db.py": ""},
        )
        options = CheckOptions(extended_dependencies=True)

        with pytest.raises(UserError, match=r"imports 'lib\.db', which two project roots contain"):
            extract_graph(_roots(tmp_path, ["a", "b"]), options=options)

    def test_a_namespace_package_spans_roots(self, tmp_path):
        _write(
            tmp_path,
            {
                "a/ns/one.py": "import ns.two\nfrom ns import two\n",
                "b/ns/two.py": "",
            },
        )

        assert _dependencies(tmp_path, _roots(tmp_path, ["a", "b"])) == {
            ("a/ns/one.py", "b/ns/two.py", False)
        }

    def test_a_file_under_two_roots_is_analysed_once(self, tmp_path):
        _write(
            tmp_path,
            {
                "src/shop/__init__.py": "",
                "src/shop/api.py": "import shop.db\nimport db\n",
                "src/shop/db.py": "",
            },
        )
        roots = _roots(tmp_path, ["src", "src/shop"])

        files = analysed_files(roots)
        assert len(files) == len(set(files)) == 3
        assert _dependencies(tmp_path, roots) == {("src/shop/api.py", "src/shop/db.py", False)}

    @pytest.mark.parametrize(
        ("archignore", "entry"),
        [("src/.archignore", "shop/generated/\n"), ("src/shop/.archignore", "generated/\n")],
        ids=["outer root", "inner root"],
    )
    def test_nested_roots_keep_each_others_archignore(self, tmp_path, archignore, entry):
        _write(
            tmp_path,
            {
                archignore: entry,
                "src/shop/__init__.py": "",
                "src/shop/api.py": "",
                "src/shop/generated/broken.py": "def broken(:\n",
            },
        )

        files = analysed_files(_roots(tmp_path, ["src", "src/shop"]))

        assert sorted(_relative(tmp_path, path) for path in files) == [
            "src/shop/__init__.py",
            "src/shop/api.py",
        ]

    def test_an_enclosing_roots_exclude_does_not_drop_a_listed_root(self, tmp_path):
        # `libs/` in the repository's .archignore, written for rules on "." alone.
        _write(
            tmp_path,
            {
                ".archignore": "libs/\n",
                "app/__init__.py": "",
                "app/main.py": "from common import clock\n",
                "libs/common/src/common/__init__.py": "",
                "libs/common/src/common/clock.py": "import app.main\n",
            },
        )
        roots = _roots(tmp_path, [".", "libs/common/src"])

        violations = project_files(roots).should().have_no_cycles().check()

        assert [type(violation) for violation in violations] == [ViolatingCycle]
        assert sorted(
            _relative(tmp_path, path)
            for path in analysed_files(roots)
            if path.startswith(str(tmp_path / "libs"))
        ) == ["libs/common/src/common/__init__.py", "libs/common/src/common/clock.py"]

    def test_a_listed_root_inside_a_default_exclude_is_analysed(self, tmp_path):
        _write(tmp_path, {"app/main.py": "import models\n", "build/generated/models.py": ""})

        assert _dependencies(tmp_path, _roots(tmp_path, [".", "build/generated"])) == {
            ("app/main.py", "build/generated/models.py", False)
        }

    def test_an_enclosing_roots_other_excludes_apply_below_a_listed_root(self, tmp_path):
        _write(
            tmp_path,
            {
                ".archignore": "libs/\n**/generated/\n*_pb2.py\n",
                "libs/common/src/common/__init__.py": "",
                "libs/common/src/common/api_pb2.py": "def broken(:\n",
                "libs/common/src/common/generated/broken.py": "def broken(:\n",
            },
        )

        files = analysed_files(_roots(tmp_path, [".", "libs/common/src"]))

        assert [_relative(tmp_path, path) for path in files] == [
            "libs/common/src/common/__init__.py"
        ]

    def test_project_roots_are_absolute_ordered_and_unique(self, tmp_path):
        a, b = tmp_path / "a", tmp_path / "b"

        assert project_roots([a, str(b), str(a)]) == (str(a), str(b))
        assert project_roots(("a", "b")) == (
            str(Path.cwd() / "a"),
            str(Path.cwd() / "b"),
        )
        assert project_roots(str(a)) == (str(a),)
        assert project_roots(None) == (str(Path.cwd()),)

    def test_each_root_reads_its_own_archignore(self, tmp_path):
        _write(
            tmp_path,
            {
                "a/.archignore": "generated/\n",
                "a/generated/x.py": "",
                "a/app.py": "",
                "b/generated/y.py": "",
            },
        )

        assert sorted(
            _relative(tmp_path, path) for path in analysed_files(_roots(tmp_path, ["a", "b"]))
        ) == ["a/app.py", "b/generated/y.py"]

    def test_the_cache_tells_projects_with_different_roots_apart(self, tmp_path):
        _write(tmp_path, MONOREPO)
        orders = str(tmp_path / "services/orders/src")

        alone = extract_graph(orders)
        together = extract_graph(_roots(tmp_path, ROOTS))

        assert all(edge.external for edge in alone if edge.source != edge.target)
        assert not any(edge.external for edge in together if edge.source != edge.target)

    def test_a_missing_root_raises_a_user_error(self, tmp_path):
        _write(tmp_path, MONOREPO)

        with pytest.raises(UserError, match="libs/shraed/src' does not exist"):
            extract_graph(_roots(tmp_path, ["services/orders/src", "libs/shraed/src"]))

    def test_an_empty_list_of_roots_raises_a_user_error(self):
        with pytest.raises(UserError, match="list of project paths is empty"):
            project_files([]).should().have_no_cycles().check()

    def test_roots_that_are_not_a_list_raise_a_user_error(self, tmp_path):
        _write(tmp_path, MONOREPO)
        roots = (root for root in _roots(tmp_path, ROOTS))

        # A generator would be used up by the first read, a set has no order.
        with pytest.raises(UserError, match="must be a path or a list of paths, not generator"):
            project_files(roots).should().have_no_cycles().check()
        with pytest.raises(UserError, match="not set"):
            extract_graph(set(_roots(tmp_path, ROOTS)))

    @pytest.mark.parametrize(
        ("project_path", "message"),
        [
            (["src", None], "contains None, a NoneType"),
            ([b"src"], "contains b'src', a bytes"),
            (b"src", "not bytes"),
        ],
        ids=["None", "bytes in a list", "bytes"],
    )
    def test_roots_that_are_not_paths_raise_a_user_error(self, project_path, message):
        with pytest.raises(UserError, match=re.escape(message)):
            project_roots(project_path)

    @pytest.mark.parametrize(
        ("entry_point", "name"),
        [(metrics, "metrics()"), (project_graph, "project_graph()")],
        ids=["metrics", "project_graph"],
    )
    def test_single_root_entry_points_reject_a_list(self, tmp_path, entry_point, name):
        with pytest.raises(UserError, match=rf"{re.escape(name)} takes one project root"):
            entry_point(_roots(tmp_path, ROOTS))

    def test_a_package_that_is_top_level_in_two_roots_raises_a_user_error(self, tmp_path):
        # The FastAPI layout: every service has its own `app` package.
        _write(
            tmp_path,
            {
                "orders/app/__init__.py": "",
                "orders/app/infra/__init__.py": "",
                "orders/app/infra/db.py": "",
                "billing/app/__init__.py": "",
                "billing/app/domain.py": "from app.infra.db import Session\n",
                "billing/app/infra/__init__.py": "",
                "billing/app/infra/db.py": "",
            },
        )
        roots = _roots(tmp_path, ["orders", "billing"])

        # Python resolves `app` to the first root only: billing's import would point
        # into orders, a false red for one rule and a false green for another.
        with pytest.raises(UserError) as raised:
            project_files(roots).should().have_no_cycles().check()
        message = str(raised.value)
        assert (
            "billing/app/domain.py' imports 'app.infra.db', which two project roots contain"
            in message
        )
        assert "share one import namespace" in message
        assert "Check each of these roots in rules of its own." in message

        # One root at a time works.
        for root in roots:
            project_files(root).should().have_no_cycles().check()

    @pytest.mark.parametrize(
        "files",
        [
            {
                "orders/app/infra/db.py": "",
                "billing/app/domain.py": "from app.infra.db import Session\n",
                "billing/app/infra/db.py": "",
            },
            {
                "orders/acme/app/__init__.py": "",
                "orders/acme/app/db.py": "",
                "billing/acme/app/__init__.py": "",
                "billing/acme/app/domain.py": "from acme.app.db import Session\n",
                "billing/acme/app/db.py": "",
            },
            {
                "orders/app/infra/db.py": "",
                "billing/app/__init__.py": "",
                "billing/app/domain.py": "from app.infra.db import Session\n",
                "billing/app/infra/__init__.py": "",
                "billing/app/infra/db.py": "",
            },
        ],
        ids=[
            "namespace packages",
            "regular packages in a namespace package",
            "a namespace and a regular package",
        ],
    )
    def test_a_module_that_two_roots_contain_raises_a_user_error(self, tmp_path, files):
        _write(tmp_path, files)

        with pytest.raises(UserError, match="billing/.*/domain.py' imports '.*app.*'"):
            project_files(_roots(tmp_path, ["orders", "billing"])).should().have_no_cycles().check()

    def test_roots_that_are_packages_may_repeat_subpackage_names(self, tmp_path):
        _write(
            tmp_path,
            {
                "src/orders/__init__.py": "",
                "src/orders/domain/__init__.py": "",
                "src/orders/domain/order.py": "from billing.domain.invoice import Invoice\n",
                "src/billing/__init__.py": "",
                "src/billing/domain/__init__.py": "",
                "src/billing/domain/invoice.py": "class Invoice: ...\n",
            },
        )

        assert _dependencies(tmp_path, _roots(tmp_path, ["src/orders", "src/billing"])) == {
            ("src/orders/domain/order.py", "src/billing/domain/invoice.py", False)
        }

    def test_a_package_excluded_in_one_root_may_repeat(self, tmp_path):
        _write(
            tmp_path,
            {
                "a/shop/__init__.py": "",
                "a/tests/__init__.py": "",
                "b/tests/__init__.py": "",
                "b/.archignore": "tests/\n",
                "b/tool.py": "import shop\n",
            },
        )

        assert _dependencies(tmp_path, _roots(tmp_path, ["a", "b"])) == {
            ("b/tool.py", "a/shop/__init__.py", False)
        }


class TestRootContainment:
    """A module found next to the project root is outside the project."""

    FILES = {
        "src/shop/__init__.py": "",
        "src/shop/api.py": "import shop.db\nimport shop_admin.cli\n",
        "src/shop/db.py": "",
        "src/shop_admin/__init__.py": "",
        "src/shop_admin/cli.py": "",
    }

    def test_a_sibling_whose_name_starts_like_the_root_is_external(self, tmp_path):
        _write(tmp_path, self.FILES)

        assert _dependencies(tmp_path, str(tmp_path / "src/shop")) == {
            ("src/shop/api.py", "src/shop/db.py", False),
            ("src/shop/api.py", "shop_admin.cli", True),
        }

    def test_external_rules_see_the_sibling_by_module_name(self, tmp_path):
        _write(tmp_path, self.FILES)

        violations = (
            project_files(str(tmp_path / "src/shop"))
            .should_not()
            .depend_on_external_modules()
            .matching("shop_admin")
            .check()
        )

        assert [type(v) for v in violations] == [ViolatingExternalModuleDependency]
        assert violations[0].dependency.target_label == "shop_admin.cli"


class TestRulesOverSeveralRoots:
    def test_file_rule_catches_a_dependency_into_another_root(self, tmp_path):
        _write(tmp_path, MONOREPO)

        violations = (
            project_files(_roots(tmp_path, ROOTS))
            .in_folder("**/orders/**")
            .should_not()
            .depend_on_files()
            .in_folder("**/billing/**")
            .check()
        )

        assert [type(v) for v in violations] == [ViolatingFileDependency]
        dependency = violations[0].dependency
        assert dependency.source_label.endswith("services/orders/src/orders/api.py")
        assert dependency.target_label.endswith("services/billing/src/billing/invoices.py")

    def test_cycle_rule_finds_a_cycle_across_roots(self, tmp_path):
        _write(tmp_path, MONOREPO)

        violations = project_files(_roots(tmp_path, ROOTS)).should().have_no_cycles().check()

        assert [type(v) for v in violations] == [ViolatingCycle]
        files = {_relative(tmp_path, edge.source_label) for edge in violations[0].cycle}
        assert files == {
            "services/orders/src/orders/api.py",
            "services/billing/src/billing/invoices.py",
        }

    def test_library_root_must_not_import_the_application(self, tmp_path):
        _write(
            tmp_path,
            {
                "src/shop/__init__.py": "",
                "src/shop/domain/__init__.py": "",
                "src/shop/domain/order.py": "class Order: ...\n",
                "libs/common/src/common/__init__.py": "",
                "libs/common/src/common/clock.py": "import datetime\n",
                "libs/common/src/common/uses_app.py": "from shop.domain.order import Order\n",
            },
        )

        violations = (
            project_files(_roots(tmp_path, ["src", "libs/common/src"]))
            .in_folder("**/common/**")
            .should_not()
            .depend_on_files()
            .in_folder("**/shop/**")
            .check()
        )

        assert [
            (
                _relative(tmp_path, v.dependency.source_label),
                _relative(tmp_path, v.dependency.target_label),
            )
            for v in violations
        ] == [("libs/common/src/common/uses_app.py", "src/shop/domain/order.py")]

    def test_layers_span_roots(self, tmp_path):
        _write(tmp_path, MONOREPO)

        violations = (
            project_layers(_roots(tmp_path, ROOTS))
            .layer("orders")
            .defined_by("**/orders/**")
            .layer("billing")
            .defined_by("**/billing/**")
            .where_layer("orders")
            .may_not_depend_on_layers("billing")
            .check()
        )

        assert [type(v) for v in violations] == [LayerDependencyViolation]

    def test_slices_span_roots(self, tmp_path):
        _write(tmp_path, MONOREPO)

        violations = (
            project_slices(_roots(tmp_path, ROOTS))
            .defined_by("**/src/(**)/**")
            .should_not()
            .contain_dependency("orders", "shared")
            .check()
        )

        assert len(violations) == 1

    def test_typo_in_a_pattern_is_still_an_empty_test(self, tmp_path):
        _write(tmp_path, MONOREPO)
        rule = (
            project_files(_roots(tmp_path, ROOTS))
            .in_folder("**/ordres/**")
            .should_not()
            .depend_on_files()
            .in_folder("**/billing/**")
        )

        assert [type(v).__name__ for v in rule.check()] == ["EmptyTestViolation"]
        assert rule.check(CheckOptions(allow_empty_tests=True)) == []

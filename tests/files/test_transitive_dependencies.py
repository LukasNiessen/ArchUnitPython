"""Tests for `should_not().transitively_depend_on_files()`: chains of file dependencies."""

from pathlib import Path

import pytest

from archunitpython import CheckOptions, project_files
from archunitpython.common.assertion.violation import EmptyTestViolation, UnparsableFileViolation
from archunitpython.common.extraction.extract_graph import clear_graph_cache
from archunitpython.common.projection.types import ProjectedEdge
from archunitpython.files.assertion import ViolatingTransitiveFileDependency
from archunitpython.files.assertion.transitive_dependencies import (
    search_transitive_dependencies,
)
from archunitpython.testing.assertion import assert_passes


@pytest.fixture(autouse=True)
def _fresh_cache():
    clear_graph_cache()
    yield
    clear_graph_cache()


def _write(root: Path, files: dict[str, str]) -> str:
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return str(root)


def _package(*names: str) -> dict[str, str]:
    return {f"{name}/__init__.py": "" for name in names}


def _ui_must_not_reach_db(root: str):
    return project_files(root).in_folder("**/ui/**").should_not().transitively_depend_on_files()


def _chains(root: str, violations) -> list[list[str]]:
    """Each chain as 'source:line -> target', relative to the project root."""
    prefix = root.replace("\\", "/") + "/"
    return [
        [
            f"{edge.source_label.removeprefix(prefix)}:{location.line} -> "
            f"{edge.target_label.removeprefix(prefix)}"
            for edge in violation.chain
            for raw_edge in edge.cumulated_edges
            for location in raw_edge.locations
        ]
        for violation in violations
        if isinstance(violation, ViolatingTransitiveFileDependency)
    ]


class TestTransitiveDependencies:
    def test_reports_an_indirect_dependency_with_its_chain(self, tmp_path):
        # The audit's PY-16 repro: ui -> service -> db, where only ui -> db is forbidden.
        root = _write(
            tmp_path,
            {
                **_package("shop", "shop/ui", "shop/service", "shop/db"),
                "shop/ui/view.py": "import shop.service.orders\n",
                "shop/service/orders.py": "import os\n\nimport shop.db.repo\n",
                "shop/db/repo.py": "X = 1\n",
            },
        )

        direct = (
            project_files(root)
            .in_folder("**/ui/**")
            .should_not()
            .depend_on_files()
            .in_folder("**/db/**")
            .check()
        )
        transitive = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert direct == []
        assert _chains(root, transitive) == [
            [
                "shop/ui/view.py:1 -> shop/service/orders.py",
                "shop/service/orders.py:3 -> shop/db/repo.py",
            ]
        ]

    def test_a_direct_dependency_is_a_chain_of_one(self, tmp_path):
        root = _write(
            tmp_path,
            {"ui/view.py": "import db.repo\n", "db/repo.py": ""},
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [["ui/view.py:1 -> db/repo.py"]]

    def test_passes_when_no_chain_reaches_the_target(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n",
                "service/orders.py": "import shared.money\n",
                "shared/money.py": "",
                "db/repo.py": "import shared.money\n",
            },
        )

        assert_passes(_ui_must_not_reach_db(root).in_folder("**/db/**"))

    def test_reports_the_shortest_chain(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import a.one\nimport b.two\n",
                "a/one.py": "import a.three\n",
                "a/three.py": "import db.repo\n",
                "b/two.py": "import db.repo\n",
                "db/repo.py": "",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [
            ["ui/view.py:2 -> b/two.py", "b/two.py:1 -> db/repo.py"]
        ]

    def test_a_chain_ends_at_the_first_forbidden_file(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n",
                "service/orders.py": "import db.repo\n",
                "db/repo.py": "import db.session\n",
                "db/session.py": "",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [
            ["ui/view.py:1 -> service/orders.py", "service/orders.py:1 -> db/repo.py"]
        ]

    def test_one_chain_for_each_checked_file_to_the_nearest_forbidden_file(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n",
                "service/orders.py": "import db.repo\nimport db.session\n",
                "db/repo.py": "",
                "db/session.py": "",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        # Of two equally near forbidden files, the first in graph order.
        assert _chains(root, violations) == [
            ["ui/view.py:1 -> service/orders.py", "service/orders.py:1 -> db/repo.py"],
        ]

    def test_a_barrel_of_forbidden_files_gives_one_violation_per_checked_file(self, tmp_path):
        files = {f"ui/page{index}.py": "import infra\n" for index in range(3)}
        files["infra/__init__.py"] = "".join(f"from infra import m{i}\n" for i in range(4))
        files.update({f"infra/m{index}.py": "" for index in range(4)})
        files["service/orders.py"] = "import infra.m3\n"
        files["ui/direct.py"] = "import service.orders\nimport infra.m2\n"
        root = _write(tmp_path, files)

        violations = _ui_must_not_reach_db(root).in_path("**/infra/m*.py").check()

        assert sorted(_chains(root, violations)) == [
            ["ui/direct.py:2 -> infra/m2.py"],
            ["ui/page0.py:1 -> infra/__init__.py", "infra/__init__.py:1 -> infra/m0.py"],
            ["ui/page1.py:1 -> infra/__init__.py", "infra/__init__.py:1 -> infra/m0.py"],
            ["ui/page2.py:1 -> infra/__init__.py", "infra/__init__.py:1 -> infra/m0.py"],
        ]

    def test_a_chain_starts_at_the_last_checked_file_on_it(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/page.py": "import ui.widget\n",
                "ui/widget.py": "import service.orders\n",
                "service/orders.py": "import db.repo\n",
                "db/repo.py": "",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [
            ["ui/widget.py:1 -> service/orders.py", "service/orders.py:1 -> db/repo.py"]
        ]

    def test_cycles_on_the_way_do_not_stop_the_search(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.a\n",
                "service/a.py": "import service.b\n",
                "service/b.py": "import service.a\nimport db.repo\n",
                "db/repo.py": "import service.a\n",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [
            [
                "ui/view.py:1 -> service/a.py",
                "service/a.py:1 -> service/b.py",
                "service/b.py:2 -> db/repo.py",
            ]
        ]

    def test_every_import_of_a_step_is_listed(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n\n\ndef f():\n    import service.orders\n",
                "service/orders.py": "import db.repo\n",
                "db/repo.py": "",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert _chains(root, violations) == [
            [
                "ui/view.py:1 -> service/orders.py",
                "ui/view.py:5 -> service/orders.py",
                "service/orders.py:1 -> db/repo.py",
            ]
        ]

    def test_targets_by_name_and_path(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n",
                "service/orders.py": "import db.repo\n",
                "db/repo.py": "",
            },
        )

        by_name = _ui_must_not_reach_db(root).with_name("repo.py").check()
        by_path = _ui_must_not_reach_db(root).in_path("**/db/*.py").check()

        assert len(_chains(root, by_name)) == len(_chains(root, by_path)) == 1

    def test_follows_imports_across_source_roots(self, tmp_path):
        _write(
            tmp_path,
            {
                "app/src/ui/view.py": "import shared.helpers\n",
                "libs/shared/src/shared/helpers.py": "import db.repo\n",
                "app/src/db/repo.py": "",
            },
        )
        roots = [str(tmp_path / "app/src"), str(tmp_path / "libs/shared/src")]

        violations = (
            project_files(roots)
            .in_folder("**/ui/**")
            .should_not()
            .transitively_depend_on_files()
            .in_folder("**/db/**")
            .check()
        )

        assert _chains(str(tmp_path), violations) == [
            [
                "app/src/ui/view.py:1 -> libs/shared/src/shared/helpers.py",
                "libs/shared/src/shared/helpers.py:1 -> app/src/db/repo.py",
            ]
        ]

    def test_describes_the_rule(self, tmp_path):
        root = _write(tmp_path, {"ui/view.py": "", "db/repo.py": ""})

        rule = _ui_must_not_reach_db(root).in_folder("**/db/**")

        assert rule._describe().sentence == (
            "files in folder '**/ui/**' should not transitively depend on "
            "files in folder '**/db/**'"
        )


class TestTransitiveDependencySelections:
    def test_a_typo_in_the_checked_files_is_an_empty_test(self, tmp_path):
        root = _write(tmp_path, {"ui/view.py": "import db.repo\n", "db/repo.py": ""})

        violations = (
            project_files(root)
            .in_folder("**/iu/**")
            .should_not()
            .transitively_depend_on_files()
            .in_folder("**/db/**")
            .check()
        )

        assert [type(v) for v in violations] == [EmptyTestViolation]
        assert violations[0].role is None

    def test_a_typo_in_the_targets_is_an_empty_test(self, tmp_path):
        root = _write(tmp_path, {"ui/view.py": "import db.repo\n", "db/repo.py": ""})

        rule = _ui_must_not_reach_db(root).in_folder("**/bd/**")

        violations = rule.check()
        assert [type(v) for v in violations] == [EmptyTestViolation]
        assert violations[0].role == "the dependencies this rule targets"
        assert rule.check(CheckOptions(allow_empty_tests=True)) == []

    def test_reports_a_file_on_the_way_that_does_not_parse(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import service.orders\n",
                "service/orders.py": "import db.repo\n\ndef broken(:\n    pass\n",
                "db/repo.py": "",
                "other/broken.py": "def broken(:\n",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert [type(v) for v in violations] == [UnparsableFileViolation]
        assert violations[0].file_path.endswith("service/orders.py")
        options = CheckOptions(allow_unparsable_files=True)
        assert _ui_must_not_reach_db(root).in_folder("**/db/**").check(options) == []

    def test_reports_a_checked_file_that_does_not_parse(self, tmp_path):
        root = _write(
            tmp_path,
            {"ui/view.py": "import db.repo\n\ndef broken(:\n", "db/repo.py": ""},
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert [type(v) for v in violations] == [UnparsableFileViolation]
        assert violations[0].file_path.endswith("ui/view.py")
        options = CheckOptions(allow_unparsable_files=True)
        assert _ui_must_not_reach_db(root).in_folder("**/db/**").check(options) == []

    def test_a_file_that_does_not_parse_behind_a_forbidden_file_is_not_reported(self, tmp_path):
        root = _write(
            tmp_path,
            {
                "ui/view.py": "import db.repo\n",
                "db/repo.py": "import broken\n",
                "broken.py": "def broken(:\n",
            },
        )

        violations = _ui_must_not_reach_db(root).in_folder("**/db/**").check()

        assert [type(v) for v in violations] == [ViolatingTransitiveFileDependency]
        assert _chains(root, violations) == [["ui/view.py:1 -> db/repo.py"]]

    def test_a_checked_file_that_is_forbidden_too_is_not_reported_for_reaching_itself(
        self, tmp_path
    ):
        root = _write(
            tmp_path,
            {
                "helpers.py": "import legacy.a\nimport legacy.b\n",
                "legacy/a.py": "import helpers\n",
                "legacy/b.py": "",
            },
        )
        rule = (
            project_files(root)
            .in_folder("legacy/**")
            .should_not()
            .transitively_depend_on_files()
            .in_folder("legacy/**")
        )

        # helpers.py is as near to legacy/a.py as to legacy/b.py.
        assert _chains(root, rule.check()) == [
            ["legacy/a.py:1 -> helpers.py", "helpers.py:2 -> legacy/b.py"]
        ]


class TestTransitiveSearch:
    def test_gathers_shortest_chains_from_projected_edges(self):
        def edge(source: str, target: str) -> ProjectedEdge:
            return ProjectedEdge(source_label=source, target_label=target)

        edges = [edge("ui", "x"), edge("x", "y"), edge("ui", "s"), edge("s", "db"), edge("x", "db")]

        search = search_transitive_dependencies(
            edges, ["ui"], lambda label: label == "ui", lambda label: label == "db"
        )

        assert [[e.target_label for e in v.chain] for v in search.violations] == [["x", "db"]]
        assert search.unknown_files == set()

    def test_reports_unknown_files_that_a_search_reaches(self):
        def edge(source: str, target: str) -> ProjectedEdge:
            return ProjectedEdge(source_label=source, target_label=target)

        search = search_transitive_dependencies(
            [edge("ui", "broken"), edge("other", "db")],
            ["ui"],
            lambda label: label == "ui",
            lambda label: label == "db",
            frozenset({"broken", "unreached"}),
        )

        assert search.violations == []
        assert search.unknown_files == {"broken"}

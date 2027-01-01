"""Tests for graph extraction."""

import ast
import glob
import importlib
import os
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from archunitpython.common.extraction.extract_graph import (
    _extract_imports,
    _find_python_files,
    _import_analysis_nodes,
    _normalize,
    _resolve_exclude_patterns,
    clear_graph_cache,
    extract_graph,
    extract_graph_for_sources,
)
from archunitpython.common.extraction.graph import Edge, ImportKind
from archunitpython.common.fluentapi.checkable import CheckOptions
from archunitpython.common.pattern_matching import matches_all_patterns
from archunitpython.common.regex_factory import RegexFactory

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures")
SAMPLE_PROJECT = os.path.join(FIXTURES_DIR, "sample_project")


@pytest.mark.parametrize(
    "source",
    [
        "import a, b\nfrom .c import d\n",
        '@decorate(__import__("decorator"))\n'
        'def f(x: __import__("annotation") = __import__("default")):\n'
        '    return [__import__("item") for x in values if __import__("guard")]\n',
        'class C(__import__("base"), metaclass=__import__("meta")):\n'
        '    value = lambda: __import__("lambda")\n',
        "value = f\"{__import__('embedded')}\"\n",
        "try:\n    import optional\nexcept ImportError:\n    import fallback\n"
        "if TYPE_CHECKING:\n    from typing import Any\n",
        'match value:\n    case {"x": x} if __import__("guard"):\n        import matched\n',
        'with __import__("context"):\n    import body\n',
    ],
)
def test_import_analysis_nodes_preserve_standard_walk_order(source):
    tree = ast.parse(source)
    expected = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Call, ast.If, ast.Try))
    ]
    assert _import_analysis_nodes(tree) == expected


_PRUNING_CASES = [
    "import a, b\nfrom .c import d\n",
    "try:\n    import optional\nexcept ImportError:\n    import fallback\n",
    "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from app import models\n",
    "import typing\nif typing.TYPE_CHECKING:\n    import app.models\n",
    'import importlib\nplugins = importlib.import_module("app.plugins")\n',
    'legacy = __import__("app.legacy")\n',
    'match value:\n    case {"x": x} if __import__("guard"):\n        import matched\n',
    'async def f():\n    async with __import__("context"):\n        import inner\n',
    'def f(x=__import__("default")) -> None:\n    import local\n',
    "class C:\n    import inside_class\n",
]
if sys.version_info >= (3, 11):
    _PRUNING_CASES.append("try:\n    import optional\nexcept* ImportError:\n    import fallback\n")


def test_pruned_walk_finds_the_same_imports_as_a_full_walk(tmp_path, monkeypatch):
    """`_import_analysis_nodes` must keep every node type the import finders read."""
    extraction = importlib.import_module("archunitpython.common.extraction.extract_graph")
    package = os.path.dirname(os.path.dirname(os.path.dirname(extraction.__file__)))
    paths = sorted(glob.glob(os.path.join(package, "**", "*.py"), recursive=True))
    paths += sorted(glob.glob(os.path.join(FIXTURES_DIR, "**", "*.py"), recursive=True))
    for index, source in enumerate(_PRUNING_CASES):
        case = tmp_path / f"case_{index}.py"
        case.write_text(source, encoding="utf-8")
        paths.append(str(case))

    pruned = [extraction._extract_located_imports(path) for path in paths]
    monkeypatch.setattr(extraction, "_import_analysis_nodes", lambda tree: list(ast.walk(tree)))
    full = [extraction._extract_located_imports(path) for path in paths]

    assert sum(map(len, full)) > 100
    assert pruned == full


def test_import_analysis_nodes_traverse_unknown_node_types():
    class FutureNode(ast.AST):
        _fields = ("body",)

    tree = FutureNode()
    tree.body = ast.parse('import a\n__import__("b")\n').body
    assert [type(node) for node in _import_analysis_nodes(tree)] == [ast.Import, ast.Call]


@pytest.mark.parametrize("extended_dependencies", [False, True])
@pytest.mark.parametrize("sibling_kind", ["module", "package"])
def test_sibling_with_shared_path_prefix_remains_external(
    tmp_path, sibling_kind, extended_dependencies
):
    project = tmp_path / "app"
    project.mkdir()
    source = project / "service.py"
    source.write_text("import app2\n", encoding="utf-8")
    if sibling_kind == "module":
        sibling_target = tmp_path / "app2.py"
    else:
        sibling = tmp_path / "app2"
        sibling.mkdir()
        sibling_target = sibling / "__init__.py"
    sibling_target.write_text("", encoding="utf-8")

    graph = extract_graph(
        str(project),
        options=CheckOptions(clear_cache=True, extended_dependencies=extended_dependencies),
    )

    # `app2` is outside the root `app`, although its path starts with the root's:
    # an external module, recorded under its name.
    assert [
        (edge.target, edge.external)
        for edge in graph
        if edge.source == _normalize(str(source)) and edge.target != edge.source
    ] == [("app2", True)]


def test_repeated_absolute_import_reuses_resolution_until_cache_clear(tmp_path, monkeypatch):
    extraction = importlib.import_module("archunitpython.common.extraction.extract_graph")
    target = tmp_path / "dependency.py"
    target.write_text("", encoding="utf-8")
    for source_name in ("a.py", "b.py"):
        (tmp_path / source_name).write_text("import dependency\n", encoding="utf-8")

    original_isfile = os.path.isfile
    target_probes = 0

    def counted_isfile(path):
        nonlocal target_probes
        if _normalize(str(path)) == _normalize(str(target)):
            target_probes += 1
        return original_isfile(path)

    monkeypatch.setattr(extraction.os.path, "isfile", counted_isfile)
    graph = extract_graph(str(tmp_path), options=CheckOptions(clear_cache=True))
    dependency_edges = [
        edge
        for edge in graph
        if edge.target == _normalize(str(target)) and edge.source != edge.target
    ]
    assert len(dependency_edges) == 2
    assert all(not edge.external for edge in dependency_edges)
    assert target_probes == 1

    extract_graph(str(tmp_path), options=CheckOptions(clear_cache=True))
    assert target_probes == 2


def test_absolute_resolution_cache_refreshes_when_target_appears(tmp_path):
    source = tmp_path / "service.py"
    source.write_text("import dependency\n", encoding="utf-8")

    before = extract_graph(str(tmp_path), options=CheckOptions(clear_cache=True))
    assert any(edge.target == "dependency" and edge.external for edge in before)

    target = tmp_path / "dependency.py"
    target.write_text("", encoding="utf-8")
    after = extract_graph(str(tmp_path), options=CheckOptions(clear_cache=True))
    assert any(
        edge.target == _normalize(str(target)) and not edge.external for edge in after
    )


def test_relative_resolution_is_source_specific_with_session_cache(tmp_path):
    expected_targets = set()
    for package_name in ("first", "second"):
        package = tmp_path / package_name
        package.mkdir()
        (package / "service.py").write_text("from . import dependency\n", encoding="utf-8")
        target = package / "dependency.py"
        target.write_text("", encoding="utf-8")
        expected_targets.add(_normalize(str(target)))

    graph = extract_graph(str(tmp_path), options=CheckOptions(clear_cache=True))
    actual_targets = {
        edge.target
        for edge in graph
        if edge.source.endswith("/service.py")
        and edge.source != edge.target
        and not edge.external
    }
    assert actual_targets == expected_targets


class TestFindPythonFiles:
    def test_finds_all_py_files(self):
        files = _find_python_files(SAMPLE_PROJECT, ["__pycache__"])
        filenames = {os.path.basename(f) for f in files}
        assert "__init__.py" in filenames
        assert "model.py" in filenames
        assert "service.py" in filenames
        assert "service_a.py" in filenames
        assert "service_b.py" in filenames
        assert "controller.py" in filenames
        assert "helpers.py" in filenames

    def test_excludes_pycache(self):
        files = _find_python_files(SAMPLE_PROJECT, ["__pycache__"])
        for f in files:
            assert "__pycache__" not in f


class TestExtractImports:
    def test_absolute_import(self):
        service_path = os.path.join(SAMPLE_PROJECT, "services", "service.py")
        imports = _extract_imports(service_path)
        modules = [m for m, _ in imports]
        assert "sample_project.models.model" in modules

    def test_relative_import(self):
        service_b_path = os.path.join(SAMPLE_PROJECT, "services", "service_b.py")
        imports = _extract_imports(service_b_path)
        kinds = {k for _, k in imports}
        assert ImportKind.RELATIVE_IMPORT in kinds

    def test_stdlib_import(self):
        helpers_path = os.path.join(SAMPLE_PROJECT, "utils", "helpers.py")
        imports = _extract_imports(helpers_path)
        modules = [m for m, _ in imports]
        assert "os" in modules
        assert "json" in modules

    def test_nonexistent_file(self):
        result = _extract_imports("/nonexistent/file.py")
        assert result == []

    def test_dynamic_import(self):
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()
        file_path = project_root / "loader.py"
        file_path.write_text(
            'def load():\n    return __import__("sample_project.models")\n',
            encoding="utf-8",
        )

        try:
            imports = _extract_imports(str(file_path))
            assert ("sample_project.models", ImportKind.DYNAMIC_IMPORT) in imports
        finally:
            shutil.rmtree(project_root, ignore_errors=True)

    def test_importlib_import_module(self):
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()
        file_path = project_root / "loader.py"
        file_path.write_text(
            "\n".join(
                [
                    "import importlib",
                    "",
                    "def load():",
                    '    return importlib.import_module("sample_project.models")',
                    "",
                ]
            ),
            encoding="utf-8",
        )

        try:
            imports = _extract_imports(str(file_path))
            assert ("sample_project.models", ImportKind.DYNAMIC_IMPORT) in imports
        finally:
            shutil.rmtree(project_root, ignore_errors=True)

    def test_conditional_import(self):
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()
        file_path = project_root / "loader.py"
        file_path.write_text(
            "\n".join(
                [
                    "try:",
                    "    import orjson",
                    "except ImportError:",
                    "    import json",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        try:
            imports = _extract_imports(str(file_path))
            assert ("orjson", ImportKind.CONDITIONAL_IMPORT) in imports
            assert ("json", ImportKind.CONDITIONAL_IMPORT) in imports
        finally:
            shutil.rmtree(project_root, ignore_errors=True)


class TestExtractGraph:
    def setup_method(self):
        clear_graph_cache()

    def test_returns_edges(self):
        graph = extract_graph(SAMPLE_PROJECT)
        assert isinstance(graph, list)
        assert len(graph) > 0
        assert all(isinstance(e, Edge) for e in graph)

    def test_self_referencing_edges(self):
        graph = extract_graph(SAMPLE_PROJECT)
        self_edges = [e for e in graph if e.source == e.target and not e.external]
        # Each .py file should have a self-edge
        py_files = _find_python_files(SAMPLE_PROJECT, ["__pycache__"])
        assert len(self_edges) >= len(py_files)

    def test_internal_edges_detected(self):
        graph = extract_graph(SAMPLE_PROJECT)
        internal_non_self = [e for e in graph if not e.external and e.source != e.target]
        assert len(internal_non_self) > 0

    def test_external_edges_detected(self):
        graph = extract_graph(SAMPLE_PROJECT)
        external = [e for e in graph if e.external]
        # helpers.py imports os, json, typing
        assert len(external) > 0

    def test_relative_import_resolved(self):
        graph = extract_graph(SAMPLE_PROJECT)
        service_b = _normalize(
            os.path.abspath(os.path.join(SAMPLE_PROJECT, "services", "service_b.py"))
        )
        service = _normalize(
            os.path.abspath(os.path.join(SAMPLE_PROJECT, "services", "service.py"))
        )
        # service_b imports from .service (relative)
        rel_edges = [
            e for e in graph if e.source == service_b and e.target == service and not e.external
        ]
        assert len(rel_edges) == 1

    def test_caching(self):
        graph1 = extract_graph(SAMPLE_PROJECT)
        graph2 = extract_graph(SAMPLE_PROJECT)
        assert graph1 is graph2  # Same object reference (cached)

    def test_cache_clear(self):
        graph1 = extract_graph(SAMPLE_PROJECT)
        graph2 = extract_graph(SAMPLE_PROJECT, options=CheckOptions(clear_cache=True))
        assert graph1 is not graph2  # Different objects after cache clear

    def test_partial_then_full_graph_preserves_all_edges(self):
        service_filter = [RegexFactory.folder_matcher("**/services*")]
        partial = extract_graph_for_sources(SAMPLE_PROJECT, service_filter)
        full = extract_graph(SAMPLE_PROJECT)

        assert partial == [
            edge for edge in full if matches_all_patterns(edge.source, service_filter)
        ]
        assert any("/models/" in edge.source for edge in full)

    def test_full_then_partial_graph_preserves_selected_edges(self):
        full = extract_graph(SAMPLE_PROJECT)
        service_filter = [RegexFactory.folder_matcher("**/services*")]
        partial = extract_graph_for_sources(SAMPLE_PROJECT, service_filter)

        assert partial == [
            edge for edge in full if matches_all_patterns(edge.source, service_filter)
        ]

    def test_multiple_source_filters_select_only_matching_files(self):
        filters = [
            RegexFactory.folder_matcher("**/services*"),
            RegexFactory.filename_matcher("service_b.py"),
        ]
        partial = extract_graph_for_sources(SAMPLE_PROJECT, filters)
        full = extract_graph(SAMPLE_PROJECT)

        assert partial == [edge for edge in full if matches_all_patterns(edge.source, filters)]
        assert partial
        assert {Path(edge.source).name for edge in partial} == {"service_b.py"}

    def test_no_source_filters_reuses_full_graph(self):
        full = extract_graph(SAMPLE_PROJECT)
        assert extract_graph_for_sources(SAMPLE_PROJECT, []) is full

    def test_partial_graph_refreshes_after_cache_clear(self, tmp_path):
        api = tmp_path / "api"
        api.mkdir()
        source = api / "endpoint.py"
        source.write_text("import infrastructure\n", encoding="utf-8")
        selected = [RegexFactory.folder_matcher("**/api*")]

        before = extract_graph_for_sources(str(tmp_path), selected)
        assert any(edge.external and edge.target == "infrastructure" for edge in before)

        infrastructure = tmp_path / "infrastructure.py"
        infrastructure.write_text("VALUE = 1\n", encoding="utf-8")
        after = extract_graph_for_sources(
            str(tmp_path), selected, options=CheckOptions(clear_cache=True)
        )
        assert any(
            not edge.external and edge.target == _normalize(str(infrastructure)) for edge in after
        )

    def test_selective_graph_preserves_namespace_and_import_kinds(self, tmp_path):
        api = tmp_path / "api"
        domain = tmp_path / "domain"
        api.mkdir()
        domain.mkdir()
        (domain / "model.py").write_text("VALUE = 1\n", encoding="utf-8")
        (domain / "types.py").write_text("VALUE = 2\n", encoding="utf-8")
        (domain / "optional.py").write_text("VALUE = 3\n", encoding="utf-8")
        (api / "consumer.py").write_text(
            "\n".join(
                [
                    "from typing import TYPE_CHECKING",
                    "from domain import model",
                    "if TYPE_CHECKING:",
                    "    from domain import types",
                    "try:",
                    "    from domain import optional",
                    "except ImportError:",
                    "    pass",
                    "import importlib",
                    'importlib.import_module("domain.model")',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        selected = [RegexFactory.folder_matcher("**/api*")]

        partial = extract_graph_for_sources(str(tmp_path), selected)
        full = extract_graph(str(tmp_path))
        assert partial == [edge for edge in full if matches_all_patterns(edge.source, selected)]
        assert any(
            edge.target.endswith("/domain/model.py") and not edge.external for edge in partial
        )
        assert any(edge.target.endswith("/domain/types.py") for edge in partial)
        assert any(edge.target.endswith("/domain/optional.py") for edge in partial)
        model_edges = [edge for edge in partial if edge.target.endswith("/domain/model.py")]
        assert len(model_edges) == 1
        assert set(model_edges[0].import_kinds) == {
            ImportKind.FROM_IMPORT,
            ImportKind.DYNAMIC_IMPORT,
        }
        optional_edges = [
            edge for edge in partial if edge.target.endswith("/domain/optional.py")
        ]
        assert ImportKind.CONDITIONAL_IMPORT in optional_edges[0].import_kinds

        ignore_types = CheckOptions(ignore_type_checking_imports=True)
        partial_without_types = extract_graph_for_sources(
            str(tmp_path), selected, options=ignore_types
        )
        full_without_types = extract_graph(str(tmp_path), options=ignore_types)
        assert partial_without_types == [
            edge for edge in full_without_types if matches_all_patterns(edge.source, selected)
        ]
        assert not any(edge.target.endswith("/domain/types.py") for edge in partial_without_types)

    def test_no_selected_sources_do_not_parse_imports(self, monkeypatch):
        def unexpected_parse(_path):
            raise AssertionError("Unselected files must not be parsed")

        extraction = importlib.import_module("archunitpython.common.extraction.extract_graph")
        monkeypatch.setattr(extraction, "_extract_located_imports", unexpected_parse)
        graph = extract_graph_for_sources(
            SAMPLE_PROJECT, [RegexFactory.folder_matcher("**/not_present*")]
        )
        assert graph == []

    def test_selective_graph_respects_archignore_for_targets(self, tmp_path):
        api = tmp_path / "api"
        domain = tmp_path / "domain"
        api.mkdir()
        domain.mkdir()
        (api / "consumer.py").write_text("from domain import model\n", encoding="utf-8")
        (domain / "model.py").write_text("VALUE = 1\n", encoding="utf-8")
        (tmp_path / ".archignore").write_text("domain/model.py\n", encoding="utf-8")
        selected = [RegexFactory.folder_matcher("**/api*")]

        partial = extract_graph_for_sources(str(tmp_path), selected)
        full = extract_graph(str(tmp_path))
        assert partial == [edge for edge in full if matches_all_patterns(edge.source, selected)]
        assert not any(
            edge.target == _normalize(str(domain / "model.py")) and not edge.external
            for edge in partial
        )

    def test_edge_has_import_kinds(self):
        graph = extract_graph(SAMPLE_PROJECT)
        edges_with_kinds = [e for e in graph if len(e.import_kinds) > 0]
        assert len(edges_with_kinds) > 0


class TestArchignore:
    def setup_method(self):
        clear_graph_cache()
        self._temp_dir = Path(__file__).resolve().parent / ".tmp" / f"project_{uuid4().hex}"
        self._temp_dir.mkdir(parents=True)

    def teardown_method(self):
        shutil.rmtree(self._temp_dir, ignore_errors=True)

    def _write(self, relative_path: str, content: str = "") -> None:
        path = self._temp_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_archignore_excludes_files_and_directories(self):
        self._write(
            ".archignore",
            "\n".join(
                [
                    "# Ignore generated architecture-test inputs",
                    "ignored.py",
                    "generated/",
                    "nested/*.py",
                    "/root_ignored.py",
                ]
            ),
        )
        self._write("keep.py")
        self._write("ignored.py")
        self._write("root_ignored.py")
        self._write("generated/generated.py")
        self._write("nested/ignored_nested.py")

        excludes = _resolve_exclude_patterns(str(self._temp_dir), ["__pycache__"])
        files = _find_python_files(str(self._temp_dir), excludes)
        relative_files = {
            Path(file_path).relative_to(self._temp_dir).as_posix() for file_path in files
        }

        assert relative_files == {"keep.py"}

    def test_archignore_paths_use_the_glob_syntax_of_rules(self):
        self._write(
            ".archignore",
            "\n".join(["**/fixtures/**", "migrations/*.py", "src/**/generated"]),
        )
        for relative_path in [
            "keep.py",
            "fixtures/top.py",
            "tests/fixtures/nested.py",
            "migrations/0001_initial.py",
            "migrations/archive/0000_old.py",
            "src/generated/a.py",
            "src/app/generated/b.py",
            "src/app/generated_not/c.py",
        ]:
            self._write(relative_path)

        excludes = _resolve_exclude_patterns(str(self._temp_dir), ["__pycache__"])
        files = _find_python_files(str(self._temp_dir), excludes)
        relative_files = {
            Path(file_path).relative_to(self._temp_dir).as_posix() for file_path in files
        }

        # `**` matches zero or more folders; `*` stays within one, as in .gitignore.
        assert relative_files == {
            "keep.py",
            "migrations/archive/0000_old.py",
            "src/app/generated_not/c.py",
        }

    @pytest.mark.parametrize("ignore_case", [False, True], ids=["posix", "windows"])
    def test_archignore_paths_ignore_case_where_names_do(self, monkeypatch, ignore_case):
        # Name patterns go through fnmatch, which ignores case on Windows; path
        # patterns do the same there.
        extraction = importlib.import_module("archunitpython.common.extraction.extract_graph")
        monkeypatch.setattr(extraction, "_IGNORE_CASE", ignore_case)
        self._write(".archignore", "Migrations/*.py\n")
        self._write("migrations/0001_initial.py")

        excludes = _resolve_exclude_patterns(str(self._temp_dir), ["__pycache__"])
        files = _find_python_files(str(self._temp_dir), excludes)

        assert (files == []) is ignore_case

    def test_explicit_file_excludes_survive_default_directory_shortcut(self):
        self._write("keep.py")
        self._write("manual.py")
        self._write("__pycache__/cached.py")

        files = _find_python_files(
            str(self._temp_dir), ["__pycache__", "manual.py"]
        )
        relative_files = {
            Path(file_path).relative_to(self._temp_dir).as_posix() for file_path in files
        }
        assert relative_files == {"keep.py"}

    def test_archignore_ignored_files_are_not_dependency_targets(self):
        self._write(".archignore", "ignored.py\n")
        self._write("keep.py", "import ignored\n")
        self._write("ignored.py", "VALUE = 1\n")

        graph = extract_graph(str(self._temp_dir))
        targets = {edge.target for edge in graph}

        ignored_path = _normalize(str((self._temp_dir / "ignored.py").resolve()))
        assert ignored_path not in targets

    def test_archignore_with_invalid_utf8_bytes_does_not_abort_extraction(self):
        (self._temp_dir / ".archignore").write_bytes(b"ignored.py\n\xff\n")
        self._write("keep.py")
        self._write("ignored.py")

        graph = extract_graph(str(self._temp_dir))
        sources = {edge.source for edge in graph}

        keep_path = _normalize(str((self._temp_dir / "keep.py").resolve()))
        ignored_path = _normalize(str((self._temp_dir / "ignored.py").resolve()))
        assert keep_path in sources
        assert ignored_path not in sources


class TestTypeCheckingImportHandling:
    def setup_method(self):
        clear_graph_cache()

    def _build_type_checking_project(self) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()

        package_dir = project_root / "sample_project"
        package_dir.mkdir(parents=True, exist_ok=True)

        (package_dir / "__init__.py").write_text("", encoding="utf-8")
        (package_dir / "models.py").write_text(
            "class User:\n    pass\n",
            encoding="utf-8",
        )
        (package_dir / "service.py").write_text(
            "\n".join(
                [
                    "from typing import TYPE_CHECKING",
                    "",
                    "if TYPE_CHECKING:",
                    "    from sample_project.models import User",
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

    def test_type_checking_imports_included_by_default(self):
        project_root = self._build_type_checking_project()

        graph = extract_graph(project_root)
        models_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "models.py")
        ).replace("\\", "/")
        service_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "service.py")
        ).replace("\\", "/")

        edges = [
            edge for edge in graph if edge.source == service_path and edge.target == models_path
        ]
        assert len(edges) == 1
        assert ImportKind.TYPE_IMPORT in edges[0].import_kinds

    def test_type_checking_imports_can_be_ignored(self):
        project_root = self._build_type_checking_project()

        graph = extract_graph(
            project_root,
            options=CheckOptions(ignore_type_checking_imports=True),
        )
        models_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "models.py")
        ).replace("\\", "/")
        service_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "service.py")
        ).replace("\\", "/")

        edges = [
            edge for edge in graph if edge.source == service_path and edge.target == models_path
        ]
        assert edges == []

    def test_cache_key_includes_type_checking_option(self):
        project_root = self._build_type_checking_project()

        default_graph = extract_graph(project_root)
        filtered_graph = extract_graph(
            project_root,
            options=CheckOptions(ignore_type_checking_imports=True),
        )

        assert default_graph is not filtered_graph
        assert len(default_graph) > len(filtered_graph)


class TestDynamicImportGraphHandling:
    def setup_method(self):
        clear_graph_cache()

    def _build_dynamic_project(self) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()

        package_dir = project_root / "sample_project"
        package_dir.mkdir(parents=True, exist_ok=True)

        (package_dir / "__init__.py").write_text("", encoding="utf-8")
        (package_dir / "models.py").write_text(
            "class User:\n    pass\n",
            encoding="utf-8",
        )
        (package_dir / "loader.py").write_text(
            "\n".join(
                [
                    "def load_model():",
                    '    return __import__("sample_project.models")',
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

    def test_dynamic_import_resolves_to_internal_edge(self):
        project_root = self._build_dynamic_project()

        graph = extract_graph(project_root)
        models_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "models.py")
        ).replace("\\", "/")
        loader_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "loader.py")
        ).replace("\\", "/")

        edges = [
            edge for edge in graph if edge.source == loader_path and edge.target == models_path
        ]
        assert len(edges) == 1
        assert ImportKind.DYNAMIC_IMPORT in edges[0].import_kinds


class TestNamespacePackageGraphHandling:
    def setup_method(self):
        clear_graph_cache()

    def _build_namespace_project(
        self,
        service_source: str,
        *,
        domain_modules: tuple[str, ...] = ("model",),
    ) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"

        domain_dir = project_root / "namespace_pkg" / "domain"
        services_dir = project_root / "namespace_pkg" / "services"
        domain_dir.mkdir(parents=True)
        services_dir.mkdir(parents=True)

        for module in domain_modules:
            (domain_dir / f"{module}.py").write_text(
                "class User:\n    pass\n",
                encoding="utf-8",
            )
        (services_dir / "service.py").write_text(service_source, encoding="utf-8")

        self._temp_dir = project_root
        return str(project_root)

    def teardown_method(self):
        temp_dir = getattr(self, "_temp_dir", None)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _service_to_model_edges(self, project_root: str) -> list[Edge]:
        graph = extract_graph(project_root)
        model_path = os.path.abspath(
            os.path.join(project_root, "namespace_pkg", "domain", "model.py")
        ).replace("\\", "/")
        service_path = os.path.abspath(
            os.path.join(project_root, "namespace_pkg", "services", "service.py")
        ).replace("\\", "/")
        return [edge for edge in graph if edge.source == service_path and edge.target == model_path]

    def _service_edges(self, project_root: str) -> list[Edge]:
        graph = extract_graph(project_root)
        service_path = os.path.abspath(
            os.path.join(project_root, "namespace_pkg", "services", "service.py")
        ).replace("\\", "/")
        return [
            edge for edge in graph if edge.source == service_path and edge.target != service_path
        ]

    def test_absolute_from_import_resolves_namespace_package_submodule(self):
        project_root = self._build_namespace_project("from namespace_pkg.domain import model\n")

        edges = self._service_to_model_edges(project_root)

        assert len(edges) == 1
        assert edges[0].external is False
        assert ImportKind.FROM_IMPORT in edges[0].import_kinds

    def test_relative_from_import_resolves_namespace_package_submodule(self):
        project_root = self._build_namespace_project("from ..domain import model\n")

        edges = self._service_to_model_edges(project_root)

        assert len(edges) == 1
        assert edges[0].external is False
        assert ImportKind.RELATIVE_IMPORT in edges[0].import_kinds

    def test_mixed_aliases_preserve_internal_and_external_edges(self):
        project_root = self._build_namespace_project(
            "from namespace_pkg.domain import model, remote_model\n"
        )

        edges = self._service_edges(project_root)
        model_path = os.path.abspath(
            os.path.join(project_root, "namespace_pkg", "domain", "model.py")
        ).replace("\\", "/")

        assert any(edge.target == model_path and not edge.external for edge in edges)
        assert any(
            edge.target == "namespace_pkg.domain.remote_model" and edge.external for edge in edges
        )

    def test_multiple_internal_aliases_resolve_to_each_submodule(self):
        project_root = self._build_namespace_project(
            "from namespace_pkg.domain import model, audit_model\n",
            domain_modules=("model", "audit_model"),
        )

        internal_targets = {
            edge.target for edge in self._service_edges(project_root) if not edge.external
        }
        expected_targets = {
            os.path.abspath(
                os.path.join(project_root, "namespace_pkg", "domain", f"{module}.py")
            ).replace("\\", "/")
            for module in ("model", "audit_model")
        }

        assert internal_targets == expected_targets

    def test_all_external_aliases_keep_original_base_edge(self):
        project_root = self._build_namespace_project("from vendor_sdk import Client, Config\n")

        external_targets = {
            edge.target for edge in self._service_edges(project_root) if edge.external
        }

        assert external_targets == {"vendor_sdk"}

    def test_as_alias_uses_original_submodule_name(self):
        project_root = self._build_namespace_project(
            "from namespace_pkg.domain import model as domain_model\n"
        )

        assert len(self._service_to_model_edges(project_root)) == 1

    def test_relative_mixed_aliases_preserve_unresolved_edge(self):
        project_root = self._build_namespace_project("from ..domain import model, remote_model\n")

        edges = self._service_edges(project_root)
        unresolved_path = os.path.abspath(
            os.path.join(project_root, "namespace_pkg", "domain", "remote_model.py")
        ).replace("\\", "/")

        assert len(self._service_to_model_edges(project_root)) == 1
        assert any(edge.target == unresolved_path and edge.external for edge in edges)

    def test_archignore_suppresses_resolved_namespace_target(self):
        project_root = self._build_namespace_project("from namespace_pkg.domain import model\n")
        Path(project_root, ".archignore").write_text(
            "namespace_pkg/domain/model.py\n",
            encoding="utf-8",
        )

        assert self._service_to_model_edges(project_root) == []


class TestConditionalImportGraphHandling:
    def setup_method(self):
        clear_graph_cache()

    def _build_conditional_project(
        self,
        service_source: str | None = None,
        *,
        service_subdirectory: str | None = None,
        package_init_source: str = "",
    ) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()

        package_dir = project_root / "sample_project"
        package_dir.mkdir(parents=True, exist_ok=True)

        (package_dir / "__init__.py").write_text(
            package_init_source,
            encoding="utf-8",
        )
        (package_dir / "fast_model.py").write_text(
            "class FastUser:\n    pass\n",
            encoding="utf-8",
        )
        (package_dir / "fallback_model.py").write_text(
            "class FallbackUser:\n    pass\n",
            encoding="utf-8",
        )
        if service_source is None:
            service_source = "\n".join(
                [
                    "try:",
                    "    from sample_project.fast_model import FastUser",
                    "except ImportError:",
                    "    from sample_project.fallback_model import FallbackUser",
                    "",
                ]
            )

        service_dir = package_dir
        if service_subdirectory is not None:
            service_dir = package_dir / service_subdirectory
            service_dir.mkdir()
            (service_dir / "__init__.py").write_text("", encoding="utf-8")
        (service_dir / "service.py").write_text(service_source, encoding="utf-8")
        self._service_subdirectory = service_subdirectory
        self._temp_dir = project_root
        return str(project_root)

    def teardown_method(self):
        temp_dir = getattr(self, "_temp_dir", None)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_import_error_fallback_imports_are_marked_conditional(self):
        project_root = self._build_conditional_project()

        graph = extract_graph(project_root)
        service_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "service.py")
        ).replace("\\", "/")
        target_paths = {
            os.path.abspath(os.path.join(project_root, "sample_project", "fast_model.py")).replace(
                "\\", "/"
            ),
            os.path.abspath(
                os.path.join(project_root, "sample_project", "fallback_model.py")
            ).replace("\\", "/"),
        }

        edges = [
            edge for edge in graph if edge.source == service_path and edge.target in target_paths
        ]

        assert len(edges) == 2
        assert all(edge.external is False for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.FROM_IMPORT in edge.import_kinds for edge in edges)

    def _conditional_edges(self, project_root: str) -> list[Edge]:
        service_parts = [project_root, "sample_project"]
        service_subdirectory = getattr(self, "_service_subdirectory", None)
        if service_subdirectory is not None:
            service_parts.append(service_subdirectory)
        service_parts.append("service.py")
        service_path = os.path.abspath(os.path.join(*service_parts)).replace("\\", "/")
        return [
            edge
            for edge in extract_graph(project_root)
            if edge.source == service_path and edge.target != service_path
        ]

    def test_relative_fallback_imports_resolve_sibling_modules(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from . import fast_model",
                    "except ImportError:",
                    "    from . import fallback_model",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)
        target_paths = {
            os.path.abspath(os.path.join(project_root, "sample_project", module)).replace("\\", "/")
            for module in ("fast_model.py", "fallback_model.py")
        }

        assert {edge.target for edge in edges if not edge.external} == target_paths
        assert all(ImportKind.RELATIVE_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)
        assert not any(edge.target.endswith("/__init__.py") for edge in edges)

    def test_conditional_relative_import_resolves_multiple_aliased_modules(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from . import fast_model as selected, fallback_model",
                    "except ImportError:",
                    "    pass",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)
        target_paths = {
            os.path.abspath(os.path.join(project_root, "sample_project", module)).replace("\\", "/")
            for module in ("fast_model.py", "fallback_model.py")
        }

        assert {edge.target for edge in edges if not edge.external} == target_paths
        assert all(ImportKind.RELATIVE_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)

    def test_regular_relative_import_resolves_without_conditional_kind(self):
        project_root = self._build_conditional_project("from . import fast_model\n")

        model_edges = [
            edge
            for edge in self._conditional_edges(project_root)
            if edge.target.endswith("/fast_model.py")
        ]

        assert len(model_edges) == 1
        assert ImportKind.RELATIVE_IMPORT in model_edges[0].import_kinds
        assert ImportKind.CONDITIONAL_IMPORT not in model_edges[0].import_kinds

    def test_relative_import_of_package_attribute_uses_package_init(self):
        project_root = self._build_conditional_project(
            "from . import VERSION\n",
            package_init_source='VERSION = "1.0"\n',
        )

        edges = self._conditional_edges(project_root)

        assert len(edges) == 1
        assert edges[0].target.endswith("/sample_project/__init__.py")
        assert edges[0].external is False
        assert edges[0].import_kinds == (ImportKind.RELATIVE_IMPORT,)
        assert not edges[0].target.endswith("/VERSION.py")

    def test_conditional_relative_import_resolves_module_and_package_attribute(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from . import fast_model, VERSION",
                    "except ImportError:",
                    "    pass",
                    "",
                ]
            ),
            package_init_source='VERSION = "1.0"\n',
        )

        edges = self._conditional_edges(project_root)
        target_paths = {
            os.path.abspath(os.path.join(project_root, "sample_project", target)).replace("\\", "/")
            for target in ("fast_model.py", "__init__.py")
        }

        assert {edge.target for edge in edges} == target_paths
        assert all(edge.external is False for edge in edges)
        assert all(ImportKind.RELATIVE_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)
        assert not any(edge.target.endswith("/VERSION.py") for edge in edges)

    def test_parent_relative_fallback_imports_resolve_modules(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from .. import fast_model",
                    "except ImportError:",
                    "    from .. import fallback_model",
                    "",
                ]
            ),
            service_subdirectory="feature",
        )

        edges = self._conditional_edges(project_root)
        target_paths = {
            os.path.abspath(os.path.join(project_root, "sample_project", module)).replace("\\", "/")
            for module in ("fast_model.py", "fallback_model.py")
        }

        assert {edge.target for edge in edges if not edge.external} == target_paths
        assert all(ImportKind.RELATIVE_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)

    def test_module_not_found_error_marks_fallback_conditional(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from . import fast_model",
                    "except ModuleNotFoundError:",
                    "    from . import fallback_model",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)

        assert len(edges) == 2
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)

    def test_tuple_handler_marks_import_fallback_conditional(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from . import fast_model",
                    "except (ImportError, OSError):",
                    "    from . import fallback_model",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)

        assert len(edges) == 2
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in edges)

    def test_non_import_error_handler_does_not_mark_imports_conditional(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "try:",
                    "    from sample_project.fast_model import FastUser",
                    "except OSError:",
                    "    from sample_project.fallback_model import FallbackUser",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)

        assert len(edges) == 2
        assert all(ImportKind.FROM_IMPORT in edge.import_kinds for edge in edges)
        assert all(ImportKind.CONDITIONAL_IMPORT not in edge.import_kinds for edge in edges)

    def test_conditional_dynamic_import_retains_dynamic_kind(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "import importlib",
                    "",
                    "try:",
                    '    importlib.import_module("sample_project.fast_model")',
                    "except ImportError:",
                    '    importlib.import_module("sample_project.fallback_model")',
                    "",
                ]
            )
        )

        internal_edges = [
            edge for edge in self._conditional_edges(project_root) if not edge.external
        ]

        assert len(internal_edges) == 2
        assert all(ImportKind.CONDITIONAL_IMPORT in edge.import_kinds for edge in internal_edges)
        assert all(ImportKind.DYNAMIC_IMPORT in edge.import_kinds for edge in internal_edges)

    def test_type_checking_import_takes_precedence_over_conditional_context(self):
        project_root = self._build_conditional_project(
            "\n".join(
                [
                    "from typing import TYPE_CHECKING",
                    "",
                    "try:",
                    "    if TYPE_CHECKING:",
                    "        from . import fast_model",
                    "except ImportError:",
                    "    pass",
                    "",
                ]
            )
        )

        edges = self._conditional_edges(project_root)
        model_edges = [edge for edge in edges if edge.target.endswith("/fast_model.py")]

        assert len(model_edges) == 1
        assert ImportKind.TYPE_IMPORT in model_edges[0].import_kinds
        assert ImportKind.CONDITIONAL_IMPORT not in model_edges[0].import_kinds

        ignored_graph = extract_graph(
            project_root,
            options=CheckOptions(
                clear_cache=True,
                ignore_type_checking_imports=True,
            ),
        )
        assert not any(
            edge.source.endswith("/service.py") and edge.target.endswith("/fast_model.py")
            for edge in ignored_graph
        )


@pytest.mark.skipif(sys.version_info < (3, 11), reason="except* needs Python 3.11 or newer")
class TestExceptStarConditionalImports:
    """``try``/``except*`` blocks parse to ``ast.TryStar`` instead of ``ast.Try``."""

    def setup_method(self):
        clear_graph_cache()

    def teardown_method(self):
        temp_dir = getattr(self, "_temp_dir", None)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _edges(self, service_source: str) -> dict[str, Edge]:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        self._temp_dir = project_root
        package_dir = project_root / "sample_project"
        package_dir.mkdir(parents=True)
        (package_dir / "__init__.py").write_text("", encoding="utf-8")
        (package_dir / "fast_model.py").write_text("class FastUser:\n    pass\n", encoding="utf-8")
        (package_dir / "fallback_model.py").write_text(
            "class FallbackUser:\n    pass\n", encoding="utf-8"
        )
        (package_dir / "service.py").write_text(service_source, encoding="utf-8")

        service_path = os.path.abspath(package_dir / "service.py").replace("\\", "/")
        return {
            os.path.basename(edge.target) if not edge.external else edge.target: edge
            for edge in extract_graph(str(project_root))
            if edge.source == service_path and edge.target != service_path
        }

    @pytest.mark.parametrize("exception_name", ["ImportError", "ModuleNotFoundError"])
    def test_import_error_except_star_marks_imports_conditional(self, exception_name):
        edges = self._edges(
            "\n".join(
                [
                    "try:",
                    "    from sample_project.fast_model import FastUser",
                    f"except* {exception_name}:",
                    "    from sample_project.fallback_model import FallbackUser",
                    "",
                ]
            )
        )

        assert set(edges) == {"fast_model.py", "fallback_model.py"}
        for edge in edges.values():
            assert ImportKind.CONDITIONAL_IMPORT in edge.import_kinds
            assert ImportKind.FROM_IMPORT in edge.import_kinds

    def test_other_except_star_handler_is_not_conditional(self):
        edges = self._edges(
            "\n".join(
                [
                    "try:",
                    "    from sample_project.fast_model import FastUser",
                    "except* ValueError:",
                    "    from sample_project.fallback_model import FallbackUser",
                    "",
                ]
            )
        )

        assert set(edges) == {"fast_model.py", "fallback_model.py"}
        for edge in edges.values():
            assert ImportKind.CONDITIONAL_IMPORT not in edge.import_kinds

    def test_mixed_except_star_handlers_only_mark_the_import_error_handler(self):
        edges = self._edges(
            "\n".join(
                [
                    "try:",
                    "    from sample_project.fast_model import FastUser",
                    "except* ImportError:",
                    "    from sample_project.fallback_model import FallbackUser",
                    "except* ValueError:",
                    "    import json",
                    "finally:",
                    "    import os",
                    "",
                ]
            )
        )

        assert ImportKind.CONDITIONAL_IMPORT in edges["fast_model.py"].import_kinds
        assert ImportKind.CONDITIONAL_IMPORT in edges["fallback_model.py"].import_kinds
        assert ImportKind.CONDITIONAL_IMPORT not in edges["json"].import_kinds
        assert ImportKind.CONDITIONAL_IMPORT not in edges["os"].import_kinds


class TestIgnoreDirectives:
    def setup_method(self):
        clear_graph_cache()

    def _build_project(self, service_source: str) -> str:
        temp_root = Path(__file__).resolve().parent / ".tmp"
        temp_root.mkdir(exist_ok=True)
        project_root = temp_root / f"project_{uuid4().hex}"
        project_root.mkdir()

        package_dir = project_root / "sample_project"
        package_dir.mkdir(parents=True, exist_ok=True)

        (package_dir / "__init__.py").write_text("", encoding="utf-8")
        (package_dir / "models.py").write_text(
            "class User:\n    pass\n",
            encoding="utf-8",
        )
        (package_dir / "service.py").write_text(service_source, encoding="utf-8")
        self._temp_dir = project_root
        return str(project_root)

    def teardown_method(self):
        temp_dir = getattr(self, "_temp_dir", None)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _service_to_model_edges(self, project_root: str) -> list[Edge]:
        graph = extract_graph(project_root)
        models_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "models.py")
        ).replace("\\", "/")
        service_path = os.path.abspath(
            os.path.join(project_root, "sample_project", "service.py")
        ).replace("\\", "/")
        return [
            edge for edge in graph if edge.source == service_path and edge.target == models_path
        ]

    def test_inline_ignore_directive_removes_import_edge(self):
        project_root = self._build_project(
            "from sample_project.models import User  # archunit: ignore\n"
        )

        assert self._service_to_model_edges(project_root) == []

    def test_standalone_ignore_directive_removes_next_import_edge(self):
        project_root = self._build_project(
            "# archunit: ignore\nfrom sample_project.models import User\n"
        )

        assert self._service_to_model_edges(project_root) == []

    def test_module_scoped_ignore_only_removes_matching_import(self):
        project_root = self._build_project(
            "# archunit: ignore other.module\nfrom sample_project.models import User\n"
        )

        assert len(self._service_to_model_edges(project_root)) == 1


class TestEdgeModel:
    def test_edge_frozen(self):
        edge = Edge(source="a.py", target="b.py", external=False)
        with pytest.raises(AttributeError):
            edge.source = "c.py"  # type: ignore[misc]

    def test_edge_equality(self):
        e1 = Edge(source="a.py", target="b.py", external=False)
        e2 = Edge(source="a.py", target="b.py", external=False)
        assert e1 == e2

    def test_edge_with_import_kinds(self):
        edge = Edge(
            source="a.py",
            target="b.py",
            external=False,
            import_kinds=(ImportKind.IMPORT, ImportKind.FROM_IMPORT),
        )
        assert len(edge.import_kinds) == 2


class TestImportKind:
    def test_all_kinds_exist(self):
        assert ImportKind.IMPORT.value == "import"
        assert ImportKind.FROM_IMPORT.value == "from_import"
        assert ImportKind.RELATIVE_IMPORT.value == "relative"
        assert ImportKind.DYNAMIC_IMPORT.value == "dynamic"
        assert ImportKind.TYPE_IMPORT.value == "type"
        assert ImportKind.CONDITIONAL_IMPORT.value == "conditional"

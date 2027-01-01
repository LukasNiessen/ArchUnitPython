"""Tests for import locations and for the dependency forms the extractor finds.

Locations are recorded by default. Most dependency forms here are found only with
``CheckOptions(extended_dependencies=True)``; ``TestDefaultDependencies`` pins what
the default analysis finds.
"""

import os
import sys
import threading
import warnings

import pytest

from archunitpython import CheckOptions, project_files
from archunitpython.common.extraction.extract_graph import (
    _extract_imports,
    clear_graph_cache,
    extract_graph,
)
from archunitpython.common.extraction.graph import ImportKind, ImportLocation
from archunitpython.common.extraction.source import parse_source
from archunitpython.files.assertion.cycle_free import ViolatingCycle

DB_MODULE = "import requests\n\n\ndef query():\n    return 1\n\n\nclass Repo:\n    pass\n"

EXTENDED = CheckOptions(extended_dependencies=True)


@pytest.fixture
def project(tmp_path):
    """A project with the package app.db (module app/db/db.py) and a file to write."""
    clear_graph_cache()
    for relative_path, content in {
        "app/__init__.py": "",
        "app/db/__init__.py": "",
        "app/db/db.py": DB_MODULE,
        "app/ui/__init__.py": "",
    }.items():
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    yield tmp_path
    clear_graph_cache()


def write(root, relative_path, content):
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def edges_from(root, relative_path, options=None):
    graph = extract_graph(str(root), options=options)
    source = str(root / relative_path).replace("\\", "/")
    return {
        edge.target.removeprefix(str(root).replace("\\", "/") + "/"): edge
        for edge in graph
        if edge.source == source and edge.target != source
    }


class TestImportLocations:
    def test_statement_has_position_and_source_text(self, project):
        write(project, "app/ui/view.py", "import os\nfrom app.db.db import query  # the db\n")

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(2, 1, "from app.db.db import query"),)

    def test_columns_count_characters_not_bytes(self, project):
        write(project, "app/ui/view.py", 'x = "äö😀"; import app.db.db\n')

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 12, "import app.db.db"),)

    def test_multiline_import_is_one_line(self, project):
        write(project, "app/ui/view.py", "from app.db.db import (\n    query,\n    Repo,\n)\n")

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 1, "from app.db.db import (query, Repo,)"),)

    def test_comments_inside_an_import_are_dropped(self, project):
        write(
            project,
            "app/ui/view.py",
            "from app.db.db import (  # data access\n    query,  # reads\n    Repo,\n)\n",
        )

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 1, "from app.db.db import (query, Repo,)"),)

    @pytest.mark.parametrize(
        ("source", "target", "location"),
        [
            # A trailing comma is kept: `("db",)` is a tuple, `("db")` a string.
            (
                '__import__(\n    "app.db",\n    fromlist=("db",),\n)\n',
                "app/db/__init__.py",
                ImportLocation(1, 1, '__import__("app.db", fromlist=("db",),)'),
            ),
            # The comment is dropped, the quotes are kept.
            (
                "import importlib\nm = importlib.import_module(\n    'app.db.db'  # the db\n)\n",
                "app/db/db.py",
                ImportLocation(2, 5, "importlib.import_module('app.db.db')"),
            ),
            (
                "import importlib\nm = (importlib\n     .import_module('app.db.db'))\n",
                "app/db/db.py",
                ImportLocation(2, 6, "importlib.import_module('app.db.db')"),
            ),
        ],
        ids=["trailing comma", "comment", "line break before a dot"],
    )
    def test_multiline_calls_are_one_line_as_written(self, project, source, target, location):
        write(project, "app/ui/view.py", source)

        edge = edges_from(project, "app/ui/view.py")[target]

        assert edge.locations == (location,)

    @pytest.mark.parametrize("options", [None, EXTENDED], ids=["default", "extended"])
    def test_file_with_a_byte_order_mark_is_analysed(self, project, options):
        # Editors on Windows often save UTF-8 with a byte order mark; Python runs it.
        (project / "app/ui/view.py").write_bytes(b"\xef\xbb\xbfimport app.db.db\n")

        edge = edges_from(project, "app/ui/view.py", options)["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 1, "import app.db.db"),)

    def test_file_with_a_coding_declaration_is_decoded_with_it(self, project):
        (project / "app/ui/view.py").write_bytes(
            '# -*- coding: latin-1 -*-\nx = "\u00e9"; import app.db.db\n'.encode("latin-1")
        )

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(2, 10, "import app.db.db"),)

    @pytest.mark.parametrize("options", [None, EXTENDED], ids=["default", "extended"])
    def test_a_file_that_does_not_parse_is_marked_on_its_self_edge(self, project, options):
        write(project, "app/ui/view.py", "import app.db.db\n\ndef broken(:\n    pass\n")

        graph = extract_graph(str(project), options=options)

        view = str(project / "app/ui/view.py").replace("\\", "/")
        edges = [edge for edge in graph if edge.source == view]
        assert [edge.target for edge in edges] == [view]
        error = edges[0].parse_error
        assert error is not None
        assert error.message.startswith("SyntaxError: ")
        assert (error.line, error.column) == (3, 12)

    @pytest.mark.parametrize("options", [None, EXTENDED], ids=["default", "extended"])
    def test_a_file_the_parser_warns_about_is_analysed_when_warnings_are_errors(
        self, project, options
    ):
        # `"\d+"` is an invalid escape sequence: the file parses, with a warning.
        # pytest's `filterwarnings = ["error"]` would turn that warning into a
        # SyntaxError.
        source = 'import re\nimport app.db.db\n\nDIGITS = re.compile("\\d+")\n'
        write(project, "app/ui/view.py", source)

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            graph = extract_graph(str(project), options=options)

        view = str(project / "app/ui/view.py").replace("\\", "/")
        assert all(edge.parse_error is None for edge in graph if edge.source == view)
        assert "app/db/db.py" in edges_from(project, "app/ui/view.py", options)

    def test_parsing_in_several_threads_leaves_the_warning_filters_as_they_were(self, tmp_path):
        # catch_warnings() saves and restores the filters of the whole process: two
        # threads parsing at once must not leave its "ignore" filter behind.
        paths = []
        for index in range(5):
            path = tmp_path / f"m{index}.py"
            path.write_text("x = 1\n", encoding="utf-8")
            paths.append(str(path))

        def parse_all() -> None:
            for _ in range(100):
                for path in paths:
                    parse_source(path)

        interval = sys.getswitchinterval()
        with warnings.catch_warnings():
            warnings.simplefilter("default")
            before = list(warnings.filters)
            sys.setswitchinterval(1e-6)
            try:
                threads = [threading.Thread(target=parse_all) for _ in range(8)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
            finally:
                sys.setswitchinterval(interval)
            assert warnings.filters == before

    def test_file_with_an_unknown_coding_declaration_is_analysed_as_utf8(self, project):
        # Python would not import the file, but its imports are still analysed.
        write(project, "app/ui/view.py", "# -*- coding: no-such-codec -*-\nimport app.db.db\n")

        assert "app/db/db.py" in edges_from(project, "app/ui/view.py")

    def test_backslash_continuation_is_joined(self, project):
        write(project, "app/ui/view.py", "from app.db.db import \\\n    query\n")

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 1, "from app.db.db import query"),)

    def test_every_reference_to_the_same_file_is_kept(self, project):
        write(
            project,
            "app/ui/view.py",
            "import app.db.db\n\n\ndef load():\n    from app.db.db import query\n",
        )

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (
            ImportLocation(1, 1, "import app.db.db"),
            ImportLocation(5, 5, "from app.db.db import query"),
        )

    def test_dynamic_import_points_at_the_call(self, project):
        write(
            project,
            "app/ui/view.py",
            'import importlib\n\nm = importlib.import_module(\n    "app.db.db"\n)\n',
        )

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.locations == (ImportLocation(3, 5, 'importlib.import_module("app.db.db")'),)

    def test_self_edges_and_merged_kinds_keep_working(self, project):
        write(project, "app/ui/view.py", "import app.db.db\nfrom app.db.db import query\n")

        edge = edges_from(project, "app/ui/view.py")["app/db/db.py"]

        assert edge.import_kinds == (ImportKind.FROM_IMPORT, ImportKind.IMPORT)
        assert len(edge.locations) == 2


class TestSubmoduleImports:
    """Extended: `from package import name` depends on the submodule per name, else on
    __init__.py."""

    def test_from_package_import_module_depends_on_the_module_only(self, project):
        write(project, "app/ui/view.py", "from app.db import db\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/db.py"}

    def test_same_dependency_as_importing_the_module_itself(self, project):
        write(project, "app/ui/view.py", "from app.db import db\n")
        write(project, "app/ui/other.py", "import app.db.db\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == set(
            edges_from(project, "app/ui/other.py", EXTENDED)
        )

    def test_relative_from_package_import_module(self, project):
        write(project, "app/ui/view.py", "from ..db import db\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/db.py"}

    def test_from_dot_import_sibling_module(self, project):
        write(project, "app/db/repo.py", "from . import db\n")

        assert set(edges_from(project, "app/db/repo.py", EXTENDED)) == {"app/db/db.py"}

    def test_from_dots_import_subpackage(self, project):
        write(project, "app/ui/view.py", "from .. import db\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/__init__.py"}

    def test_names_that_are_not_modules_depend_on_the_package_only(self, project):
        write(project, "app/db/__init__.py", "SETTING = 1\n")
        write(project, "app/ui/view.py", "from app.db import SETTING\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/__init__.py"}

    @pytest.mark.parametrize(
        "statement",
        ["from app.db import SETTING, OTHER", "from ..db import SETTING, OTHER"],
    )
    def test_several_package_attributes_are_one_dependency(self, project, statement):
        write(project, "app/db/__init__.py", "SETTING = 1\nOTHER = 2\n")
        write(project, "app/ui/view.py", statement + "\n")

        edges = edges_from(project, "app/ui/view.py", EXTENDED)

        assert set(edges) == {"app/db/__init__.py"}
        assert edges["app/db/__init__.py"].locations == (ImportLocation(1, 1, statement),)

    @pytest.mark.parametrize(
        ("statement", "targets"),
        [
            ("from app.db import db, SETTING", {"app/db/db.py", "app/db/__init__.py"}),
            ("from ..db import SETTING, db", {"app/db/__init__.py", "app/db/db.py"}),
            ("from .. import db, VERSION", {"app/db/__init__.py", "app/__init__.py"}),
        ],
    )
    def test_module_and_package_attribute_in_one_statement(self, project, statement, targets):
        write(project, "app/__init__.py", 'VERSION = "1"\n')
        write(project, "app/db/__init__.py", "SETTING = 1\n")
        write(project, "app/ui/view.py", statement + "\n")

        edges = edges_from(project, "app/ui/view.py", EXTENDED)

        assert set(edges) == targets
        for edge in edges.values():
            assert edge.locations == (ImportLocation(1, 1, statement),)

    def test_star_import_depends_on_the_package(self, project):
        write(project, "app/ui/view.py", "from app.db import *\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/__init__.py"}

    def test_names_from_a_module_are_not_resolved_as_submodules(self, project):
        write(project, "app/ui/view.py", "from app.db.db import query, Repo\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"app/db/db.py"}

    @pytest.mark.parametrize(
        ("relative_path", "statement"),
        [
            ("app/ui/view.py", "from app.models import User"),
            ("app/ui/view.py", "from ..models import User"),
            ("app/models/other.py", "from . import User"),
        ],
    )
    def test_names_match_modules_case_sensitively(
        self, project, monkeypatch, relative_path, statement
    ):
        # As on macOS and Windows, where app/models/User.py "is a file" when
        # app/models/user.py is; Python does not import it for `User`.
        isfile = os.path.isfile

        def case_insensitive_isfile(path):
            directory, name = os.path.split(path)
            entries = os.listdir(directory) if os.path.isdir(directory) else []
            return any(
                entry.lower() == name.lower() and isfile(os.path.join(directory, entry))
                for entry in entries
            )

        monkeypatch.setattr(os.path, "isfile", case_insensitive_isfile)
        write(project, "app/models/__init__.py", "from .user import User\n")
        write(project, "app/models/user.py", "class User:\n    pass\n")
        write(project, relative_path, statement + "\n")

        assert set(edges_from(project, relative_path, EXTENDED)) == {"app/models/__init__.py"}


DYNAMIC_IMPORTS = {
    "aliased importlib": 'import importlib as il\nil.import_module("app.db.db")\n',
    "aliased import_module": ('from importlib import import_module as im\nim("app.db.db")\n'),
    "name keyword": 'import importlib\nimportlib.import_module(name="app.db.db")\n',
    "relative with package": (
        'import importlib\nimportlib.import_module(".db", package="app.db")\n'
    ),
    "relative with __package__": (
        'import importlib\nimportlib.import_module("..db.db", __package__)\n'
    ),
    "builtins.__import__": 'import builtins\nbuiltins.__import__("app.db.db")\n',
    "importlib.__import__": 'import importlib\nimportlib.__import__("app.db.db")\n',
    "__import__ fromlist": '__import__("app.db", fromlist=["db"])\n',
    "__import__ level": '__import__("db.db", globals(), locals(), [], 2)\n',
    "runpy": 'import runpy\nrunpy.run_module("app.db.db")\n',
    "pkgutil": 'import pkgutil\npkgutil.resolve_name("app.db.db:query")\n',
}

SYS_MODULES_LOOKUPS = {
    "sys.modules": 'import sys\nsys.modules["app.db.db"]\n',
    "sys.modules.get": 'import sys\nsys.modules.get("app.db.db")\n',
    "from sys import modules": 'from sys import modules\nmodules["app.db.db"]\n',
}


class TestDynamicImports:
    """Extended: dynamic imports of a literal module name in more forms."""

    @pytest.mark.parametrize("source", DYNAMIC_IMPORTS.values(), ids=DYNAMIC_IMPORTS.keys())
    def test_literal_dynamic_imports_are_dependencies(self, project, source):
        write(project, "app/ui/view.py", source)

        edge = edges_from(project, "app/ui/view.py", EXTENDED)["app/db/db.py"]

        assert ImportKind.DYNAMIC_IMPORT in edge.import_kinds
        assert edge.locations[0].line == source.count("\n")

    @pytest.mark.parametrize("options", [None, EXTENDED], ids=["default", "extended"])
    @pytest.mark.parametrize("source", SYS_MODULES_LOOKUPS.values(), ids=SYS_MODULES_LOOKUPS.keys())
    def test_sys_modules_lookups_are_not_dependencies(self, project, source, options):
        # A lookup does not import anything; the module is there only if something
        # else imported it.
        write(project, "app/ui/view.py", source)

        assert set(edges_from(project, "app/ui/view.py", options)) == {"sys"}

    def test_relative_name_in_package_init_with_dunder_name(self, project):
        write(
            project,
            "app/db/__init__.py",
            'import importlib\nimportlib.import_module(".db", __name__)\n',
        )

        assert "app/db/db.py" in edges_from(project, "app/db/__init__.py", EXTENDED)

    @pytest.mark.parametrize("options", [None, EXTENDED], ids=["default", "extended"])
    @pytest.mark.parametrize(
        "source",
        [
            'import importlib\nname = "db"\nimportlib.import_module(f"app.db.{name}")\n',
            'import importlib\nimportlib.import_module(".db")\n',
            'import sys\nsys.modules["app.db.db"] = None\n',
        ],
        ids=["f-string", "relative without package", "sys.modules store"],
    )
    def test_names_unknown_before_runtime_are_not_guessed(self, project, source, options):
        write(project, "app/ui/view.py", source)

        assert "app/db/db.py" not in edges_from(project, "app/ui/view.py", options)


class TestAttributeReferences:
    """Extended: attribute chains through imported names."""

    def test_chain_through_an_imported_package_is_a_dependency(self, project):
        write(project, "app/ui/view.py", "import app\n\n\ndef run():\n    app.db.db.query()\n")

        edge = edges_from(project, "app/ui/view.py", EXTENDED)["app/db/db.py"]

        assert edge.locations == (ImportLocation(5, 5, "app.db.db.query"),)
        assert edge.import_kinds == (ImportKind.IMPORT,)

    def test_chain_through_a_from_import(self, project):
        write(project, "app/ui/view.py", "from app import db\n\nvalue = db.db.query()\n")

        edge = edges_from(project, "app/ui/view.py", EXTENDED)["app/db/db.py"]

        assert edge.locations == (ImportLocation(3, 9, "db.db.query"),)

    def test_target_of_an_import_statement_is_not_repeated(self, project):
        write(project, "app/ui/view.py", "import app.db.db\n\napp.db.db.query()\n")

        edge = edges_from(project, "app/ui/view.py", EXTENDED)["app/db/db.py"]

        assert edge.locations == (ImportLocation(1, 1, "import app.db.db"),)

    @pytest.mark.parametrize(
        "source",
        [
            "import app\napp = object()\napp.db.db.query()\n",
            "import app\n\n\ndef run(app):\n    return app.db.db.query()\n",
            "import app.db as x\nimport app.ui as x\nx.db.query()\n",
            "import app\napp.db.db.query()  # archunit: ignore\n",
        ],
        ids=["reassigned", "parameter", "conflicting imports", "ignored line"],
    )
    def test_names_that_may_mean_something_else_are_not_followed(self, project, source):
        write(project, "app/ui/view.py", source)

        assert "app/db/db.py" not in edges_from(project, "app/ui/view.py", EXTENDED)

    def test_chains_into_external_modules_add_nothing(self, project):
        write(project, "app/ui/view.py", "import os\n\nos.path.join('a', 'b')\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"os"}

    def test_long_chains_do_not_exhaust_the_recursion_limit(self, project):
        write(project, "app/ui/view.py", "import os\nx = os" + ".a" * 1500 + "()\n")

        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {"os"}

    def test_chains_in_type_checking_blocks_are_type_only(self, project):
        write(
            project,
            "app/ui/view.py",
            "from typing import TYPE_CHECKING\n\nimport app\n\nif TYPE_CHECKING:\n"
            "    Repo = app.db.db.Repo\n",
        )

        edge = edges_from(project, "app/ui/view.py", EXTENDED)["app/db/db.py"]
        assert edge.import_kinds == (ImportKind.TYPE_IMPORT,)

        clear_graph_cache()
        options = CheckOptions(ignore_type_checking_imports=True, extended_dependencies=True)
        assert "app/db/db.py" not in edges_from(project, "app/ui/view.py", options)

    def test_extract_imports_lists_import_statements_only(self, project):
        path = write(project, "app/ui/view.py", "import app\n\napp.db.db.query()\n")

        assert _extract_imports(str(path)) == [("app", ImportKind.IMPORT)]


class TestCyclesThroughFormerLoopholes:
    """Cycles that earlier versions missed; some need the extended dependencies."""

    def _cycles(self, root, options=EXTENDED):
        violations = project_files(str(root)).should().have_no_cycles().check(options)
        return [violation for violation in violations if isinstance(violation, ViolatingCycle)]

    def test_lazy_import_cycle(self, project):
        write(project, "app/a.py", "def load():\n    from app import b\n    return b\n")
        write(project, "app/b.py", "import app.a\n")

        assert len(self._cycles(project)) == 1

    def test_cycle_through_from_package_import_module(self, project):
        write(project, "app/a.py", "from app.pkg import b\n")
        write(project, "app/pkg/__init__.py", "")
        write(project, "app/pkg/b.py", "from app import a\n")

        assert len(self._cycles(project)) == 1

    def test_cycle_through_aliased_importlib(self, project):
        write(project, "app/a.py", 'import importlib as il\n\nb = il.import_module("app.b")\n')
        write(project, "app/b.py", "from app import a\n")

        assert len(self._cycles(project)) == 1

    @pytest.mark.parametrize(
        "files",
        [
            {
                "app/a.py": "def load():\n    from app import b\n    return b\n",
                "app/b.py": "import app.a\n",
            },
            {
                "app/a.py": "from app.pkg import b\n",
                "app/pkg/__init__.py": "",
                "app/pkg/b.py": "from app import a\n",
            },
            {
                "app/ring/__init__.py": "",
                "app/ring/ring1.py": "from app.ring import ring2\n",
                "app/ring/ring2.py": "from . import ring3\n",
                "app/ring/ring3.py": "import app.ring.ring4\n",
                "app/ring/ring4.py": "from app.ring.ring1 import one\n",
            },
        ],
        ids=["lazy import", "from package import module", "ring of mixed forms"],
    )
    def test_the_default_analysis_finds_cycles_through_from_package_import_module(
        self, project, files
    ):
        for relative_path, content in files.items():
            write(project, relative_path, content)

        assert len(self._cycles(project, options=None)) == 1

    def test_without_the_option_a_cycle_through_aliased_importlib_is_not_found(self, project):
        write(project, "app/a.py", 'import importlib as il\n\nb = il.import_module("app.b")\n')
        write(project, "app/b.py", "from app import a\n")

        assert self._cycles(project, options=None) == []

    def test_a_package_that_reexports_a_module_using_a_sibling_is_no_cycle(self, project):
        # service.py imports its sibling module through the package, which
        # re-exports service.py: no cycle, since service.py depends on
        # repository.py, not on the package's __init__.py.
        write(project, "shop/__init__.py", "")
        write(project, "shop/inventory/__init__.py", "from .service import InventoryService\n")
        write(project, "shop/inventory/repository.py", "STOCK = {}\n")
        write(
            project,
            "shop/inventory/service.py",
            "from shop.inventory import repository\n\n\nclass InventoryService:\n"
            "    repo = repository\n",
        )

        assert self._cycles(project, options=None) == []
        assert self._cycles(project) == []


class TestDefaultDependencies:
    """What the extractor finds without the extended dependencies."""

    @pytest.mark.parametrize(
        ("source", "targets"),
        [
            ('import importlib\nimportlib.import_module("app.db.db")\n', {"app/db/db.py"}),
            (
                'from importlib import import_module\nimport_module("app.db.db")\n',
                {"app/db/db.py"},
            ),
            ('import importlib as il\nil.import_module("app.db.db")\n', set()),
            ('import importlib\nimportlib.import_module(name="app.db.db")\n', set()),
            ('import importlib\nimportlib.import_module(".db", package="app.db")\n', set()),
        ],
        ids=["importlib", "import_module", "aliased", "name keyword", "relative"],
    )
    def test_importlib(self, project, source, targets):
        write(project, "app/ui/view.py", source)

        edges = edges_from(project, "app/ui/view.py")

        assert {target for target in edges if target.startswith("app/")} == targets
        assert "app/db/db.py" in edges_from(project, "app/ui/view.py", EXTENDED)

    @pytest.mark.parametrize(
        ("source", "targets"),
        [
            ('__import__("app.db.db")\n', {"app/db/db.py"}),
            ('__import__("app.db", fromlist=["db"])\n', {"app/db/__init__.py"}),
            ('import builtins\nbuiltins.__import__("app.db.db")\n', set()),
        ],
        ids=["__import__", "fromlist", "builtins"],
    )
    def test_dunder_import(self, project, source, targets):
        write(project, "app/ui/view.py", source)

        edges = edges_from(project, "app/ui/view.py")

        assert {target for target in edges if target.startswith("app/")} == targets
        assert "app/db/db.py" in edges_from(project, "app/ui/view.py", EXTENDED)

    def test_attribute_chain_is_not_followed(self, project):
        write(project, "app/ui/view.py", "import app\n\n\ndef run():\n    app.db.db.query()\n")

        assert set(edges_from(project, "app/ui/view.py")) == {"app/__init__.py"}
        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {
            "app/__init__.py",
            "app/db/db.py",
        }

    @pytest.mark.parametrize(
        ("statement", "targets"),
        [
            ("from app.db import db", {"app/db/db.py"}),
            ("from ..db import db", {"app/db/db.py"}),
            ("from app.db import db, SETTING", {"app/db/db.py", "app/db/__init__.py"}),
            ("from app.db import SETTING", {"app/db/__init__.py"}),
            ("from app.db import *", {"app/db/__init__.py"}),
        ],
    )
    def test_from_package_import_module_depends_on_the_module(self, project, statement, targets):
        # As for `import app.db.db`, and as import-linter and grimp count it.
        write(project, "app/db/__init__.py", "SETTING = 1\n")
        write(project, "app/ui/view.py", statement + "\n")

        edges = edges_from(project, "app/ui/view.py")

        assert set(edges) == targets
        for target in targets:
            assert edges[target].locations == (ImportLocation(1, 1, statement),)
        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == targets

    def test_from_package_import_subpackage_depends_on_the_subpackage(self, project):
        write(project, "app/ui/view.py", "from app import db\n")

        assert set(edges_from(project, "app/ui/view.py")) == {"app/db/__init__.py"}

    def test_from_package_import_matches_names_exactly(self, project):
        # On macOS and Windows a file named Db.py would also be found for `db`.
        write(project, "app/db/__init__.py", "Db = 1\n")
        write(project, "app/ui/view.py", "from app.db import Db\n")

        assert set(edges_from(project, "app/ui/view.py")) == {"app/db/__init__.py"}

    def test_options_do_not_share_cached_graphs(self, project):
        write(project, "app/ui/view.py", "import app\n\n\ndef run():\n    app.db.db.query()\n")

        assert set(edges_from(project, "app/ui/view.py")) == {"app/__init__.py"}
        assert set(edges_from(project, "app/ui/view.py", EXTENDED)) == {
            "app/__init__.py",
            "app/db/db.py",
        }
        assert set(edges_from(project, "app/ui/view.py")) == {"app/__init__.py"}

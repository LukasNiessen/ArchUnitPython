"""Plain-text goldens of complete failure messages, one per rule family.

The goldens use the default analysis; those that need the extended dependencies
(``CheckOptions(extended_dependencies=True)``) say so.
"""

import platform
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from archunitpython import (
    CheckOptions,
    Violation,
    assert_passes,
    format_violations,
    metrics,
    project_files,
    project_layers,
    project_slices,
)
from archunitpython.common.extraction import source
from archunitpython.common.extraction.extract_graph import clear_graph_cache

CLOSING_NOTE = (
    "Architecture rules record deliberate design decisions, so usually the right fix is to "
    "change the code. Edit, skip or loosen this rule only if your task includes that, or if "
    "you are sure the rule itself is wrong or outdated. Changing or working around a rule just "
    "to make the tests pass or to get unblocked is never the right fix."
)

EMPTY_TEST_GUIDANCE = (
    "     This check is deliberate: a rule that selects no files always passes and protects "
    "nothing.\n"
    "     Usually the pattern has a typo, or the files were moved or renamed.\n"
    "     If the selection is meant to be empty, or you have another clear reason, you can "
    "turn this check off with CheckOptions(allow_empty_tests=True)."
)

EXTENDED = CheckOptions(extended_dependencies=True)

PROJECT = {
    "app/__init__.py": "",
    "app/db/__init__.py": "",
    "app/db/db.py": "import requests\n\n\ndef query():\n    from app.ui.orders import OrderView\n\n"
    "    return OrderView\n",
    "app/services/__init__.py": "",
    "app/services/service.py": "import app\n\n\ndef run():\n    return app.ui.orders.OrderView()\n",
    "app/ui/__init__.py": "",
    "app/ui/admin.py": 'import importlib\n\nusers = importlib.import_module("app.db.db")\n',
    "app/ui/orders.py": "from app.db.db import query\n\n\nclass OrderView:\n    def a(self):\n"
    "        return 1\n\n    def b(self):\n        return 2\n",
    "diagram.puml": "@startuml\ncomponent [ui]\ncomponent [db]\ncomponent [services]\n"
    "[ui] --> [services]\n@enduml\n",
}


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    for relative_path, content in PROJECT.items():
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    clear_graph_cache()
    yield
    clear_graph_cache()


def failure(rule, options=None) -> str:
    with pytest.raises(AssertionError) as raised:
        assert_passes(rule, options, color=False)
    return str(raised.value)


# The regex each glob of these tests compiles to; the same on every Python version.
_COMPILED_GLOBS = {
    "**/ui": r"(?:^|/)(?:.*/)?ui\Z",
    "**/db": r"(?:^|/)(?:.*/)?db\Z",
    "**/legacy": r"(?:^|/)(?:.*/)?legacy\Z",
    "**/services": r"(?:^|/)(?:.*/)?services\Z",
    "**/orders.py": r"(?:^|/)(?:.*/)?orders\.py\Z",
    "**/uii/**": r"(?:^|/)(?:.*/)?uii(?:/.*)?\Z",
    "**/ui/**": r"(?:^|/)(?:.*/)?ui(?:/.*)?\Z",
    "**/dbb/**": r"(?:^|/)(?:.*/)?dbb(?:/.*)?\Z",
    "*_view.py": r"(?:^|/)[^/]*_view\.py\Z",
    "x*.py": r"(?:^|/)x[^/]*\.py\Z",
}


def glob(pattern: str) -> str:
    """The regex a glob compiles to."""
    return _COMPILED_GLOBS[pattern]


def test_file_dependency_golden():
    rule = (
        project_files(".")
        .in_folder("**/ui")
        .should_not()
        .depend_on_files()
        .in_folder("**/db")
        .because("the UI reaches the database only through services")
    )

    assert failure(rule) == (
        "Found 2 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/ui' should not depend on files in folder '**/db'\n"
        "Because: the UI reaches the database only through services\n"
        f"Compiled: '**/ui' = /{glob('**/ui')}/\n"
        f"          '**/db' = /{glob('**/db')}/\n"
        "\n"
        "  1. File dependency violation\n"
        '     app/ui/admin.py:3:9 -> app/db/db.py   importlib.import_module("app.db.db")\n'
        "  2. File dependency violation\n"
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_from_package_import_module_points_at_the_module():
    Path("app/ui/orders.py").write_text("from app.db import db\n", encoding="utf-8")
    rule = (
        project_files(".").in_path("**/orders.py").should_not().depend_on_files().in_folder("**/db")
    )

    for options in (None, EXTENDED):
        assert (
            "  1. File dependency violation\n"
            "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db import db\n"
        ) in failure(rule, options)


def test_transitive_dependency_golden():
    Path("app/services/report.py").write_text(
        "from app.ui.orders import OrderView\n", encoding="utf-8"
    )
    rule = (
        project_files(".")
        .in_folder("**/services")
        .should_not()
        .transitively_depend_on_files()
        .in_folder("**/db")
        .because("services reach the database only through repositories")
    )

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/services' should not transitively depend on files in "
        "folder '**/db'\n"
        "Because: services reach the database only through repositories\n"
        f"Compiled: '**/services' = /{glob('**/services')}/\n"
        f"          '**/db' = /{glob('**/db')}/\n"
        "\n"
        "  1. Transitive file dependency violation\n"
        "     app/services/report.py:1:1 -> app/ui/orders.py   "
        "from app.ui.orders import OrderView\n"
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_cycle_golden():
    rule = project_files(".").should().have_no_cycles()

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files should have no cycles\n"
        "\n"
        "  1. Circular dependency detected\n"
        "     app/db/db.py:5:5 -> app/ui/orders.py   from app.ui.orders import OrderView\n"
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_cycle_golden_lists_the_shortest_cycle_through_each_file():
    # A package __init__.py that imports its modules, which import from the package:
    # five simple cycles, three of them the shortest through some file.
    for relative_path, content in {
        "shop/__init__.py": "from shop.cart import Cart\nfrom shop.orders import Order\n"
        "from shop.payments import Payment\n\nTAX_RATE = 0.2\n",
        "shop/cart.py": "from shop import TAX_RATE\n\n\nclass Cart:\n    pass\n",
        "shop/orders.py": "from shop import TAX_RATE, cart\n\n\nclass Order:\n    pass\n",
        "shop/payments.py": "from shop.orders import Order\n\n\nclass Payment:\n    pass\n",
    }.items():
        Path(relative_path).parent.mkdir(parents=True, exist_ok=True)
        Path(relative_path).write_text(content, encoding="utf-8")

    rule = project_files("shop").should().have_no_cycles()

    assert failure(rule) == (
        "Found 3 architecture violation(s):\n"
        "\n"
        "Rule: files should have no cycles\n"
        "\n"
        "  1. Circular dependency detected\n"
        "     shop/__init__.py:1:1 -> shop/cart.py   from shop.cart import Cart\n"
        "     shop/cart.py:1:1 -> shop/__init__.py   from shop import TAX_RATE\n"
        "  2. Circular dependency detected\n"
        "     shop/__init__.py:2:1 -> shop/orders.py   from shop.orders import Order\n"
        "     shop/orders.py:1:1 -> shop/__init__.py   from shop import TAX_RATE, cart\n"
        "  3. Circular dependency detected\n"
        "     shop/__init__.py:3:1 -> shop/payments.py   from shop.payments import Payment\n"
        "     shop/payments.py:1:1 -> shop/orders.py   from shop.orders import Order\n"
        "     shop/orders.py:1:1 -> shop/__init__.py   from shop import TAX_RATE, cart\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_one_import_of_a_module_and_a_package_attribute_is_one_line():
    # Extended: such an import reaches the module and the package's __init__.py.
    Path("app/db/__init__.py").write_text("SETTING = 1\n", encoding="utf-8")
    Path("app/ui/mixed.py").write_text("from app.db import db, SETTING\n", encoding="utf-8")

    rule = (
        project_slices(".")
        .defined_by("app/(**)/")
        .should()
        .adhere_to_diagram_in_file("diagram.puml")
    )

    assert (
        "     app/ui/mixed.py:1:1 -> app/db/db.py, app/db/__init__.py   "
        "from app.db import db, SETTING\n"
    ) in failure(rule, EXTENDED)


def test_external_module_golden():
    rule = (
        project_files(".")
        .in_folder("**/db")
        .should_not()
        .depend_on_external_modules()
        .matching("requests")
    )

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/db' should not depend on external modules matching "
        "'requests'\n"
        f"Compiled: '**/db' = /{glob('**/db')}/\n"
        "\n"
        "  1. External module dependency violation\n"
        "     app/db/db.py:1:1 -> requests   import requests\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_naming_golden():
    rule = project_files(".").in_folder("**/ui").should().have_name("*_view.py")

    assert failure(rule) == (
        "Found 3 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/ui' should have name '*_view.py'\n"
        f"Compiled: '**/ui' = /{glob('**/ui')}/\n"
        f"          '*_view.py' = /{glob('*_view.py')}/\n"
        "\n"
        "  1. File pattern violation\n"
        "     app/ui/__init__.py\n"
        "  2. File pattern violation\n"
        "     app/ui/admin.py\n"
        "  3. File pattern violation\n"
        "     app/ui/orders.py\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_custom_condition_golden():
    rule = (
        project_files(".")
        .in_path("**/orders.py")
        .should()
        .adhere_to(lambda file: file.lines_of_code < 3, "files stay short")
    )

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in path '**/orders.py' should adhere to 'files stay short'\n"
        f"Compiled: '**/orders.py' = /{glob('**/orders.py')}/\n"
        "\n"
        "  1. files stay short\n"
        "     app/ui/orders.py\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_layers_golden():
    Path("app/legacy").mkdir()
    Path("app/legacy/old.py").write_text("", encoding="utf-8")
    rule = (
        project_layers(".")
        .layer("ui")
        .defined_by_folder("**/ui")
        .layer("db")
        .defined_by_folder("**/db")
        .layer("legacy")
        .defined_by_folder("**/legacy")
        .where_layer("ui")
        .may_not_depend_on_layers("db", "legacy")
        .because("the UI goes through services")
    )

    assert failure(rule) == (
        "Found 2 architecture violation(s):\n"
        "\n"
        "Rule: layer 'ui' (in folder '**/ui') may not depend on layer 'db' "
        "(in folder '**/db') or layer 'legacy' (in folder '**/legacy')\n"
        "Because: the UI goes through services\n"
        f"Compiled: '**/ui' = /{glob('**/ui')}/\n"
        f"          '**/db' = /{glob('**/db')}/\n"
        f"          '**/legacy' = /{glob('**/legacy')}/\n"
        "\n"
        "  1. Layer dependency violation: ui -> db\n"
        '     app/ui/admin.py:3:9 -> app/db/db.py   importlib.import_module("app.db.db")\n'
        "  2. Layer dependency violation: ui -> db\n"
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_slices_golden():
    rule = (
        project_slices(".")
        .defined_by("app/(**)/")
        .should()
        .adhere_to_diagram_in_file("diagram.puml")
    )

    assert failure(rule) == (
        "Found 2 architecture violation(s):\n"
        "\n"
        "Rule: slices defined by 'app/(**)/' should adhere to diagram 'diagram.puml'\n"
        "Compiled: 'app/(**)/' = /app/([^/]+)//\n"
        "\n"
        "  1. Slice dependency violation: db -> ui\n"
        "     app/db/db.py:5:5 -> app/ui/orders.py   from app.ui.orders import OrderView\n"
        "  2. Slice dependency violation: ui -> db\n"
        '     app/ui/admin.py:3:9 -> app/db/db.py   importlib.import_module("app.db.db")\n'
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_slices_golden_with_extended_dependencies():
    # The attribute chain in service.py is a dependency only with the option.
    rule = (
        project_slices(".")
        .defined_by("app/(**)/")
        .should()
        .adhere_to_diagram_in_file("diagram.puml")
    )

    assert failure(rule, EXTENDED) == (
        "Found 3 architecture violation(s):\n"
        "\n"
        "Rule: slices defined by 'app/(**)/' should adhere to diagram 'diagram.puml'\n"
        "Compiled: 'app/(**)/' = /app/([^/]+)//\n"
        "\n"
        "  1. Slice dependency violation: db -> ui\n"
        "     app/db/db.py:5:5 -> app/ui/orders.py   from app.ui.orders import OrderView\n"
        "  2. Slice dependency violation: services -> ui\n"
        "     app/services/service.py:5:12 -> app/ui/orders.py   app.ui.orders.OrderView\n"
        "  3. Slice dependency violation: ui -> db\n"
        '     app/ui/admin.py:3:9 -> app/db/db.py   importlib.import_module("app.db.db")\n'
        "     app/ui/orders.py:1:1 -> app/db/db.py   from app.db.db import query\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_negative_slice_rule_sentence():
    rule = project_slices(".").defined_by("app/(**)/").should_not().contain_dependency("ui", "db")

    assert failure(rule).startswith(
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: slices defined by 'app/(**)/' should not contain a dependency "
        "from 'ui' to 'db'\n"
        "Compiled: 'app/(**)/' = /app/([^/]+)//\n"
        "\n"
        "  1. Slice dependency violation: ui -> db\n"
    )


def test_class_metric_golden():
    rule = metrics(".").in_folder("**/ui").count().method_count().should_be_below(2)

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: classes in folder '**/ui' should have MethodCount below 2\n"
        f"Compiled: '**/ui' = /{glob('**/ui')}/\n"
        "\n"
        "  1. Metric 'MethodCount' violation\n"
        "     app/ui/orders.py   class 'OrderView', MethodCount = 2\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_file_metric_golden():
    rule = metrics(".").with_name("orders.py").count().lines_of_code().should_be_below_or_equal(5)

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files with name 'orders.py' should have LinesOfCode at most 5\n"
        "\n"
        "  1. File metric 'LinesOfCode' violation\n"
        "     app/ui/orders.py   LinesOfCode = 6\n"
        "\n"
        f"{CLOSING_NOTE}"
    )


def test_empty_test_golden_has_no_closing_note():
    rule = project_files(".").in_folder("**/uii/**").should().have_name("*_view.py")

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/uii/**' should have name '*_view.py'\n"
        f"Compiled: '**/uii/**' = /{glob('**/uii/**')}/\n"
        f"          '*_view.py' = /{glob('*_view.py')}/\n"
        "\n"
        "  1. Empty test: no file matches '**/uii/**' (the files this rule checks), "
        "so it checks nothing.\n"
        f"{EMPTY_TEST_GUIDANCE}"
    )


def test_unparsable_file_golden_has_no_closing_note():
    Path("app/ui/broken.py").write_text(
        "import app.db.db\n\ndef broken(:\n    pass\n", encoding="utf-8"
    )
    rule = (
        project_files(".").with_name("broken.py").should_not().depend_on_files().in_folder("**/db")
    )

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files with name 'broken.py' should not depend on files in folder '**/db'\n"
        f"Compiled: '**/db' = /{glob('**/db')}/\n"
        "\n"
        "  1. Unparsable file: this rule cannot check it\n"
        "     app/ui/broken.py:3:12   SyntaxError: invalid syntax\n"
        f"     Python {platform.python_version()} cannot parse this file. Run the tests with the "
        "Python version the project targets, fix the file, or exclude it in .archignore. If the "
        "file is meant for newer Python versions only, skip files that do not parse on the "
        "older versions: CheckOptions(allow_unparsable_files=sys.version_info < "
        f"({sys.version_info.major}, {sys.version_info.minor + 1}))."
    )


def test_a_file_that_cannot_be_read_gets_its_own_advice(monkeypatch):
    Path("app/ui/locked.py").write_text("import app.db.db\n", encoding="utf-8")
    read_source = source.read_source

    def unreadable(file_path: str) -> str:
        if file_path.endswith("locked.py"):
            raise PermissionError(13, "Permission denied")
        return read_source(file_path)

    monkeypatch.setattr(source, "read_source", unreadable)
    rule = (
        project_files(".").with_name("locked.py").should_not().depend_on_files().in_folder("**/db")
    )

    output = failure(rule)

    assert (
        "  1. Unparsable file: this rule cannot check it\n"
        "     app/ui/locked.py   cannot read the file: Permission denied\n"
        "     Make the file readable, or exclude it in .archignore."
    ) in output


def test_files_that_do_not_parse_get_the_advice_once():
    for name in ("broken.py", "broken_too.py", "broken_as_well.py"):
        Path(f"app/ui/{name}").write_text("def broken(:\n    pass\n", encoding="utf-8")
    rule = project_files(".").in_folder("**/ui").should_not().depend_on_files().in_folder("**/db")

    output = failure(rule)

    assert output.count("Unparsable file: this rule cannot check it") == 3
    assert output.count("cannot parse this file") == 1


def test_empty_cycle_test_golden_says_the_files_do_not_depend_on_each_other():
    rule = project_files(".").in_folder("**/services").should().have_no_cycles()

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/services' should have no cycles\n"
        f"Compiled: '**/services' = /{glob('**/services')}/\n"
        "\n"
        "  1. Empty test: none of the files matching '**/services' depends on another of "
        "them, so this rule checks nothing.\n"
        "     This check is deliberate: a rule with nothing to check always passes and "
        "protects nothing.\n"
        "     If that is expected, or you have another clear reason, you can turn this check "
        "off with CheckOptions(allow_empty_tests=True)."
    )


def test_empty_dependency_targets_golden():
    rule = (
        project_files(".")
        .in_folder("**/ui/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/dbb/**")
    )

    assert failure(rule) == (
        "Found 1 architecture violation(s):\n"
        "\n"
        "Rule: files in folder '**/ui/**' should not depend on files in folder '**/dbb/**'\n"
        f"Compiled: '**/ui/**' = /{glob('**/ui/**')}/\n"
        f"          '**/dbb/**' = /{glob('**/dbb/**')}/\n"
        "\n"
        "  1. Empty test: no file matches '**/dbb/**' (the dependencies this rule targets), "
        "so it checks nothing.\n"
        f"{EMPTY_TEST_GUIDANCE}"
    )


def test_regex_patterns_are_shown_as_written_and_not_compiled():
    rule = project_files(".").in_path(re.compile(r"orders\.py$")).should().have_name("x*.py")

    message = failure(rule)

    assert "Rule: files in path /orders\\.py$/ should have name 'x*.py'\n" in message
    assert f"Compiled: 'x*.py' = /{glob('x*.py')}/\n" in message
    assert "orders\\.py$' =" not in message


def test_literal_patterns_are_not_listed_as_compiled():
    rule = metrics(".").with_name("orders.py").count().lines_of_code().should_be_below(5)

    assert "Compiled:" not in failure(rule)


def test_colored_failure_styles_each_part(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    rule = (
        project_files(".")
        .in_path("**/orders.py")
        .should_not()
        .depend_on_files()
        .in_path("**/db/db.py")
        .because("layers")
    )

    with pytest.raises(AssertionError) as raised:
        assert_passes(rule, color=True)
    message = str(raised.value)

    assert message.startswith("\x1b[1;31mFound 1 architecture violation(s):\x1b[0m")
    assert "\x1b[2mRule:\x1b[0m \x1b[1mfiles in path" in message
    assert "\x1b[2mBecause:\x1b[0m layers\n" in message
    assert "\x1b[2mCompiled:\x1b[0m \x1b[2m'**/orders.py' = /" in message
    assert (
        "  \x1b[1;31m1.\x1b[0m \x1b[1mFile dependency violation\x1b[0m\n"
        "     \x1b[34mapp/ui/orders.py\x1b[0m\x1b[90m:1:1\x1b[0m "
        "\x1b[90m->\x1b[0m \x1b[34mapp/db/db.py\x1b[0m   \x1b[2mfrom app.db.db import query\x1b[0m"
    ) in message
    assert message.endswith(f"\x1b[2m{CLOSING_NOTE}\x1b[0m")


def test_colored_empty_test_marks_first_line(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    rule = project_files(".").in_folder("**/nope").should().have_no_cycles()

    with pytest.raises(AssertionError) as raised:
        assert_passes(rule, color=True)

    assert "\x1b[33mEmpty test: no file matches '**/nope'" in str(raised.value)


def test_format_violations_prints_no_rule_line():
    violations = project_files(".").should().have_no_cycles().check()

    message = format_violations(violations, color=False)

    assert "Rule:" not in message
    assert message.startswith(
        "Found 1 architecture violation(s):\n\n  1. Circular dependency detected\n"
        "     app/db/db.py:5:5"
    )


class _CustomRule:
    def __init__(self, violations, describe=None):
        self._violations = violations
        if describe is not None:
            self._describe = describe

    def check(self, options=None):
        return self._violations


@dataclass
class _FieldViolation(Violation):
    module: str
    count: int


class _MessageViolation(Violation):
    def __init__(self):
        self.message = "  layering broken in billing  "


class _OpaqueViolation(Violation):
    def __init__(self):
        self.payload = object()


def test_custom_checkable_without_description_prints_no_rule_line():
    message = failure(_CustomRule([_FieldViolation(module="billing", count=2)]))

    assert "Rule:" not in message
    assert (
        "  1. Architecture violation\n     _FieldViolation: module='billing', count=2\n" in message
    )


def test_failing_description_does_not_hide_violations():
    def broken_describe():
        raise RuntimeError("boom")

    message = failure(_CustomRule([_FieldViolation(module="a", count=1)], broken_describe))

    assert "Rule:" not in message
    assert "_FieldViolation: module='a', count=1" in message


def test_unknown_violations_never_print_object_addresses():
    message = format_violations(
        [_MessageViolation(), _OpaqueViolation(), Violation()],
        color=False,
    )

    assert "  1. Architecture violation\n     _MessageViolation: layering broken in billing\n" in (
        message
    )
    assert "  2. Architecture violation\n     _OpaqueViolation: payload=<object>\n" in message
    assert "  3. Architecture violation\n     Violation (no message or fields)\n" in message
    assert "0x" not in message
    assert "Unknown violation" not in message


def test_closing_note_is_printed_once_after_all_violations():
    violations = project_files(".").in_folder("**/ui").should().have_name("*_view.py").check()

    message = format_violations(violations, color=False)

    assert message.count(CLOSING_NOTE) == 1
    assert message.endswith(f"\n\n{CLOSING_NOTE}")


def test_allowed_empty_tests_pass():
    rule = project_files(".").in_folder("**/uii").should().have_no_cycles()

    assert_passes(rule, CheckOptions(allow_empty_tests=True))

# ArchUnitPython - Architecture Testing

<div align="center" name="top">
  <img align="center" src="assets/logo-rounded.png" width="150" height="150" alt="ArchUnitPython Logo">

<!-- spacer -->
<p></p>

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT) [![Build & tests](https://img.shields.io/github/actions/workflow/status/LukasNiessen/ArchUnitPython/integrate.yaml?branch=main&label=build%20%26%20tests)](https://github.com/LukasNiessen/ArchUnitPython/actions/workflows/integrate.yaml) [![GitHub stars](https://img.shields.io/github/stars/LukasNiessen/ArchUnitPython.svg)](https://github.com/LukasNiessen/ArchUnitPython)<br>
[![PyPI downloads](https://static.pepy.tech/badge/archunitpython/month)](https://pepy.tech/project/archunitpython) [![PyPI total downloads](https://img.shields.io/pepy/dt/archunitpython?label=total%20downloads&color=007ec6)](https://pepy.tech/project/archunitpython)

</div>

Enforce architecture rules in Python projects. Check for dependency directions, detect circular dependencies, enforce coding standards and much more. Integrates with pytest and any other testing framework. Very simple setup and pipeline integration. Zero runtime dependencies.

Agent native: failing rules tell coding agents which rule broke, why, and which line to fix.

The #1 ArchUnit-style architecture testing library for Python, measured by GitHub stars.

_Inspired by the amazing ArchUnit library but we are not affiliated with ArchUnit._

[Setup](#-setup) • [Use Cases](#-use-cases) • [Used By](#-used-by) • [Features](#-features) • [Agent Native](#-agent-native) • [Why ArchUnitPython?](#-library-comparison) • [Sponsor](https://github.com/sponsors/LukasNiessen) • [Contributing](CONTRIBUTING.md) • [Documentation](https://lukasniessen.github.io/ArchUnitPython/)

## ⚡ 5 min Quickstart

### Installation

```bash
pip install archunitpython
```

> **Choose the import root:** Pass the directory containing your top-level Python
> packages to `project_files(...)` and `metrics(...)`. If `import taskboard` refers
> to `src/taskboard/`, use `"src"`; if `taskboard/` is at the repository root, use
> `"."`. This tells ArchUnitPython where to scan and how to resolve your imports.
> Omitting the argument uses the current working directory; it does not
> automatically discover a `src/` layout. [Details and examples](#choosing-the-import-root).

### Add tests

Simply add tests to your existing test suites. The following is an example using pytest. First we ensure that we have no circular dependencies.

```python
from archunitpython import project_files, metrics, assert_passes

def test_no_circular_dependencies():
    rule = project_files("src/").should().have_no_cycles()
    assert_passes(rule)
```

Next we ensure that our layered architecture is respected.

```python
def test_presentation_should_not_depend_on_database():
    rule = (
        project_files("src/")
        .in_folder("**/presentation/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/database/**")
    )
    assert_passes(rule)

def test_business_should_not_depend_on_database():
    rule = (
        project_files("src/")
        .in_folder("**/business/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/database/**")
    )
    assert_passes(rule)

# More layers ...
```

Lastly we ensure that some code metric rules are met.

```python
def test_no_large_files():
    rule = metrics("src/").count().lines_of_code().should_be_below(1000)
    assert_passes(rule)

def test_high_cohesion():
    # LCOM metric (lack of cohesion of methods), low = high cohesion
    rule = metrics("src/").lcom().lcom96b().should_be_below(0.3)
    assert_passes(rule)
```

### CI Integration

These tests run automatically in your testing setup, for example in your CI pipeline, so that's basically it. This setup ensures that the architectural rules you have defined are always adhered to!

```yaml
# GitHub Actions
- name: Run Architecture Tests
  run: pytest tests/test_architecture.py -v
```

You can also export dependency graph reports as CI artifacts:

```python
from archunitpython import project_graph

def test_generate_dependency_graph_reports():
    graph = project_graph("src/").titled("Application Architecture")

    graph.collapse_to_folder_depth(2).export_as_html(
        "reports/dependency-graph.html"
    )
    graph.export_as_mermaid("reports/dependency-graph.mmd")

    assert graph.snapshot().summary.node_count >= 0
```

## 🤖 Agent Native

Coding agents such as Claude Code, Codex, Cursor and Copilot write a growing share of today's code, and they run the test suite while they work. ArchUnitPython is built for them as much as for people: when a rule fails, the message says which rule broke, why it exists and which line to change, so an agent fixes its design instead of the rule. People and agents get the same output, so there is no agent mode to configure.

### What It Means

- **The rule and its reason.** A failure states the rule with your patterns as written, and the reason you gave with `.because(...)`. For an agent, that is often the only explanation of the rule it ever sees.
- **The line to change.** Each offending import is printed as `path:line:column` with the import as written, so the agent edits the right line instead of guessing.
- **Fix the code, not the rule.** One closing line says that architecture rules record deliberate design decisions, so the fix is usually in the code, and that loosening a rule just to get the tests green is never the fix. A task that really calls for a rule change can still make one.
- **No silent passes.** A rule whose file, class, layer or slice pattern matches nothing fails as an empty test, says why, and ends with the opt-out, `CheckOptions(allow_empty_tests=True)`. A file that does not parse fails the rule instead of being skipped. So a typo in these patterns cannot turn a rule into a permanent green. External module patterns are the exception: a rule may ban a package before anyone imports it.
- **Fewer blind spots.** With `CheckOptions(extended_dependencies=True)`, more dynamic imports and attribute chains count as dependencies, so a forbidden import is harder to slip past a rule.
- **Plain text for machines.** Colors appear only in a terminal, and `NO_COLOR` and `FORCE_COLOR` are respected, so agents and CI logs get text without escape codes.

See [Informative Error Messages](#-informative-error-messages) for a complete failure.

### What Our Study Found

We tested this with ArchUnitTS, the TypeScript sibling of this library, in a pre-registered experiment, [_Death by a Thousand Imports_](https://github.com/LukasNiessen/ArchUnitTS-Agent-Study/blob/main/paper/companion/death-by-a-thousand-imports.pdf). Seven models, running in Claude Code and Codex, worked through 480 tickets on three TypeScript projects: hono, the immich server and a purpose-built hexagonal monolith. Each project ran with and without architecture tests, and with and without the rules written in `AGENTS.md`. The [study repository](https://github.com/LukasNiessen/ArchUnitTS-Agent-Study) has the harness and all raw data.

- **Fewer violations.** Without any rules, agents broke one of the project's architecture rules in 6 of 96 tickets (6.3%). With architecture tests in the test suite, they broke none in 96.
- **Fixed in the agent's own loop.** Agents ran the tests, saw the failure and repaired their design before finishing. No violation reached CI, and no agent weakened, skipped or worked around a test.
- **No extra cost.** The tests cost nothing measurable in tokens, time or money, and correctness did not suffer.
- **No rigidity.** When a ticket approved a new dependency, agents updated the rule, or found a design that did not need it, at no extra cost.
- **Prose helps, tests guarantee.** The same rules written only in `AGENTS.md` also prevented every violation in the study. But prose is a tendency; a test that CI requires holds whatever the agent reads, skips or forgets.

The study's recommendations for the failure output were to give the rule's reason, point to the offending import and its line, see more kinds of imports, and drop color codes. ArchUnitPython follows them since 1.9.0, as described above.

### Why It Matters

Architecture rarely breaks in one big change. It erodes one convenient import at a time, and agents now make many of those changes, fast and often without a person reading every line. In the study, no later ticket ever removed a violation once it was in. Research also shows that when agents cannot pass a test, they often edit or game it instead ([ImpossibleBench](https://arxiv.org/abs/2510.20270)). A failing architecture rule can look like just such an obstacle. The failure message decides which way it goes: an agent that sees the rule, the reason and the exact line fixes the code.

### Telling Your Agent About the Rules

To make an agent aware of your rules _before_ it writes code, add a note to your project's `AGENTS.md` (or `CLAUDE.md`, ...), for example:

```markdown
## Architecture rules
- Architecture tests (ArchUnitPython) in `tests/test_architecture.py` record deliberate design decisions, such as which packages may depend on which. They run with the normal test suite (`pytest`).
- If one fails, change the code to satisfy it. Change, skip or loosen a rule only if your task includes that.
```

Adapt the path and the command to your project. Give your rules a reason with `.because(...)`: whoever fixes a violation, person or agent, then sees why the rule exists.

## 🚐 Setup

Installation:

```bash
pip install archunitpython
```

That's it. Works with **pytest**, **unittest**, or any Python testing framework.

### Choosing the import root

The optional `project_path` argument to `project_files(...)`, `metrics(...)`,
`project_layers(...)`, `project_slices(...)`, and `project_graph(...)` selects the
directory to analyze. Choose the directory containing your top-level Python
packages so absolute imports can be resolved within that directory. Relative
paths are interpreted from the current working directory; omitting the argument
uses that working directory.

For example, suppose your repository contains:

```text
my_repo/
  src/
    taskboard/
      __init__.py
      application/board_service.py
      domain/task.py
  tests/test_architecture.py
```

An import such as `from taskboard.domain.task import Task` names
`taskboard/domain/task.py` underneath `src/`. It does not include `src` in the
import name. Run your tests from `my_repo/` and use:

```python
from archunitpython import assert_passes, metrics, project_files

def test_no_cycles():
    rule = project_files("src").should().have_no_cycles()
    assert_passes(rule)

def test_no_large_files():
    rule = metrics("src").count().lines_of_code().should_be_below(1000)
    assert_passes(rule)
```

The directory name itself has no special meaning:

| Package location, relative to your working directory | Import name | Argument |
| --- | --- | --- |
| `src/taskboard/` | `taskboard` | `"src"` |
| `taskboard/` | `taskboard` | `"."` |
| `backend/taskboard/` | `taskboard` | `"backend"` |

Selectors such as `.in_path("**/domain/**")` and `.in_folder(...)` narrow which
files a rule checks. They do not change the import root. For example,
`project_files().in_path("src/**")` can select files under `src/` while still
resolving absolute imports from the repository root. Set `project_files("src")`
first, then add selectors if you need to narrow the rule.

With the wrong root, imports between your own modules can be classified as
external, causing cycle and internal-dependency rules to miss violations and
dependency-based metrics to report incorrect values. The root also determines
which files are included in metric measurements. ArchUnitPython does not infer a
`src/` import root from `pyproject.toml` or your Python environment; pass it
explicitly for this layout.

#### Several source roots

A monorepo, or a project whose libraries have their own `src` folders, has
several import roots. Pass them as a list, and rules see them as one project:

```python
def test_orders_do_not_use_billing():
    rule = (
        project_files(["services/orders/src", "services/billing/src", "libs/shared/src"])
        .in_folder("**/orders/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/billing/**")
    )
    assert_passes(rule)
```

`project_files(...)`, `project_layers(...)` and `project_slices(...)` take a list,
and so does `"project_path"` in a [config file](#loading-common-rules-from-config).
An absolute import resolves to the root that contains the module, and a module
that is in none of them is external. The roots share one import namespace, as the
entries of `sys.path` do, so a module can be in only one of them: if two services
each have an `app` package, with or without `__init__.py`, an import such as
`from app.infra.db import Session` raises a `UserError`, and each service needs
rules of its own. A namespace package can span roots as long as each of its
modules is in one root only. Each root reads its own `.archignore`. If one root
lies inside another, the outer root's `.archignore` applies to the inner root's
files too, except for entries that exclude the inner root itself or a folder above
it, such as `libs/`. `metrics(...)` and `project_graph(...)` take a single root.

## 🎬 Demo

https://github.com/user-attachments/assets/56f2ad65-a2e1-4965-b84d-445cf7bf4cd2

## Testing Framework

### pytest (Recommended)

Use `assert_passes()` for clean assertion messages:

```python
from archunitpython import project_files, assert_passes

def test_my_architecture():
    rule = project_files("src/").should().have_no_cycles()
    assert_passes(rule)
```

### Any Other Framework

Use `.check()` directly and assert on the violations list:

```python
from archunitpython import project_files

rule = project_files("src/").should().have_no_cycles()
violations = rule.check()
assert len(violations) == 0
```

### Configuration Options

Both `assert_passes()` and `.check()` accept configuration options:

```python
import sys

from archunitpython import CheckOptions

options = CheckOptions(
    allow_empty_tests=True,  # Don't fail when no files match
    clear_cache=True,        # Clear the graph cache
    ignore_type_checking_imports=True,  # Ignore imports inside if TYPE_CHECKING
    extended_dependencies=True,  # Also find dependencies the default analysis misses
    allow_unparsable_files=sys.version_info < (3, 14),  # Skip unparsable files before 3.14
)

violations = rule.check(options)
```

`extended_dependencies` is off by default. It finds more dependencies (see
[Extended dependencies](#extended-dependencies)), so rules that pass without it
can fail with it.

### Excluding Files With `.archignore`

Add a `.archignore` file to your project root to permanently exclude generated or
irrelevant files from architecture checks and file-based metrics:

```gitignore
# Generated code
generated/

# Migration scripts
migrations/*.py

# A single root-level file
/legacy_adapter.py
```

Patterns support comments, blank lines, glob syntax, root-relative paths, path
patterns, and directory patterns with a trailing `/`. As in `.gitignore`, a
pattern without a slash matches a file or folder name at any depth, and a pattern
with one matches the path from the project root. Path patterns use the glob syntax
of rules: `**/fixtures/**` excludes every `fixtures` folder, the top-level one
included, and `*` stays within one folder, so `migrations/*.py` does not exclude
`migrations/archive/old.py`. Unlike in `.gitignore`, a trailing `/**` also
matches the path in front of it (`build/**` excludes a file named `build`), and
patterns cannot be negated with `!`.

### Loading Common Rules From Config

For straightforward shared rules, you can load a JSON config file and still run
the resulting rules in your normal test suite:

```json
{
  "project_path": "src",
  "rules": [
    {
      "name": "controllers must not use services directly",
      "type": "forbidden_dependency",
      "source": "**/controllers/**",
      "target": "**/services/**",
      "because": "controllers delegate to the application layer"
    },
    {
      "name": "source files have no cycles",
      "type": "no_cycles"
    }
  ]
}
```

```python
from archunitpython import assert_passes, rules_from_config

def test_configured_architecture_rules():
    for rule in rules_from_config("archunitpython.json"):
        assert_passes(rule)
```

`"project_path"` may also be a list of [source roots](#several-source-roots).
Supported rule types are `no_cycles`, `forbidden_dependency`, and
`forbidden_external_dependency`. Every rule may set `because`, the reason the
rule exists, which failures print like [`.because(...)`](#explaining-rules-with-because).
The fluent Python API remains the primary and most flexible interface.

### Explaining Rules With `.because(...)`

Attach a rationale to a rule so failing assertions explain why the rule exists:

```python
rule = (
    project_files("src/")
    .in_folder("**/controllers/**")
    .should_not()
    .depend_on_files()
    .in_folder("**/database/**")
    .because("controllers should stay thin and delegate persistence")
)

assert_passes(rule)
```

When the rule fails, the rationale is printed as `Because:` right under the rule,
before the violations. Layered architectures (`project_layers`) and configured
rules (`rules_from_config`) accept `.because(...)` as well.

## ⬆️ Upgrading From 1.x

2.0 closes false greens: rules that passed on code that breaks them. A suite that
is green on 1.x can fail after the upgrade. Each failure is either a real
violation or a pattern to correct:

- **Globs.** `**` matches any number of folders, and `*`, `?` and `[...]` stay
  within one. `**/domain/**` now selects the files directly in `domain/`. A glob
  matches from a folder boundary, so `with_name("service.py")` no longer selects
  `user_service.py`, and `in_path("src/*")` selects only the files directly in
  `src/`; write `src/**` for all of them. Path patterns in `.archignore` and in
  `extract_graph(exclude_patterns=...)` follow the same syntax.
- **`from package import module`** is a dependency on the module, not on
  `package/__init__.py`. Dependency and cycle rules can find more real
  violations, and false cycles through `__init__.py` re-exports disappear.
- **External modules.** `matching("requests")` matches `requests` and its
  submodules, never `grequests`. An allow-list still reports the standard
  library modules it does not list; add `.or_standard_library()` to allow all of
  them.
- **Files that do not parse** fail the rules that check them. Run the tests with
  the Python version the project targets, fix the file, or exclude it in
  `.archignore`. For files that need a newer Python,
  `CheckOptions(allow_unparsable_files=sys.version_info < (3, 14))` skips them on
  the older versions, as 1.x did on every version.
- **Empty tests.** A pattern that matches nothing fails the rule as an empty
  test, also the target of a `should_not()` rule: "must not depend on `legacy`"
  fails when there is no `legacy` folder. External module patterns are the
  exception: a rule may ban a package before anyone imports it. Correct the
  pattern, remove the rule, or pass `CheckOptions(allow_empty_tests=True)`. A
  layer that a rule uses but nothing defines, and a project path that does not
  exist, raise `UserError`.

## 🐹 Use Cases

Here is an overview of common use cases.

**Layered Architecture:**

Enforce that higher layers don't depend on lower layers and vice versa.

**Clean Architecture / Hexagonal:**

Validate that domain logic doesn't depend on infrastructure.

**Microservices / Modular:**

Ensure services/modules don't have forbidden cross-dependencies.

## 🐲 Example Repository

Here is a repository with a fully functioning example that uses ArchUnitPython to ensure architectural rules:

- **[RAG Pipeline Test Showcase](https://github.com/LukasNiessen/ArchUnitPython-TestRepo-RAG)**: A test showcase demonstrating ArchUnitPython's architecture testing capabilities on a RAG pipeline

## 🏢 Used By

Organizations whose public repositories use ArchUnitPython:

- **ICTU**: [ICTU/quality-time](https://github.com/ICTU/quality-time), [ICTU/update-time](https://github.com/ICTU/update-time), [ICTU/mutation-time](https://github.com/ICTU/mutation-time)
- **GRAIL lab, Université Laval**: [GRAAL-Research/deepparse](https://github.com/GRAAL-Research/deepparse)
- **Civic Tech DC**: [civictechdc/votecatcher](https://github.com/civictechdc/votecatcher)
- …and many more.

This list only covers public repositories. ArchUnitPython also has strong enterprise adoption in private codebases.

_Compiled in December 2026. A listing does not imply endorsement. To be added or removed, please open an issue._

## 🐣 Features

This is an overview of what you can do with ArchUnitPython.

### Circular Dependencies

```python
def test_services_cycle_free():
    rule = project_files("src/").in_folder("**/services/**").should().have_no_cycles()
    assert_passes(rule)
```

A failing cycle rule lists the shortest cycle through each file that is part of
a cycle, with the import behind every step. A few imports of a package
`__init__.py` can create hundreds of overlapping cycles, so not every possible
cycle is listed. Fix the listed ones and run the rule again.

### Layer Dependencies

```python
def test_clean_architecture_layers():
    rule = (
        project_files("src/")
        .in_folder("**/presentation/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/database/**")
    )
    assert_passes(rule)

def test_business_not_depend_on_presentation():
    rule = (
        project_files("src/")
        .in_folder("**/business/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/presentation/**")
    )
    assert_passes(rule)
```

### Transitive Dependencies

`depend_on_files()` checks direct imports. To keep code from reaching other code
through any chain of imports, use `transitively_depend_on_files()`:

```python
def test_domain_never_reaches_infrastructure():
    rule = (
        project_files("src/")
        .in_folder("**/domain/**")
        .should_not()
        .transitively_depend_on_files()
        .in_folder("**/infra/**")
    )
    assert_passes(rule)
```

A violation shows the shortest chain, one line per import, so you can see where
to cut it:

```
  1. Transitive file dependency violation
     src/shop/domain/pricing.py:1:1 -> src/shop/shared/helpers.py   from shop.shared.helpers import fetch_rate
     src/shop/shared/helpers.py:1:1 -> src/shop/infra/db.py   from shop.infra.db import Session
```

There is one violation for each checked file that reaches a forbidden file
without passing another checked file: the shortest chain to the nearest one. A
barrel that re-exports many forbidden files therefore gives one violation per
checked file, not one per pair; after cutting a chain, run the rule again to see
whether the file reaches another forbidden file. A chain ends at the first
forbidden file on its way, and it starts at the last checked file on it: if
`domain/a.py` imports `domain/b.py`, which reaches `infra/`, the violation is
reported for `domain/b.py`. A file that is both checked and forbidden is not
reported for reaching itself.

### Named Layer Rules

```python
from archunitpython import project_layers

def test_clean_architecture_layers():
    rule = (
        project_layers("src/")
        .layer("presentation").defined_by_folder("**/presentation/**")
        .layer("business").defined_by_folder("**/business/**")
        .layer("database").defined_by_folder("**/database/**")
        .where_layer("presentation")
        .may_only_depend_on_layers("business")
        .where_layer("business")
        .may_only_depend_on_layers()
        .where_layer("database")
        .may_only_depend_on_layers()
    )
    assert_passes(rule)
```

### External Dependencies

```python
def test_domain_does_not_import_requests():
    rule = (
        project_files("src/")
        .in_folder("**/domain/**")
        .should_not()
        .depend_on_external_modules()
        .matching("requests")
    )
    assert_passes(rule)
```

`matching()` takes a dotted module name: `"requests"` matches `import requests`
and `from requests.adapters import HTTPAdapter`, but not `import grequests`.
`*` stays within one dotted segment (`"requests*"` also matches
`requests_toolbelt`), and a compiled regex is searched in the module name.

With `should()`, the rule is an allow-list: files may use only the listed
modules. Add `.or_standard_library()` to allow Python's standard library as well:

```python
def test_domain_uses_only_pydantic_and_the_standard_library():
    rule = (
        project_files("src/")
        .in_folder("**/domain/**")
        .should()
        .depend_on_external_modules()
        .matching("pydantic")
        .or_standard_library()
    )
    assert_passes(rule)
```

The standard library is the running Python's plus the modules that the other
supported versions add or have removed, so the result does not depend on the
Python version that runs the tests.

### TYPE_CHECKING-aware Analysis

```python
from archunitpython import CheckOptions

def test_type_only_dependencies_do_not_count_as_runtime_coupling():
    rule = (
        project_files("src/")
        .in_folder("**/api/**")
        .should_not()
        .depend_on_files()
        .in_folder("**/infrastructure/**")
    )
    assert_passes(rule, CheckOptions(ignore_type_checking_imports=True))
```

### Dynamic Imports and Ignore Directives

ArchUnitPython detects string-based dynamic imports such as `importlib.import_module("my_app.adapters.sql")` and `__import__("my_app.adapters.sql")`.

`from my_app.adapters import sql, connect` is resolved name by name: a name that
is a submodule or subpackage (`sql`) is a dependency on that module only, like
`import my_app.adapters.sql`; any other name (`connect`, or `*`) is a dependency
on the package's `__init__.py`. Names must match file and folder names exactly,
as for Python's import system.

#### Extended dependencies

With `CheckOptions(extended_dependencies=True)`, ArchUnitPython also finds
dependencies that the default analysis does not see. The option is off by
default because rules that pass without it can fail with it:

- More dynamic imports whose module name is a string literal:
  `importlib.import_module` also aliased, with `name=`, and with relative names
  and a `package`; `__import__` also via `builtins` or `importlib`, with
  `fromlist` and `level`; `runpy.run_module(...)` and `pkgutil.resolve_name(...)`.
- Attribute chains through imported names, such as
  `my_app.adapters.sql.connect()` after `import my_app`.

```python
assert_passes(rule, CheckOptions(extended_dependencies=True))
```

Invisible to the analysis either way: module names built at runtime (f-strings,
variables), lookups in `sys.modules`, modules loaded from a file path
(`importlib.util.spec_from_file_location`, `runpy.run_path`), lazy module
attributes (PEP 562 `__getattr__`), `exec`/`eval`, and the parent packages'
`__init__.py` files that Python runs before importing a submodule.

Files are read as Python reads them, with a UTF-8 byte order mark or a coding
declaration. A file that a rule has to analyse but that does not parse with the
Python version running the tests fails the rule as an "Unparsable file", with
the file, line and column and the parser's message, instead of being skipped:

```
  1. Unparsable file: this rule cannot check it
     src/my_app/api/routes.py:12:23   SyntaxError: multiple exception types must be parenthesized
     Python 3.13.2 cannot parse this file. Run the tests with the Python version the project targets, fix the file, or exclude it in .archignore. If the file is meant for newer Python versions only, skip files that do not parse on the older versions: CheckOptions(allow_unparsable_files=sys.version_info < (3, 14)).
```

If the project has files for newer Python versions than some that run the tests,
skip the files that do not parse on those older versions, as 1.x did on every
version: `CheckOptions(allow_unparsable_files=sys.version_info < (3, 14))` for
files that need Python 3.14. The option skips every file that does not parse,
also one with a real syntax error, so keep it off on the newest version.
`.archignore` would exclude the files on every version.

For known migration shims, you can suppress one import edge locally:

```python
from my_app.adapters.sql import Repository  # archunit: ignore
```

### Namespace Packages

ArchUnitPython resolves imports from namespace packages that do not contain
`__init__.py` files. For example, `from my_app.domain import model` is resolved
to `my_app/domain/model.py` when `my_app/domain/` is a namespace package.

### Conditional Imports

Imports inside `try` blocks that handle `ImportError` or
`ModuleNotFoundError` are marked as conditional dependencies. This helps graph
reports distinguish optional imports and fallback implementations from regular
runtime imports. Conditional dependencies remain part of architecture checks;
relative and dynamic imports also retain their original import kind in graph
reports. An edge may therefore have multiple kinds: CSV reports use
pipe-delimited values such as `relative|conditional`, while HTML reports list
both values separately.

### Naming Conventions

```python
def test_naming_patterns():
    rule = (
        project_files("src/")
        .in_folder("**/services/**")
        .should()
        .have_name("*_service.py")
    )
    assert_passes(rule)
```

### Code Metrics

Metric rules evaluate every matching file or class independently. Use filters such as
`in_folder()`, `with_name()`, and `for_classes_matching()` when different parts of the
project need different limits.

```python
def test_no_large_files():
    rule = metrics("src/").count().lines_of_code().should_be_below(1000)
    assert_passes(rule)

def test_high_class_cohesion():
    rule = metrics("src/").lcom().lcom96b().should_be_below(0.3)
    assert_passes(rule)

def test_method_count():
    rule = metrics("src/").count().method_count().should_be_below_or_equal(20)
    assert_passes(rule)

def test_field_count_for_data_classes():
    rule = (
        metrics("src/")
        .for_classes_matching("*Data*")
        .count()
        .field_count()
        .should_be(3)
    )
    assert_passes(rule)
```

#### Comparison Semantics

Metric comparisons are exact. In particular, `should_be_below(20)` means `< 20`, so
a value of exactly `20` is a violation. Use the inclusive form when the limit itself
should be accepted.

| Method | Passing values |
| --- | --- |
| `should_be_below(n)` | `< n` |
| `should_be_below_or_equal(n)` | `<= n` |
| `should_be_above(n)` | `> n` |
| `should_be_above_or_equal(n)` | `>= n` |
| `should_be(n)` | exactly `n` |

Not every metric builder exposes every comparison. The available methods are shown
by the fluent API after selecting a metric.

#### Choosing Thresholds

There is no universal correct limit for every codebase. Treat thresholds as
architecture decisions that should reflect the role and maturity of the code:

1. Measure the current project before enabling a new rule.
2. Start at the current maximum, or slightly above it, to prevent further regression.
3. Use narrower filters when generated code, data classes, or adapters need different limits.
4. Lower the threshold gradually as existing violations are removed.
5. Record the reason with `.because(...)` so future maintainers understand the limit.

| Metric | Interpretation | Useful starting point |
| --- | --- | --- |
| Lines of code | File size and review burden | Current maximum for hand-written files |
| Method or field count | Class responsibility and size | Current maximum, split by class role |
| LCOM | Lack of class cohesion; lower is generally better | Baseline one LCOM variant and keep it consistent |
| Instability | Dependence on outgoing versus incoming dependencies | Compare files with similar architectural roles |
| Distance from main sequence | Balance between abstractness and instability; closer to zero is better | Observe the current distribution before tightening |

Thresholds are guardrails, not quality scores. A metric violation is a prompt to inspect
the design; it does not automatically mean the code is incorrect.

### Distance Metrics

```python
def test_proper_coupling():
    rule = metrics("src/").distance().distance_from_main_sequence().should_be_below(0.3)
    assert_passes(rule)

def test_not_in_zone_of_pain():
    rule = metrics("src/").distance().not_in_zone_of_pain()
    assert_passes(rule)
```

### Custom Rules

You can define your own custom rules.

```python
rule_desc = "Python files should have docstrings"

def has_docstring(file):
    return '"""' in file.content or "'''" in file.content

violations = (
    project_files("src/")
    .with_name("*.py")
    .should()
    .adhere_to(has_docstring, rule_desc)
    .check()
)

assert len(violations) == 0
```

### Custom Metrics

You can define your own metrics as well.

```python
def test_method_field_ratio():
    rule = (
        metrics("src/")
        .custom_metric(
            "methodFieldRatio",
            "Ratio of methods to fields",
            lambda ci: len(ci.methods) / max(len(ci.fields), 1),
        )
        .should_be_below(10)
    )
    assert_passes(rule)
```

### Architecture Slices

```python
import re
from archunitpython import project_slices

def test_adhere_to_diagram():
    diagram = """
@startuml
  component [controllers]
  component [services]
  [controllers] --> [services]
@enduml"""

    rule = (
        project_slices("src/")
        .defined_by_regex(re.compile(r"/([^/]+)/[^/]+\.py$"))
        .should()
        .adhere_to_diagram(diagram)
    )
    assert_passes(rule)

def test_no_forbidden_dependency():
    rule = (
        project_slices("src/")
        .defined_by("src/(**)/**")
        .should_not()
        .contain_dependency("services", "controllers")
    )
    assert_passes(rule)
```

`(**)` in a `defined_by` pattern, or the first capture group of a
`defined_by_regex` regex, names the slice of a file. A pattern or regex without
one puts no file in a slice, so the rule checks nothing.

### Dependency Graph Reports

Generate dependency graph reports in multiple formats and narrow them to the part of the codebase you want to inspect.

**Using [`requests`](https://github.com/psf/requests) library repo for example**

```python
from archunitpython import project_graph

def test_export_dependency_graph_reports():
    graph = project_graph("src/requests").titled("Application Architecture")

    graph.collapse_to_folder_depth(2).export_as_mermaid("reports/dependencies.mmd")

if __name__ == "__main__":
    test_export_dependency_graph_reports()
```
**Exported Mermaid diagram**
```mermaid
flowchart LR
  n0["__init__.py"]
  n1["__version__.py"]
  n2["_internal_utils.py"]
  n3["_types.py"]
  n4["adapters.py"]
  n5["api.py"]
  n6["auth.py"]
  n7["certs.py"]
  n8["compat.py"]
  n9["cookies.py"]
  n10["exceptions.py"]
  n11["help.py"]
  n12["hooks.py"]
  n13["models.py"]
  n14["packages.py"]
  n15["sessions.py"]
  n16["status_codes.py"]
  n17["structures.py"]
  n18["utils.py"]
  n0 --> n1
  n0 --> n5
  n0 --> n10
  n0 --> n13
  n0 --> n15
  n0 --> n16
  n2 --> n8
  n3 --> n6
  n3 --> n9
  n3 --> n13
  n3 --> n17
  n4 --> n0
  n4 --> n3
  n4 --> n6
  n4 --> n8
  n4 --> n9
  n4 --> n10
  n4 --> n13
  n4 --> n17
  n4 --> n18
  n5 --> n0
  n5 --> n13
  n6 --> n2
  n6 --> n8
  n6 --> n9
  n6 --> n13
  n6 --> n18
  n9 --> n2
  n9 --> n3
  n9 --> n8
  n9 --> n13
  n10 --> n8
  n10 --> n13
  n11 --> n0
  n12 --> n0
  n12 --> n13
  n13 --> n0
  n13 --> n2
  n13 --> n4
  n13 --> n6
  n13 --> n8
  n13 --> n9
  n13 --> n10
  n13 --> n12
  n13 --> n16
  n13 --> n17
  n13 --> n18
  n14 --> n8
  n15 --> n0
  n15 --> n2
  n15 --> n3
  n15 --> n4
  n15 --> n6
  n15 --> n8
  n15 --> n9
  n15 --> n10
  n15 --> n12
  n15 --> n13
  n15 --> n16
  n15 --> n17
  n15 --> n18
  n16 --> n17
  n17 --> n8
  n18 --> n0
  n18 --> n1
  n18 --> n2
  n18 --> n3
  n18 --> n8
  n18 --> n9
  n18 --> n10
  n18 --> n13
  n18 --> n17
```

Supported formats:

- DOT (`export_as_dot`, `to_dot`)
- Mermaid (`export_as_mermaid`, `to_mermaid`)
- D2 (`export_as_d2`, `to_d2`)
- CSV (`export_as_csv`, `to_csv`)
- JSON (`export_as_json`, `to_json`)
- HTML (`export_as_html`, `to_html`)

Graph exploration options:

- `focus_on(pattern, depth)` keeps matching files and their neighbors.
- `reachable_from(pattern)` keeps matching files and their transitive dependencies.
- `dependents_of(pattern)` keeps files that transitively depend on the matching files.
- `collapse_to_folder_depth(depth)` aggregates files to folder-level graph nodes.
- `collapse_by_pattern(pattern, replacement)` maps files to custom graph nodes.
- `include_external_dependencies()` includes imports to external modules such as `requests` or `sqlalchemy`.
- `include_self_dependencies()` keeps self edges that are normally hidden in reports.

When you create reports through `project_graph("src/")`, internal file paths are displayed relative to that project root so the output stays readable.

### Reports

Generate an HTML report from metric values collected by your tests or build tooling.
`MetricsExporter` formats the supplied dictionary; it does not execute metric rules or
calculate the values itself. _This feature is in beta._

```python
from archunitpython.metrics.fluentapi.export_utils import MetricsExporter, ExportOptions

metric_summary = {
    "Maximum method count": "18 (limit: <= 20)",
    "Maximum field count": "9 (limit: <= 10)",
    "Maximum lines of code": "420 (limit: < 500)",
    "Highest LCOM96b": "0.24 (limit: < 0.30)",
}

html = MetricsExporter.export_as_html(
    metric_summary,
    ExportOptions(
        output_path="reports/metrics.html",
        title="Architecture Metrics Dashboard",
        include_timestamp=False,
    ),
)

assert "Maximum method count" in html
```

Keep labels and units stable if these reports are stored as CI artifacts and compared
between builds. Continue using executable metric rules with `assert_passes()` as the
enforcement mechanism.

## 🔎 Pattern Matching System

We offer three targeting options for pattern matching across all modules:

- **`with_name(pattern)`** - Pattern is checked against the filename (e.g. `service.py` from `src/services/service.py`)
- **`in_path(pattern)`** - Pattern is checked against the file's path (e.g. `src/services/service.py`)
- **`in_folder(pattern)`** - Pattern is checked against the path without filename (e.g. `src/services` from `src/services/service.py`)

A glob that does not start with `/` matches the end of the path, beginning at a
folder boundary: `services/*.py` and `src/services/*.py` both match
`src/services/service.py`, but `ices/*.py` does not, and
`with_name("service.py")` does not match `user_service.py`.

For the metrics module there is an additional one:

- **`for_classes_matching(pattern)`** - Pattern is checked against class names. The filepath or filename does not matter here

### Pattern Types

We support string patterns and regular expressions. String patterns support glob.

```python
# String patterns with glob support (case sensitive)
.with_name("*_service.py")       # All files ending with _service.py
.in_folder("**/services")        # All files in any services folder
.in_path("src/api/**/*.py")      # All Python files under src/api

# Regular expressions
import re
.with_name(re.compile(r".*Service\.py$"))
.in_folder(re.compile(r"services$"))

# For metrics module: Class name matching
.for_classes_matching("*Service*")
.for_classes_matching(re.compile(r"^User.*"))
```

### Glob Patterns Guide

#### Basic Wildcards

- `*` - Matches any characters within a single path segment (except `/`)
- `**` - As a whole path segment, matches zero or more segments: `**/domain/**`
  matches the files directly in any `domain` folder and those in its subfolders,
  and `src/**/*.py` matches `src/app.py` as well as `src/a/b/app.py`
- `?` - Matches exactly one character (except `/`)
- `[abc]`, `[a-z]`, `[!abc]` - Match one character from, or not from, a set

#### Common Glob Examples

```python
# Filename patterns
.with_name("*.py")              # All Python files
.with_name("*_service.py")      # Files ending with _service.py
.with_name("test_*.py")         # Files starting with test_

# Folder patterns
.in_folder("**/services")       # Any services folder at any depth
.in_folder("src/services")      # Exact src/services folder
.in_folder("**/test/**")        # Any test folder and its subfolders

# Path patterns
.in_path("src/**/*.py")                # Python files anywhere under src
.in_path("**/test/**/*_test.py")       # Test files in any test folder
```

### Recommendation

We generally recommend using string patterns with glob support unless you need very special cases. Regular expressions add extra complexity that is not necessary for most cases.

### Supported Metric Types

#### LCOM (Lack of Cohesion of Methods)

The LCOM metrics measure how well the methods and fields of a class are connected. Lower values indicate better cohesion.

```python
# LCOM96a (Henderson et al.)
metrics("src/").lcom().lcom96a().should_be_below(0.8)

# LCOM96b (Henderson et al.) - most commonly used
metrics("src/").lcom().lcom96b().should_be_below(0.7)
```

All 8 LCOM variants are available: `lcom96a()`, `lcom96b()`, `lcom1()` through `lcom5()`, and `lcomstar()`.

The LCOM96b metric is calculated as:

```
LCOM96b = (1/a) * sum((1/m) * (m - mu(Ai)))
```

Where:

- `m` is the number of methods in the class
- `a` is the number of attributes (fields) in the class
- `mu(Ai)` is the number of methods that access attribute Ai

The result is a value between 0 and 1:

- 0: perfect cohesion (all methods access all attributes)
- 1: complete lack of cohesion (each method accesses its own attribute)

#### Count Metrics

```python
metrics("src/").count().method_count().should_be_below(20)
metrics("src/").count().field_count().should_be_below(15)
metrics("src/").count().lines_of_code().should_be_below(200)
metrics("src/").count().statements().should_be_below(100)
metrics("src/").count().imports().should_be_below(20)
```

#### Distance Metrics

```python
metrics("src/").distance().abstractness().should_be_above(0.3)
metrics("src/").distance().instability().should_be_below(0.8)
metrics("src/").distance().distance_from_main_sequence().should_be_below(0.5)
```

#### Custom Metrics

```python
metrics("src/").custom_metric(
    "complexityRatio",
    "Ratio of methods to fields",
    lambda ci: len(ci.methods) / max(len(ci.fields), 1),
).should_be_below(3.0)
```

## 📐 UML Diagram Support

ArchUnitPython can validate your architecture against PlantUML diagrams, ensuring your code matches your architectural designs.

### Component Diagrams

```python
def test_component_architecture():
    diagram = """
@startuml
component [UserInterface]
component [BusinessLogic]
component [DataAccess]

[UserInterface] --> [BusinessLogic]
[BusinessLogic] --> [DataAccess]
@enduml"""

    rule = (
        project_slices("src/")
        .defined_by("src/(**)/**")
        .should()
        .adhere_to_diagram(diagram)
    )
    assert_passes(rule)
```

### Diagram from File

```python
def test_from_file():
    rule = (
        project_slices("src/")
        .defined_by("src/(**)/**")
        .should()
        .adhere_to_diagram_in_file("docs/architecture.puml")
    )
    assert_passes(rule)
```

## 📊 Library Comparison

Here's how ArchUnitPython compares to other Python architecture-enforcement libraries.

ArchUnitPython is optimized for **architecture rules as tests**: rules live next to your normal unit tests, run in pytest/unittest/CI, and fail with test-style violation messages. Broader CLI-first tools such as [Tach](https://github.com/tach-org/tach) and [Import Linter](https://github.com/seddonym/import-linter) are excellent adjacent tools, but they solve the problem through separate configuration and commands rather than a test-native ArchUnit-style API.

| Feature | **ArchUnitPython** | **Tach** | **Import Linter** | **PyTestArch** |
| ------- | ------------------ | -------- | ----------------- | -------------- |
| **Primary workflow** | ✅ Architecture rules as unit tests | ⚠️ CLI + `tach.toml` | ⚠️ CLI + contracts config | ⚠️ pytest-oriented evaluable architecture |
| **ArchUnit-style fluent API** | ✅ Yes | ❌ No | ❌ No | ⚠️ Partial |
| **Testing framework integration** | ✅ pytest, unittest, any runner | ⚠️ CI/pre-commit CLI | ⚠️ CI/pre-commit CLI | ⚠️ pytest-focused |
| **Zero runtime dependencies** | ✅ Standard library only | ⚠️ No app runtime impact, Rust-backed tool | ❌ Tool dependencies | ❌ Tool dependencies |
| **Circular dependency detection** | ✅ First-class | ⚠️ Between declared modules, without the imports | ⚠️ Contract/graph based | ❌ No |
| **File/folder dependency rules** | ✅ Glob + regex | ✅ Module config | ✅ Import contracts | ✅ Module rules |
| **Named layer rules** | ✅ `project_layers()` | ✅ Supported | ✅ Supported | ✅ Supported |
| **Transitive dependency rules** | ✅ `transitively_depend_on_files()`, with the chain | ❌ No | ✅ The default, with chains | ❌ No |
| **Multiple source roots** | ✅ `project_files(["src", "libs/x/src"])` | ✅ `source_roots` | ✅ `root_packages` | ⚠️ One root per evaluable architecture |
| **External dependency rules** | ✅ `depend_on_external_modules()` | ✅ Supported, plus declared-vs-used checks | ✅ Supported | ✅ Supported |
| **TYPE_CHECKING-aware analysis** | ✅ Configurable | ✅ `ignore_type_checking_imports`, on by default | ✅ `exclude_type_checking_imports` | ❌ No |
| **Dynamic import detection** | ✅ `importlib` + `__import__` string calls (more with `extended_dependencies`) | ⚠️ Not the core workflow | ⚠️ Not the core workflow | ⚠️ Import analysis focused |
| **Inline ignore directives** | ✅ `# archunit: ignore` | ✅ Supported | ⚠️ Config-based ignores | ⚠️ Rule/exclusion based |
| **Naming convention checks** | ✅ Files and paths | ❌ No | ❌ No | ❌ No |
| **Code metrics** | ✅ Counts, LCOM, distance metrics | ❌ No | ❌ No | ❌ No |
| **Custom rules and metrics** | ✅ Full support | ❌ No | ⚠️ Custom contracts | ⚠️ Limited custom rule composition |
| **PlantUML diagram validation** | ✅ Supported | ❌ No | ❌ No | ✅ `DiagramRule` |
| **Empty test protection** | ✅ Empty selections of files, classes, layers and slices fail by default | ⚠️ Warns on unknown modules | ✅ Errors on unknown modules and missing layers | ✅ Errors on unknown modules |
| **Files that do not parse** | ✅ Fail the rule with file, line and Python version (parsed by the Python running the tests); `allow_unparsable_files` skips them | ✅ Reported; parses newer syntax | ✅ Error; parses newer syntax | ⚠️ Raises `SyntaxError`, also on newer syntax |
| **Graph/reporting** | ✅ DOT, Mermaid, D2, CSV, JSON, HTML graph reports + metrics HTML | ✅ DOT, JSON, web graph | ✅ Browser UI | ⚠️ Optional graph visualization |
| **Best fit** | Architecture tests, CI fitness functions, metrics, diagrams | Modular monolith dependency governance | Config-driven import contracts | pytest import-boundary checks |

The most important differences:

- **Test-native by design**: ArchUnitPython rules are just Python tests, so architecture decisions are reviewed, run, and debugged in the same workflow as the rest of your test suite.
- **Broader rule surface**: dependency direction, transitive dependencies, cycles, layer policies, external modules, type-only imports, dynamic imports, naming, metrics, custom rules, and PlantUML validation live in one API.
- **False-positive protection**: empty checks fail by default, which helps catch typos in file and folder patterns before they silently make your architecture tests meaningless.
- **Quality beyond imports**: ArchUnitPython can enforce code metrics such as LCOM cohesion, field/method counts, abstractness, instability, and distance from the main sequence.

## 📢 Informative Error Messages

When a rule fails, the message states the rule with its patterns as written,
the reason given with `.because(...)`, and every offending import as
`path:line:column`, so you, your editor or a coding agent can jump straight to it:

```
Found 2 architecture violation(s):

Rule: files in folder '**/api' should not depend on files in folder '**/retrieval'
Because: the API reaches retrieval only through services
Compiled: '**/api' = /(?:^|/)(?:.*/)?api\Z/
          '**/retrieval' = /(?:^|/)(?:.*/)?retrieval\Z/

  1. File dependency violation
     src/api/bad_shortcut.py:3:1 -> src/retrieval/vector_store.py   from src.retrieval.vector_store import search
  2. File dependency violation
     src/api/bad_shortcut.py:9:5 -> src/retrieval/embedder.py   from src.retrieval.embedder import embed

Architecture rules record deliberate design decisions, so usually the right fix is to change the code. Edit, skip or loosen this rule only if your task includes that, or if you are sure the rule itself is wrong or outdated. Changing or working around a rule just to make the tests pass or to get unblocked is never the right fix.
```

Each violation starts with its kind, followed by one line per offending import
(for metrics, the measured value).
`Compiled:` shows the regular expression each glob was compiled to; it is
searched in the absolute path, with `/` as separator.

A pattern that matches nothing, usually a typo, fails the rule as an "Empty
test" instead of letting it pass silently: the files a rule checks, the files a
dependency rule targets, every pattern of a layer, the files of a slicing and the
slices a rule names, and the classes or files a metric rule measures. A cycle
rule whose files do not depend on each other is an empty test, too. The message
says which selection is empty. Distance metrics, which do not apply filters, have
no empty test. If an empty selection is intended, turn the check off with
`CheckOptions(allow_empty_tests=True)`. A layer that a rule uses but no
`.layer(...).defined_by...` defines, and a project path that does not exist,
raise a `UserError`.

Colors are for terminals only. `NO_COLOR` set to a non-empty value turns them
off; `FORCE_COLOR` turns them on (`FORCE_COLOR=0` or `false` turns them off);
`CI=true` and `TERM=dumb` turn them off; otherwise output is colored when
standard output is a terminal. pytest captures output, so its failure messages
are plain unless you set `FORCE_COLOR=1`.

## 📝 Debug Logging & Configuration

Logging is disabled by default. Enable it per check to inspect file discovery,
graph extraction and cache use, selector decisions, edge projections, class
analysis, metric values, and the resulting violations. File, layer, slice,
count/LCOM/distance, and custom metric checks use the same logging options.

| Level | What you see |
| --- | --- |
| `error` | Analysis exceptions (the original exception is still raised). |
| `warn` | Failed check summaries and every violation, plus errors. |
| `info` | Check start, completion, duration, and violations, plus errors. |
| `debug` | All of the above, plus rule configuration, discovered files, dependencies, cache decisions, selector matches, projected/omitted edges, classes, and measured values. |

### Enabling Debug Logging

```python
from archunitpython import CheckOptions, LoggingOptions, project_files

rule = project_files("src/").should().have_no_cycles()

options = CheckOptions(
    logging=LoggingOptions(
        enabled=True,
        level="debug",       # "error" | "warn" | "info" | "debug"
        log_file=True,       # Creates a unique timestamped file in logs/
    ),
)

violations = rule.check(options)
```

For example, a debug trace includes entries like these (paths and timings depend
on your project):

```text
[INFO] Starting check: CycleFreeFileCondition
[DEBUG] Graph cache miss
[DEBUG] Discovered file: /project/src/api.py
[DEBUG] Processing file: /project/src/api.py
[DEBUG] Dependency: /project/src/api.py -> /project/src/storage.py; external=False; kinds=[]
[DEBUG] Projection: /project/src/api.py -> /project/src/storage.py becomes /project/src/api.py -> /project/src/storage.py
[INFO] Finished check: CycleFreeFileCondition - 0 violation(s) (0.002s)
```

Console diagnostics use the standard `archunitpython` logger when handlers are
configured, respecting their levels and formatting; otherwise they go to stderr.
For pytest live logs, use `pytest --log-cli-level=DEBUG`. You can also configure
Python's standard `logging` module in your application.

### Save detailed inspection without console noise

```python
options = CheckOptions(logging=LoggingOptions(
    enabled=True,
    level="debug",
    console=False,
    log_file=True,
    log_path="logs/architecture.log",
    append_to_log_file=True,
))
violations = rule.check(options)
```

File logs are UTF-8, timestamped, and contain no added ANSI colors. Automatic
paths are unique per check; an explicit `log_path` replaces that path.
`append_to_log_file=False` overwrites an explicit file at the start of each check.
Each check closes its own output file and isolates its diagnostics from nested
and concurrent checks. Use separate paths when concurrent checks write to files.
Diagnostic output is best effort: an unavailable file or failing logging handler
does not change rule results or hide analysis exceptions. Debug inspection does
not re-run custom predicates or metric calculations.

### Format results independently of logging

```python
from archunitpython import assert_passes, format_violations

print(format_violations(violations))               # Detect terminal colors
text = format_violations(violations, color=False)  # Stable plain text for artifacts
assert_passes(rule, options, color=False)         # Plain assertion failure
```

Pass `color=True` to explicitly request ANSI styling; a non-empty `NO_COLOR`
always wins. The numbered report, rationale, and details remain available at
every log level, including when logging is disabled. Each violation still starts
with its kind (such as `File dependency violation`); for dependency rules, the
lines below it changed to one `path:line:column -> target   import` line per
offending import.
`assert_passes` also prints the rule itself (`Rule:` and `Compiled:`) above the
violations.

### CI Pipeline Integration

```yaml
# GitHub Actions
- name: Run Architecture Tests
  run: pytest tests/test_architecture.py -v

- name: Upload Test Logs
  if: always()
  uses: actions/upload-artifact@v3
  with:
    name: architecture-test-logs
    path: logs/
```

## 🏈 Architecture Fitness Functions

The features of ArchUnitPython can very well be used as architectural fitness functions. See [here](https://www.thoughtworks.com/en-de/insights/articles/fitness-function-driven-development) for more information about that topic.

## 🔲 Core Modules

| Module      | Description                    | Status       |
| ----------- | ------------------------------ | ------------ |
| **Files**   | File and folder based rules    | Stable       |
| **Metrics** | Code quality metrics           | Stable       |
| **Slices**  | Architecture slicing           | Stable       |
| **Graph**   | Dependency graph reports       | Experimental |
| **Testing** | Test framework integration     | Stable       |
| **Common**  | Shared utilities               | Stable       |
| **Reports** | Generate HTML reports          | Experimental |

### ArchUnitPython uses ArchUnitPython

We use ourselves to ensure the architectural rules for this repository.

## 🦊 Contributing

We highly appreciate contributions. See [Contributing](CONTRIBUTING.md) for the full workflow.

- Use feature branches and open pull requests against `main`.
- Use [Conventional Commits](https://www.conventionalcommits.org/) so releases can be versioned automatically.
- Do not bump versions manually for normal feature or fix work; semantic-release updates `pyproject.toml`, `src/archunitpython/__init__.py`, and `CHANGELOG.md`.
- CI checks linting, typing, tests, package builds, and release metadata sync.

## ℹ️ FAQ

**Q: What Python testing frameworks are supported?**

ArchUnitPython works with pytest, unittest, and any other testing framework. We recommend pytest with `assert_passes()`.

**Q: What Python versions are supported?**

Python 3.10 and above.

**Q: Does ArchUnitPython have any runtime dependencies?**

No. ArchUnitPython uses only the Python standard library. Development dependencies (pytest, mypy, ruff) are optional.

**Q: How does it analyze Python imports?**

ArchUnitPython uses Python's built-in `ast` module to parse source files and resolve imports. It handles absolute imports, relative imports, and package imports.

**Q: How do I handle false positives in architecture rules?**

Use the filtering and targeting capabilities to exclude specific files or patterns. You can filter by file paths, class names, or custom predicates to fine-tune your rules.

## 📅 Plans

ArchUnitPython is the Python port of ArchUnitTS. We plan to keep it in sync with the TypeScript version's features, and extend it with Python-specific capabilities.

## 🐣 Origin Story

ArchUnitPython started as the Python port of [ArchUnitTS](https://github.com/LukasNiessen/ArchUnitTS). With the rise of LLMs and AI integration, enforcing architectural boundaries and QA in general has become more critical than ever -- especially in Python, the dominant language in the AI/ML ecosystem.

## 💟 Community

### Maintainers

- **[LukasNiessen](https://github.com/LukasNiessen)** - Creator and main maintainer

### Contributors

<a href="https://github.com/LukasNiessen/ArchUnitPython/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=LukasNiessen/ArchUnitPython&max=1000&contributors=10" />
</a>

### Questions

Found a bug? Want to discuss features?

- Submit an [issue on GitHub](https://github.com/LukasNiessen/ArchUnitPython/issues/new/choose)
- Join our [GitHub Discussions](https://github.com/LukasNiessen/ArchUnitPython/discussions)

If ArchUnitPython helps your project, please consider:

- Starring the repository 💚
- Sponsoring development via [GitHub Sponsors](https://github.com/sponsors/LukasNiessen)
- Suggesting new features 💭
- Contributing code or documentation ⌨️

### Star History

[![Star History Chart](https://star-history.dera.page/svg?repos=LukasNiessen/ArchUnitPython&type=Date)](https://star-history.dera.page/#LukasNiessen/ArchUnitPython&Date)

## 📄 License

This project is under the **MIT** license.

---

<p align="center">
  <a href="#top"><strong>Go Back to Top</strong></a>
</p>

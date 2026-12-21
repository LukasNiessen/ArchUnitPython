import re

import pytest

from archunitpython import format_violations
from archunitpython.common.projection.types import ProjectedEdge
from archunitpython.files.assertion.cycle_free import ViolatingCycle


@pytest.fixture
def violations():
    return [
        ViolatingCycle(
            cycle=[
                ProjectedEdge(source_label="api.py", target_label="db.py"),
                ProjectedEdge(source_label="db.py", target_label="api.py"),
            ]
        )
    ]


@pytest.fixture(autouse=True)
def color_environment(monkeypatch):
    for name in ("NO_COLOR", "FORCE_COLOR", "CI", "TERM"):
        monkeypatch.delenv(name, raising=False)


def test_colored_output_preserves_plain_text(violations):
    plain = format_violations(violations, because="keep boundaries clear", color=False)
    colored = format_violations(violations, because="keep boundaries clear", color=True)
    assert "\x1b[1;31m" in colored
    assert "\x1b[34m" in colored
    assert re.sub(r"\x1b\[[0-9;]*m", "", colored) == plain
    assert "  1. Circular dependency detected\n     api.py -> db.py\n     db.py -> api.py" in plain


@pytest.mark.parametrize(
    "environment",
    [{"NO_COLOR": "1"}, {"CI": "true"}, {"TERM": "dumb"}, {"FORCE_COLOR": "0"}],
)
def test_environment_disables_auto_color(violations, monkeypatch, environment):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    for key, value in environment.items():
        monkeypatch.setenv(key, value)
    assert "\x1b[" not in format_violations(violations)


def test_terminal_gets_colors(violations, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    assert "\x1b[" in format_violations(violations)


def test_redirected_output_is_plain(violations, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert "\x1b[" not in format_violations(violations)


@pytest.mark.parametrize("value", ["1", "true", ""])
def test_force_color_colors_redirected_output(violations, monkeypatch, value):
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("FORCE_COLOR", value)
    assert "\x1b[" in format_violations(violations)


@pytest.mark.parametrize("value", ["0", "false", "FALSE"])
def test_force_color_off_disables_colors_in_terminal(violations, monkeypatch, value):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setenv("FORCE_COLOR", value)
    assert "\x1b[" not in format_violations(violations)


def test_no_color_wins_over_force_color(violations, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert "\x1b[" not in format_violations(violations)
    assert "\x1b[" not in format_violations(violations, color=True)


def test_empty_no_color_does_not_disable_colors(violations, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setenv("NO_COLOR", "")
    assert "\x1b[" in format_violations(violations)


def test_success_color_and_explicit_no_color(monkeypatch):
    assert "\x1b[32m" in format_violations([], color=True)
    assert format_violations([], color=False) == "No violations found."
    monkeypatch.setenv("NO_COLOR", "1")
    assert format_violations([], color=True) == "No violations found."

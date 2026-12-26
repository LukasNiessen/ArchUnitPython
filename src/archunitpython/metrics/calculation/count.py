"""Count metrics: method count, field count, lines of code, etc."""

from __future__ import annotations

import ast

from archunitpython.common.extraction.source import (
    UnparsableFileError,
    parse_source,
    read_source,
)
from archunitpython.metrics.common.types import ClassInfo


class MethodCountMetric:
    """Number of methods in a class."""

    name = "MethodCount"
    description = "Number of methods in a class"

    def calculate(self, class_info: ClassInfo) -> float:
        return float(len(class_info.methods))


class FieldCountMetric:
    """Number of fields in a class."""

    name = "FieldCount"
    description = "Number of fields in a class"

    def calculate(self, class_info: ClassInfo) -> float:
        return float(len(class_info.fields))


class LinesOfCodeMetric:
    """Number of non-blank, non-comment lines in a file."""

    name = "LinesOfCode"
    description = "Number of non-blank, non-comment lines"

    def calculate_from_file(self, file_path: str) -> float:
        try:
            lines = read_source(file_path).splitlines()
        except OSError:
            return 0.0

        count = 0
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                count += 1
        return float(count)


class _SyntaxTreeMetric:
    """A file metric computed from the file's syntax tree."""

    def calculate_from_file(self, file_path: str) -> float:
        """Return the metric for a file, 0 if it cannot be read or does not parse."""
        try:
            _, tree = parse_source(file_path)
        except UnparsableFileError:
            return 0.0
        return self.calculate_from_tree(tree)

    def calculate_from_tree(self, tree: ast.Module) -> float:
        raise NotImplementedError


class StatementCountMetric(_SyntaxTreeMetric):
    """Number of AST statements in a file."""

    name = "StatementCount"
    description = "Number of statements in a file"

    def calculate_from_tree(self, tree: ast.Module) -> float:
        return float(sum(isinstance(node, ast.stmt) for node in ast.walk(tree)))


class ImportCountMetric(_SyntaxTreeMetric):
    """Number of import statements in a file."""

    name = "ImportCount"
    description = "Number of import statements in a file"

    def calculate_from_tree(self, tree: ast.Module) -> float:
        return float(sum(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(tree)))


class ClassCountMetric(_SyntaxTreeMetric):
    """Number of class definitions in a file."""

    name = "ClassCount"
    description = "Number of class definitions in a file"

    def calculate_from_tree(self, tree: ast.Module) -> float:
        return float(sum(isinstance(node, ast.ClassDef) for node in ast.walk(tree)))


class FunctionCountMetric(_SyntaxTreeMetric):
    """Number of top-level function definitions in a file."""

    name = "FunctionCount"
    description = "Number of top-level function definitions in a file"

    def calculate_from_tree(self, tree: ast.Module) -> float:
        return float(
            sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in tree.body)
        )

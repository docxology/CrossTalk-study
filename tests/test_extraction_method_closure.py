"""The page producer identity must cover the actual bounded local Python import closure."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import override

from pydantic import TypeAdapter

from crosstalk.extraction_method import EXTRACTION_IMPLEMENTATION_FILES


class LocalImports(ast.NodeVisitor):
    """Mutable visitor accumulates import edges while stdlib dispatches the open AST hierarchy."""

    def __init__(self, directory: Path) -> None:
        self.names: set[str] = set()
        self.directory: Path = directory

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module
        if module is not None:
            assert node.level <= 1
            if node.level == 1:
                self.names.add(module)
            elif module == "crosstalk":
                self.names.update(
                    alias.name
                    for alias in node.names
                    if (self.directory / (alias.name + ".py")).is_file()
                )
            elif module.startswith("crosstalk."):
                self.names.add(module.removeprefix("crosstalk."))

    @override
    def visit_Import(self, node: ast.Import) -> None:
        self.names.update(
            alias.name.removeprefix("crosstalk.")
            for alias in node.names
            if alias.name.startswith("crosstalk.")
        )


def test_extractor_producer_binds_the_actual_transitive_local_import_closure() -> None:
    # Given actual proposal source, package initialization and filesystem helpers.
    directory = Path(__file__).parents[1] / "src/crosstalk"
    pending = {"__init__", "extract", "extraction_method"}
    visited: set[str] = set()
    # When its bounded local import graph is parsed independently of the declared hash list.
    while pending - visited:
        assert len(visited) < 100
        name = min(pending - visited)
        visited.add(name)
        visitor = LocalImports(directory)
        _ = TypeAdapter(type(None)).validate_python(
            visitor.visit(ast.parse((directory / (name + ".py")).read_bytes()))
        )
        pending.update(visitor.names)
    # Then any newly imported helper must join the producer identity before a cache can be reused.
    declared = set(EXTRACTION_IMPLEMENTATION_FILES)
    assert len(declared) == len(EXTRACTION_IMPLEMENTATION_FILES)
    assert {name + ".py" for name in visited} == declared

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SymbolRecord:
    name: str
    kind: str
    path: str
    line: int
    parent: str | None = None

    def to_line(self) -> str:
        qualified_name = f"{self.parent}.{self.name}" if self.parent else self.name
        return f"{self.path}:{self.line} {self.kind} {qualified_name}"


class SymbolIndex:
    SKIP_PARTS = {".git", ".coding-agent", ".venv", "venv", "__pycache__"}

    def __init__(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).resolve()

    def list_symbols(
        self,
        *,
        query: str | None = None,
        kind: str | None = None,
        path: str | None = None,
        max_symbols: int = 200,
    ) -> list[SymbolRecord]:
        records = []
        for file_path in self._iter_python_files(path):
            records.extend(self._index_python_file(file_path))

        filtered = [record for record in records if self._matches(record, query=query, kind=kind)]
        return filtered[:max_symbols]

    def _iter_python_files(self, path: str | None) -> list[Path]:
        root = (self.workspace_root / path).resolve() if path else self.workspace_root
        if root != self.workspace_root and self.workspace_root not in root.parents:
            raise ValueError(f"path escapes workspace: {path}")
        if root.is_file():
            candidates = [root]
        else:
            candidates = sorted(root.rglob("*.py"))
        return [candidate for candidate in candidates if candidate.suffix == ".py" and not self._is_skipped(candidate)]

    def _index_python_file(self, file_path: Path) -> list[SymbolRecord]:
        try:
            tree = ast.parse(file_path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            return []

        relative_path = str(file_path.relative_to(self.workspace_root))
        records: list[SymbolRecord] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                records.append(SymbolRecord(name=node.name, kind="function", path=relative_path, line=node.lineno))
            elif isinstance(node, ast.ClassDef):
                records.append(SymbolRecord(name=node.name, kind="class", path=relative_path, line=node.lineno))
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        records.append(SymbolRecord(name=child.name, kind="method", path=relative_path, line=child.lineno, parent=node.name))
        return records

    def _is_skipped(self, path: Path) -> bool:
        relative = path.relative_to(self.workspace_root)
        return any(part in self.SKIP_PARTS for part in relative.parts)

    def _matches(self, record: SymbolRecord, *, query: str | None, kind: str | None) -> bool:
        if kind is not None and record.kind != kind:
            return False
        if query is None:
            return True
        haystack = f"{record.parent or ''}.{record.name}".lower()
        return query.lower() in haystack

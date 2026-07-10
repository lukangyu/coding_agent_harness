from __future__ import annotations

from coding_agent_harness.workspace.symbols import SymbolIndex


def test_symbol_index_finds_python_functions_classes_and_methods(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "service.py").write_text(
        "\n".join(
            [
                "def helper():",
                "    pass",
                "",
                "async def fetch():",
                "    pass",
                "",
                "class Service:",
                "    def run(self):",
                "        pass",
                "",
            ]
        ),
        encoding="utf-8",
    )

    records = SymbolIndex(tmp_path).list_symbols()

    assert [(record.kind, record.name, record.path, record.line, record.parent) for record in records] == [
        ("function", "helper", "src/service.py", 1, None),
        ("function", "fetch", "src/service.py", 4, None),
        ("class", "Service", "src/service.py", 7, None),
        ("method", "run", "src/service.py", 8, "Service"),
    ]


def test_symbol_index_filters_by_query_kind_and_path(tmp_path):
    (tmp_path / "app.py").write_text("def build_app():\n    pass\n", encoding="utf-8")
    (tmp_path / "worker.py").write_text("def build_worker():\n    pass\nclass Worker:\n    pass\n", encoding="utf-8")

    records = SymbolIndex(tmp_path).list_symbols(query="build", kind="function", path="worker.py")

    assert [(record.kind, record.name, record.path) for record in records] == [("function", "build_worker", "worker.py")]


def test_symbol_index_skips_syntax_error_files(tmp_path):
    (tmp_path / "good.py").write_text("def ok():\n    pass\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")

    records = SymbolIndex(tmp_path).list_symbols()

    assert [record.name for record in records] == ["ok"]


def test_symbol_index_respects_max_symbols(tmp_path):
    (tmp_path / "many.py").write_text("\n".join(f"def fn_{index}():\n    pass" for index in range(5)), encoding="utf-8")

    records = SymbolIndex(tmp_path).list_symbols(max_symbols=2)

    assert [record.name for record in records] == ["fn_0", "fn_1"]

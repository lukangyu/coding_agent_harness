from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolate_global_little_code_config(monkeypatch, tmp_path):
    monkeypatch.setenv("LITTLE_CODE_CONFIG_HOME", str(tmp_path / "global-little-code"))

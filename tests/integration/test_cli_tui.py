import sys

from coding_agent_harness import cli


def test_cli_tui_dispatches_workspace_and_optional_model_script(monkeypatch, tmp_path):
    captured = {}

    def fake_run_tui(*, workspace, model_script_path):
        captured["workspace"] = workspace
        captured["model_script_path"] = model_script_path

    monkeypatch.setattr("coding_agent_harness.tui.app.run_tui", fake_run_tui)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "coding-agent-harness",
            "tui",
            "--workspace",
            str(tmp_path),
            "--model-script",
            str(tmp_path / "model.json"),
        ],
    )

    assert cli.main() == 0
    assert captured == {
        "workspace": tmp_path,
        "model_script_path": tmp_path / "model.json",
    }


def test_little_code_starts_tui_in_current_directory(monkeypatch, tmp_path):
    captured = {}

    def fake_run_tui(*, workspace, model_script_path):
        captured["workspace"] = workspace
        captured["model_script_path"] = model_script_path

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("coding_agent_harness.tui.app.run_tui", fake_run_tui)
    monkeypatch.setattr(sys, "argv", ["little_code"])

    assert cli.little_code_main() == 0
    assert captured == {
        "workspace": tmp_path,
        "model_script_path": None,
    }


def test_little_code_accepts_workspace_and_model_script_overrides(monkeypatch, tmp_path):
    captured = {}

    def fake_run_tui(*, workspace, model_script_path):
        captured["workspace"] = workspace
        captured["model_script_path"] = model_script_path

    target = tmp_path / "project"
    script = tmp_path / "model.json"
    monkeypatch.setattr("coding_agent_harness.tui.app.run_tui", fake_run_tui)
    monkeypatch.setattr(
        sys,
        "argv",
        ["little_code", "--workspace", str(target), "--model-script", str(script)],
    )

    assert cli.little_code_main() == 0
    assert captured == {
        "workspace": target,
        "model_script_path": script,
    }

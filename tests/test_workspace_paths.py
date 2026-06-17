import os

from ok import OK
from ok.util.file import workspace_path_candidates


def test_apply_working_directory_keeps_project_paths_relative(tmp_path, monkeypatch):
    project_root = tmp_path / "repo"
    project_root.mkdir()
    monkeypatch.chdir(project_root)

    config = {
        "working_directory": "panghu",
        "template_matching": {"coco_feature_json": "ok_templates/coco_annotations.json"},
        "behavior_tree": {"tree_folder": "ok_tasks/trees"},
    }

    OK.__new__(OK)._apply_working_directory(config)

    assert os.getcwd() == str(project_root / "panghu")
    assert config["project_root"] == str(project_root)
    assert config["resolved_working_directory"] == str(project_root / "panghu")
    assert config["template_matching"]["coco_feature_json"] == "ok_templates/coco_annotations.json"
    assert config["behavior_tree"]["tree_folder"] == "ok_tasks/trees"


def test_workspace_path_candidates_prefers_configured_workspace(tmp_path, monkeypatch):
    cwd = tmp_path / "current"
    workspace = tmp_path / "workspace"
    project_root = tmp_path / "repo"
    cwd.mkdir()
    workspace.mkdir()
    project_root.mkdir()
    monkeypatch.chdir(cwd)

    candidates = workspace_path_candidates(
        "ok_templates/coco_annotations.json",
        {
            "project_root": str(project_root),
            "resolved_working_directory": str(workspace),
        },
    )

    assert candidates == [
        str(workspace / "ok_templates" / "coco_annotations.json"),
        str(cwd / "ok_templates" / "coco_annotations.json"),
        str(project_root / "ok_templates" / "coco_annotations.json"),
    ]

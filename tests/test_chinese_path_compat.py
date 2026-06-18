import json
import os

import numpy as np

from ok.util.image_io import cv_imread, cv_imwrite


def test_cv_image_io_supports_chinese_paths(tmp_path):
    folder = tmp_path / "自动化测试"
    path = folder / "模板截图.png"
    image = np.zeros((12, 16, 3), dtype=np.uint8)
    image[:, :] = (10, 120, 240)

    assert cv_imwrite(path, image)

    loaded = cv_imread(path)

    assert loaded is not None
    assert loaded.shape == image.shape
    assert loaded[0, 0].tolist() == [10, 120, 240]


def test_nikke_entry_allows_non_ascii_path():
    import run_nikke_behavior_tree

    assert run_nikke_behavior_tree.config["allow_non_ascii_path"] is True


def test_nikke_entry_forces_dark_theme_config(tmp_path, monkeypatch):
    import run_nikke_gui

    ui_config = tmp_path / "configs" / "ui_config.json"
    ui_config.parent.mkdir()
    ui_config.write_text(
        json.dumps({"QFluentWidgets": {"ThemeMode": "Light"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(run_nikke_gui, "REPO_ROOT", tmp_path)

    run_nikke_gui._force_nikke_dark_theme()

    data = json.loads(ui_config.read_text(encoding="utf-8"))
    assert data["QFluentWidgets"]["ThemeMode"] == "Dark"

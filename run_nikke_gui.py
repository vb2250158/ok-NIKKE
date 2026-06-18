import copy
import json
from pathlib import Path

from ok import OK

from run_nikke_behavior_tree import config

REPO_ROOT = Path(__file__).resolve().parent


def patch_qfluentwidgets_setting_icon():
    try:
        from qfluentwidgets.components.settings import setting_card
        from qfluentwidgets.components.widgets.icon_widget import IconWidget

        def compatible_init(self, icon=None, parent=None):
            IconWidget.__init__(self, parent)
            self._icon = icon

        setting_card.SettingIconWidget.__init__ = compatible_init
    except Exception:
        pass


def _force_nikke_dark_theme():
    ui_config = REPO_ROOT / "configs" / "ui_config.json"
    if ui_config.exists():
        data = json.loads(ui_config.read_text(encoding="utf-8"))
    else:
        data = {}
    data.setdefault("QFluentWidgets", {})["ThemeMode"] = "Dark"
    ui_config.parent.mkdir(parents=True, exist_ok=True)
    ui_config.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")


def main():
    patch_qfluentwidgets_setting_icon()
    _force_nikke_dark_theme()
    gui_config = copy.deepcopy(config)
    gui_config["use_gui"] = True
    gui_config["check_mutex"] = False
    gui_config["windows"]["start_exe"] = False
    gui_config["onetime_tasks"] = []
    gui_config["trigger_tasks"] = []
    OK(gui_config).start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

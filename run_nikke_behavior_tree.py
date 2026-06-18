import copy

from ok import OK


config = {
    "gui_title": "NIKKE OK",
    "version": "dev-nikke",
    "debug": True,
    "use_gui": False,
    "check_mutex": False,
    "allow_non_ascii_path": True,
    "analytics": None,
    "config_folder": "configs_nikke",
    "screenshots_folder": "screenshots",
    "click_screenshots_folder": "click_screenshots",
    "template_matching": {
        "coco_feature_json": "ok_templates/coco_annotations.json",
        "default_horizontal_variance": 0.08,
        "default_vertical_variance": 0.08,
        "default_threshold": 0.72,
    },
    "behavior_tree": {
        "tree_folder": "ok_tasks/trees",
    },
    "windows": {
        "title": None,
        "exe": ["nikke.exe", "NIKKE.exe", "nikke_launcher.exe", "nikke_launcher_hmt.exe"],
        "hwnd_class": None,
        "start_exe": True,
        "interaction": ["SendInput", "Pynput", "PostMessage", "ForegroundPostMessage", "PyDirect"],
        "capture_method": ["WGC", "BitBlt", "DXGI"],
    },
    "onetime_tasks": [],
    "trigger_tasks": [],
}


def main():
    ok = OK(copy.deepcopy(config))
    return 0 if ok.start() else 1


if __name__ == "__main__":
    raise SystemExit(main())

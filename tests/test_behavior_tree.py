import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ok.task.behavior_tree import (
    BehaviorTreeParamSpec,
    BehaviorTreeLoader,
    BehaviorTreeRegistry,
    BehaviorTreeRunner,
    BehaviorTreeStatus,
    BehaviorTreeTask,
    BehaviorTreeValidationError,
    VISIBLE_IN_TASK_LIST_KEY,
    behavior_tree_node_type_specs,
    behavior_tree_supported_node_types,
    create_default_behavior_tree,
    register_behavior_tree_extensions,
    save_behavior_tree_frame,
    validate_behavior_tree,
)
from ok.gui.Communicate import communicate
from ok.task.ocr_errors import OCRUnavailableError
from ok.task.visual_flow_runtime import (
    VISUAL_FLOW_PATH_KEY,
    VISUAL_FLOW_STACK_KEY,
    VISUAL_FLOW_UID_KEY,
)


class DummyExecutor:
    def __init__(self):
        self.onetime_tasks = []
        self.trigger_tasks = []
        self.exit_event = threading.Event()
        self.feature_set = None
        self.interaction = DummyInteraction()
        self.scene = None

    def remove_onetime_task(self, task):
        if task in self.onetime_tasks:
            self.onetime_tasks.remove(task)
            return True
        return False

    def sleep(self, timeout):
        return None

    def reset_scene(self, check_enabled=True):
        return None


class DummyInteraction:
    def on_run(self):
        return None


class DummyApp:
    headless = True

    def tr(self, message):
        return message


class DummyTask:
    def __init__(self):
        self.info = {}
        self.slept = []
        self.shots = []

    def info_set(self, key, value):
        self.info[key] = value

    def sleep(self, seconds):
        self.slept.append(seconds)

    def screenshot(self, name, show_box=False):
        self.shots.append((name, show_box))


class TemplateTask(DummyTask):
    def __init__(self):
        super().__init__()
        self.executor = SimpleNamespace(feature_set=object())
        self.found_box = DummyBox(10, 20, 30, 40)
        self.visible_templates = {"Start"}
        self.find_calls = []
        self.clicks = []
        self.swipes = []
        self.relative_swipes = []
        self.wait_until_calls = []
        self.foreground_calls = 0
        self.width = 1000
        self.height = 500

    def find_one(self, feature_name=None, **kwargs):
        self.find_calls.append((feature_name, kwargs))
        if feature_name in self.visible_templates:
            return self.found_box
        return None

    def click_box(self, box, relative_x=0.5, relative_y=0.5, after_sleep=0):
        self.clicks.append((box, relative_x, relative_y, after_sleep))
        return True

    def ensure_in_front(self):
        self.foreground_calls += 1

    def swipe_relative(self, from_x, from_y, to_x, to_y, duration=0.5, settle_time=0):
        self.relative_swipes.append((from_x, from_y, to_x, to_y, duration, settle_time))

    def swipe(self, from_x, from_y, to_x, to_y, duration=0.5, after_sleep=0.1, settle_time=0):
        self.swipes.append((from_x, from_y, to_x, to_y, duration, after_sleep, settle_time))

    def wait_until(self, condition, time_out=0, pre_action=None, post_action=None, settle_time=-1,
                   raise_if_not_found=False):
        self.wait_until_calls.append((time_out, settle_time, raise_if_not_found))
        result = condition()
        return result if result else None


class OCRClickTask(DummyTask):
    def __init__(self):
        super().__init__()
        self.ocr_clicks = []
        self.ocr_calls = []
        self.ocr_result = [object()]

    def wait_click_ocr(self, **kwargs):
        self.ocr_clicks.append(kwargs)
        return object()

    def ocr(self, **kwargs):
        self.ocr_calls.append(kwargs)
        return self.ocr_result


class TemplateOCRTask(TemplateTask):
    def __init__(self):
        super().__init__()
        self.ocr_clicks = []
        self.ocr_calls = []
        self.ocr_result = [object()]

    def wait_click_ocr(self, **kwargs):
        self.ocr_clicks.append(kwargs)
        return object()

    def ocr(self, **kwargs):
        self.ocr_calls.append(kwargs)
        return self.ocr_result


class UnavailableOCRTask(OCRClickTask):
    def wait_click_ocr(self, **kwargs):
        self.ocr_clicks.append(kwargs)
        raise OCRUnavailableError("OCR is not configured")

    def ocr(self, **kwargs):
        self.ocr_calls.append(kwargs)
        raise OCRUnavailableError("OCR is not configured")


class DummyBox:
    def __init__(self, x, y, width, height):
        self.x = x
        self.y = y
        self.width = width
        self.height = height

    def relative_with_variance(self, relative_x=0.5, relative_y=0.5):
        return int(self.x + self.width * relative_x), int(self.y + self.height * relative_y)


def write_tree(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_loader_empty_directory(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))

    assert loader.refresh(emit=False) == []
    assert executor.onetime_tasks == []


def test_loader_registers_and_removes_json_tasks(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    tree = create_default_behavior_tree("测试任务")
    tree["description"] = "说明"
    path = tmp_path / "tree.json"
    write_tree(path, tree)

    tasks = loader.refresh(emit=False)

    assert len(tasks) == 1
    assert isinstance(tasks[0], BehaviorTreeTask)
    assert tasks[0].name == "测试任务"
    assert tasks[0].description == "说明"
    assert tasks[0] in executor.onetime_tasks

    path.unlink()
    loader.refresh(emit=False)

    assert executor.onetime_tasks == []
    assert loader.tasks_by_path == {}


def test_loader_invalid_json_does_not_block_valid_tree(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    write_tree(tmp_path / "valid.json", create_default_behavior_tree("有效任务"))
    (tmp_path / "bad.json").write_text("{bad", encoding="utf-8")

    tasks = loader.refresh(emit=False)

    assert [task.name for task in tasks] == ["有效任务"]
    assert len(loader.errors) == 1


def test_loader_registers_multiple_json_and_refreshes_existing_task(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    first = create_default_behavior_tree("第一个")
    second = create_default_behavior_tree("第二个")
    first_path = tmp_path / "a.json"
    second_path = tmp_path / "b.json"
    write_tree(first_path, first)
    write_tree(second_path, second)

    tasks = loader.refresh(emit=False)

    assert [task.name for task in tasks] == ["第一个", "第二个"]
    assert len(executor.onetime_tasks) == 2

    original_task = loader.tasks_by_path[str(first_path)]
    first["name"] = "第一个更新"
    first["description"] = "新说明"
    first["uid"] = "changed-tree-uid"
    write_tree(first_path, first)
    loader.refresh(emit=False)

    assert loader.tasks_by_path[str(first_path)] is original_task
    assert original_task.tree_uid == "changed-tree-uid"
    assert original_task.name == "第一个更新"
    assert original_task.description == "新说明"
    assert len(executor.onetime_tasks) == 2


def test_loader_unloads_existing_task_when_json_becomes_invalid(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    path = tmp_path / "tree.json"
    write_tree(path, create_default_behavior_tree("会变坏"))
    loader.refresh(emit=False)
    assert len(executor.onetime_tasks) == 1

    path.write_text("{bad", encoding="utf-8")
    tasks = loader.refresh(emit=False)

    assert tasks == []
    assert executor.onetime_tasks == []
    assert str(path) in loader.errors


def test_loader_persists_missing_node_uids_and_uses_tree_json_as_config(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    data = {
        "schemaVersion": 1,
        "name": "缺 UID",
        "root": {
            "type": "sequence",
            "name": "root",
            "children": [],
        },
    }
    path = tmp_path / "tree.json"
    write_tree(path, data)

    loader.refresh(emit=False)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["uid"]
    assert saved["root"]["uid"]
    assert loader.tasks_by_path[str(path)].config.config_file == str(path)


def test_validate_rejects_duplicate_uids_and_leaf_children():
    data = create_default_behavior_tree("坏树")
    root_uid = data["root"]["uid"]
    data["root"]["children"] = [
        {
            "uid": root_uid,
            "type": "wait",
            "name": "duplicate",
            "params": {"seconds": 1},
        }
    ]
    with pytest.raises(BehaviorTreeValidationError):
        validate_behavior_tree(data)

    leaf_with_child = create_default_behavior_tree("坏叶子")
    leaf_with_child["root"] = {
        "uid": "root",
        "type": "wait",
        "name": "wait",
        "params": {"seconds": 1},
        "children": [
            {"uid": "child", "type": "wait", "name": "child", "params": {"seconds": 1}}
        ],
    }
    with pytest.raises(BehaviorTreeValidationError):
        validate_behavior_tree(leaf_with_child)


def test_registry_rejects_duplicate_names_by_default():
    registry = BehaviorTreeRegistry()
    registry.register_action("same", lambda context, params: True)
    registry.register_condition("same", lambda context, params: True)

    with pytest.raises(BehaviorTreeValidationError):
        registry.register_action("same", lambda context, params: False)
    with pytest.raises(BehaviorTreeValidationError):
        registry.register_condition("same", lambda context, params: False)

    registry.register_action("same", lambda context, params: False, replace=True)
    assert registry.action("same")(None, {}) is False


def test_save_behavior_tree_frame_sanitizes_name_and_writes_png(tmp_path):
    frame = np.zeros((12, 16, 3), dtype=np.uint8)
    task = SimpleNamespace(
        executor=SimpleNamespace(config={"screenshots_folder": str(tmp_path / "shots")})
    )

    path = save_behavior_tree_frame(task, "Level:1/截图?*", frame)

    assert path is not None
    saved_path = tmp_path / "shots" / "behavior_tree"
    file_name = Path(path).name
    assert str(path).startswith(str(saved_path))
    assert path.endswith(".png")
    assert ":" not in file_name
    assert "?" not in file_name
    assert "*" not in file_name
    assert (saved_path / file_name).exists()


def test_registry_exposes_callable_parameter_specs():
    registry = BehaviorTreeRegistry()
    registry.register_action(
        "configured",
        lambda context, params: True,
        params=[BehaviorTreeParamSpec("speed", "float", "Speed", 1.5)],
    )
    registry.register_condition(
        "visible",
        lambda context, params: True,
        params=[BehaviorTreeParamSpec("target", "string", "Target", "")],
    )

    assert registry.action_names() == ["configured"]
    assert registry.condition_names() == ["visible"]
    assert registry.action_spec("configured").params[0].name == "speed"
    assert registry.condition_spec("visible").params[0].label == "Target"


def test_node_types_are_discovered_from_node_type_subclasses():
    specs = behavior_tree_node_type_specs()
    by_type = {spec.node_type: spec for spec in specs}

    assert behavior_tree_supported_node_types() == set(by_type)
    assert by_type["sequence"].category == "Composite Node"
    assert by_type["condition"].category == "Condition Node"
    assert by_type["action"].category == "Action Node"
    assert by_type["subtree"].category == "Action Node"
    assert by_type["retry"].category == "Decorator Node"


def test_behavior_tree_task_exposes_parent_subtree_node_switch(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    tree = create_default_behavior_tree("游戏流程")
    tree["root"]["children"] = [
        {
            "uid": "delete-save",
            "type": "subtree",
            "name": "删除存档",
            "params": {"tree_path": "delete_save.json"},
        },
        {
            "uid": "collect-mail",
            "type": "subtree",
            "name": "收取邮件",
            "enabled": False,
            "params": {"tree_path": "collect_mail.json"},
        },
    ]
    path = tmp_path / "parent.json"
    write_tree(path, tree)

    tasks = loader.refresh(emit=False)

    assert tasks[0].default_config == {"删除存档": True, "收取邮件": False}
    assert tasks[0].config.get("删除存档") is True
    assert tasks[0].config.get("收取邮件") is False
    assert tasks[0].config_description["删除存档"] == "delete_save.json"
    assert tasks[0].config_description["收取邮件"] == "collect_mail.json"
    assert tasks[0].config_type == {}
    assert loader.task_by_path("parent.json") is tasks[0]


def test_parent_subtree_switch_writes_subtree_node_enabled_to_json(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    tree = create_default_behavior_tree("游戏流程")
    tree["root"]["children"] = [
        {
            "uid": "collect-mail",
            "type": "subtree",
            "name": "收取邮件",
            "params": {"tree_path": "collect_mail.json"},
        },
    ]
    path = tmp_path / "parent.json"
    write_tree(path, tree)

    task = loader.refresh(emit=False)[0]
    task.config["收取邮件"] = False

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["root"]["children"][0]["enabled"] is False


def test_hidden_behavior_tree_stays_loadable_as_subtree(tmp_path):
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path))
    tree = create_default_behavior_tree("鍙綋瀛愭爲")
    tree[VISIBLE_IN_TASK_LIST_KEY] = False
    path = tmp_path / "hidden_subtree.json"
    write_tree(path, tree)

    tasks = loader.refresh(emit=False)

    assert len(tasks) == 1
    assert tasks[0].visible is False
    assert tasks[0] in executor.onetime_tasks
    assert loader.task_by_path("hidden_subtree.json") is tasks[0]


def test_register_behavior_tree_extensions_from_config(tmp_path):
    module_path = tmp_path / "bt_ext.py"
    module_path.write_text(
        "def register_behavior_tree(registry):\n"
        "    registry.register_action('custom_action', lambda context, params: True)\n",
        encoding="utf-8",
    )
    sys.path.insert(0, str(tmp_path))
    try:
        registry = BehaviorTreeRegistry()
        register_behavior_tree_extensions({"registry": ["bt_ext"]}, registry)
        assert registry.action("custom_action")(None, {}) is True
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("bt_ext", None)


def test_register_behavior_tree_extensions_reports_bad_entry():
    registry = BehaviorTreeRegistry()

    with pytest.raises(BehaviorTreeValidationError):
        register_behavior_tree_extensions({"registry": [["missing_module_for_bt", "register_behavior_tree"]]}, registry)


def test_selector_ignores_disabled_child_instead_of_short_circuiting():
    registry = BehaviorTreeRegistry()
    calls = []
    registry.register_action("pass", lambda context, params: calls.append("pass") or True)
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "disabled",
        "root": {
            "uid": "selector",
            "type": "selector",
            "name": "selector",
            "children": [
                {
                    "uid": "disabled",
                    "type": "action",
                    "name": "disabled",
                    "enabled": False,
                    "params": {"action": "pass"},
                },
                {
                    "uid": "enabled",
                    "type": "action",
                    "name": "enabled",
                    "params": {"action": "pass"},
                },
            ],
        },
    }

    status = BehaviorTreeRunner(DummyTask(), tree, registry).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert calls == ["pass"]


def test_subtree_node_runs_referenced_tree_when_enabled():
    registry = BehaviorTreeRegistry()
    calls = []
    registry.register_action("child", lambda context, params: calls.append("child") or True)
    registry.register_action("after", lambda context, params: calls.append("after") or True)
    child_tree = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "child",
        "root": {
            "uid": "child-action",
            "type": "action",
            "name": "child action",
            "params": {"action": "child"},
        },
    }
    parent_tree = {
        "schemaVersion": 1,
        "uid": "parent-tree",
        "name": "parent",
        "root": {
            "uid": "parent-root",
            "type": "sequence",
            "name": "root",
            "children": [
                {
                    "uid": "subtree",
                    "type": "subtree",
                    "name": "run child",
                    "params": {"tree_path": "child.json"},
                },
                {
                    "uid": "after",
                    "type": "action",
                    "name": "after",
                    "params": {"action": "after"},
                },
            ],
        },
    }
    subtree_task = SimpleNamespace(
        tree_path="child.json",
        name="child",
        tree_data=child_tree,
    )

    status = BehaviorTreeRunner(
        DummyTask(),
        parent_tree,
        registry,
        subtree_resolver=lambda tree_path: subtree_task if tree_path == "child.json" else None,
    ).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert calls == ["child", "after"]


def test_behavior_tree_runtime_event_exposes_visual_flow_fields():
    registry = BehaviorTreeRegistry()
    registry.register_action("pass", lambda context, params: True)
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "tree",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "root",
            "params": {"action": "pass"},
        },
    }
    events = []

    def capture(_task, event):
        events.append(event)

    communicate.behavior_tree_node_status.connect(capture)
    try:
        status = BehaviorTreeRunner(DummyTask(), tree, registry, current_tree_path="tree.json").run()
    finally:
        communicate.behavior_tree_node_status.disconnect(capture)

    assert status == BehaviorTreeStatus.SUCCESS
    assert events[-1][VISUAL_FLOW_UID_KEY] == "tree"
    assert events[-1][VISUAL_FLOW_PATH_KEY] == "tree.json"
    assert events[-1]["tree_uid"] == "tree"
    assert events[-1]["tree_path"] == "tree.json"
    assert events[-1][VISUAL_FLOW_STACK_KEY][-1][VISUAL_FLOW_UID_KEY] == "tree"


def test_subtree_node_skips_referenced_tree_when_parent_node_is_disabled():
    registry = BehaviorTreeRegistry()
    calls = []
    registry.register_action("child", lambda context, params: calls.append("child") or True)
    registry.register_action("after", lambda context, params: calls.append("after") or True)
    child_tree = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "child",
        "root": {
            "uid": "child-action",
            "type": "action",
            "name": "child action",
            "params": {"action": "child"},
        },
    }
    parent_tree = {
        "schemaVersion": 1,
        "uid": "parent-tree",
        "name": "parent",
        "root": {
            "uid": "parent-root",
            "type": "sequence",
            "name": "root",
            "children": [
                {
                    "uid": "subtree",
                    "type": "subtree",
                    "name": "run child",
                    "enabled": False,
                    "params": {"tree_path": "child.json"},
                },
                {
                    "uid": "after",
                    "type": "action",
                    "name": "after",
                    "params": {"action": "after"},
                },
            ],
        },
    }
    subtree_task = SimpleNamespace(
        tree_path="child.json",
        name="child",
        tree_data=child_tree,
    )

    task = DummyTask()
    status = BehaviorTreeRunner(
        task,
        parent_tree,
        registry,
        subtree_resolver=lambda tree_path: subtree_task if tree_path == "child.json" else None,
    ).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert calls == ["after"]
    assert task.info["Node Status"] == BehaviorTreeStatus.SUCCESS


def test_subtree_node_can_reference_tree_by_path(tmp_path):
    registry = BehaviorTreeRegistry()
    calls = []
    registry.register_action("child", lambda context, params: calls.append("child") or True)
    executor = DummyExecutor()
    loader = BehaviorTreeLoader(executor, DummyApp(), tree_folder=str(tmp_path), registry=registry)
    child_tree = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "child",
        "root": {
            "uid": "child-action",
            "type": "action",
            "name": "child action",
            "params": {"action": "child"},
        },
    }
    write_tree(tmp_path / "child.json", child_tree)
    loader.refresh(emit=False)
    parent_tree = {
        "schemaVersion": 1,
        "uid": "parent-tree",
        "name": "parent",
        "root": {
            "uid": "subtree",
            "type": "subtree",
            "name": "run child",
            "params": {"tree_path": "child.json"},
        },
    }

    status = BehaviorTreeRunner(DummyTask(), parent_tree, registry, subtree_resolver=loader).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert calls == ["child"]


def test_builtin_template_visible_and_click_template_use_task_api():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "builtins",
        "root": {
            "uid": "root",
            "type": "sequence",
            "name": "root",
            "children": [
                {
                    "uid": "visible",
                    "type": "condition",
                    "name": "visible",
                    "params": {"condition": "template_visible", "template": "Start", "threshold": 0.7},
                },
                {
                    "uid": "click",
                    "type": "action",
                    "name": "click",
                    "params": {
                        "action": "click_template",
                        "template": "Start",
                        "relative_x": 0.25,
                        "relative_y": 0.75,
                        "after_sleep": 1,
                    },
                },
            ],
        },
    }

    task = TemplateTask()
    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert [call[0] for call in task.find_calls] == ["Start", "Start"]
    assert task.find_calls[0][1]["threshold"] == 0.7
    assert task.clicks == [(task.found_box, 0.25, 0.75, 1.0)]


def test_template_visible_rule_ref_uses_visual_rule_feature_matching():
    rule_feature = SimpleNamespace(
        mat=np.full((4, 5, 3), 127, dtype=np.uint8),
        mask=np.full((4, 5), 255, dtype=np.uint8),
    )
    rule_box = SimpleNamespace(x=1, y=2, width=5, height=4, name="Farm")
    feature_set = SimpleNamespace(
        visual_rule_dict={
            "Farm": SimpleNamespace(feature=rule_feature, box=rule_box, sample_names=[]),
        },
        feature_dict={"Farm": object()},
        checked_frame=None,
        check_size=lambda frame: setattr(feature_set, "checked_frame", frame),
    )

    class RuleTemplateTask(TemplateTask):
        def __init__(self):
            super().__init__()
            self.executor = SimpleNamespace(
                feature_set=feature_set,
                frame=np.zeros((12, 12, 3), dtype=np.uint8),
            )
            self.find_feature_calls = []
            self.rule_box = SimpleNamespace(x=10, y=20, width=30, height=40, confidence=0.91, name="")

        def find_feature(self, **kwargs):
            self.find_feature_calls.append(kwargs)
            if kwargs.get("feature_name") == "Farm" and kwargs.get("template") is rule_feature.mat:
                assert kwargs["mask_function"](rule_feature) is rule_feature.mask
                return [self.rule_box]
            return []

    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "rule",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "rule visible",
            "params": {
                "condition": "template_visible",
                "template": {"name": "Farm", "type": "rule"},
                "threshold": 0.5,
            },
        },
    }
    task = RuleTemplateTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.find_calls == []
    assert feature_set.checked_frame is task.executor.frame
    assert len(task.find_feature_calls) == 1
    assert task.find_feature_calls[0]["threshold"] == 0.5
    assert task.rule_box.name == "Farm"


def test_templates_visible_preserves_rule_ref_items():
    rule_feature = SimpleNamespace(
        mat=np.full((4, 5, 3), 127, dtype=np.uint8),
        mask=np.full((4, 5), 255, dtype=np.uint8),
    )
    feature_set = SimpleNamespace(
        visual_rule_dict={
            "Farm": SimpleNamespace(feature=rule_feature, sample_names=[]),
        },
        feature_dict={},
        check_size=lambda frame: None,
    )

    class RuleTemplateTask(TemplateTask):
        def __init__(self):
            super().__init__()
            self.executor = SimpleNamespace(
                feature_set=feature_set,
                frame=np.zeros((12, 12, 3), dtype=np.uint8),
            )
            self.visible_templates = {"Confirm"}
            self.find_feature_calls = []

        def find_feature(self, **kwargs):
            self.find_feature_calls.append(kwargs)
            return [SimpleNamespace(x=10, y=20, width=30, height=40, confidence=0.91, name="")]

    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "rule list",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "templates visible",
            "params": {
                "condition": "templates_visible",
                "templates": [
                    {"name": "Farm", "type": "rule"},
                    "Confirm",
                ],
            },
        },
    }
    task = RuleTemplateTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert [call[0] for call in task.find_calls] == ["Confirm"]
    assert [call["feature_name"] for call in task.find_feature_calls] == ["Farm"]


def test_wait_template_gone_succeeds_when_template_is_not_visible():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "wait gone",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "wait gone",
            "params": {
                "action": "wait_template_gone",
                "template": "Loading",
                "time_out": 3,
                "settle_time": 0.5,
            },
        },
    }
    task = TemplateTask()
    task.visible_templates = set()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.wait_until_calls == [(3, 0.5, False)]
    assert task.info["Wait Template Gone"] == "Loading"
    assert task.info["Wait Template Gone Result"] == "gone"


def test_wait_template_gone_can_raise_clear_error_when_template_stays_visible():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "wait gone",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "wait gone",
            "params": {
                "action": "wait_template_gone",
                "template": "Loading",
                "time_out": 5,
                "raise_if_still_visible": True,
            },
        },
    }
    task = TemplateTask()
    task.visible_templates = {"Loading"}

    with pytest.raises(BehaviorTreeValidationError, match="Template still visible after 5s: Loading"):
        BehaviorTreeRunner(task, tree).run()

    assert task.info["Wait Template Gone Result"] == "still_visible"


def test_click_template_until_gone_detects_click_that_does_not_close_template():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "click until gone",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "click until gone",
            "params": {
                "action": "click_template_until_gone",
                "template": "LoginFailedOk",
                "gone_time_out": 2,
            },
        },
    }
    task = TemplateTask()
    task.visible_templates = {"LoginFailedOk"}

    with pytest.raises(BehaviorTreeValidationError, match="Template still visible after 2s: LoginFailedOk"):
        BehaviorTreeRunner(task, tree).run()

    assert task.clicks == [(task.found_box, 0.5, 0.5, 0.0)]
    assert task.info["Wait Template Gone Result"] == "still_visible"


def test_click_template_can_force_foreground_before_click():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "foreground click",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "foreground click",
            "params": {
                "action": "click_template",
                "template": "Start",
                "force_foreground": True,
                "foreground_wait": 0.25,
            },
        },
    }
    task = TemplateTask()

    assert BehaviorTreeRunner(task, tree).run() == BehaviorTreeStatus.SUCCESS

    assert task.foreground_calls == 1
    assert task.slept == [0.25]
    assert task.info["Force Foreground"] == "ok"
    assert task.clicks == [(task.found_box, 0.5, 0.5, 0.0)]


def test_click_template_string_false_does_not_force_foreground():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "background click",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "background click",
            "params": {
                "action": "click_template",
                "template": "Start",
                "force_foreground": "false",
            },
        },
    }
    task = TemplateTask()

    assert BehaviorTreeRunner(task, tree).run() == BehaviorTreeStatus.SUCCESS

    assert task.foreground_calls == 0
    assert task.slept == []


def test_builtin_templates_visible_checks_all_templates():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "template list",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "all visible",
            "params": {
                "condition": "templates_visible",
                "templates": ["Start", "Confirm"],
            },
        },
    }

    task = TemplateTask()
    task.visible_templates = {"Start", "Confirm"}

    assert BehaviorTreeRunner(task, tree).run() == BehaviorTreeStatus.SUCCESS
    assert [call[0] for call in task.find_calls] == ["Start", "Confirm"]

    task = TemplateTask()
    task.visible_templates = {"Start"}

    assert BehaviorTreeRunner(task, tree).run() == BehaviorTreeStatus.FAILURE


def test_repeat_until_can_require_successful_iterations_before_until_status():
    registry = BehaviorTreeRegistry()
    calls = []

    def fail_immediately(context, params):
        calls.append("fail")
        return False

    registry.register_action("fail_immediately", fail_immediately)
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "repeat guard",
        "root": {
            "uid": "repeat",
            "type": "repeat_until",
            "name": "repeat",
            "params": {
                "until": BehaviorTreeStatus.FAILURE,
                "max_times": 3,
                "interval": 0,
                "min_successes": 1,
            },
            "children": [
                {
                    "uid": "child",
                    "type": "action",
                    "name": "child",
                    "params": {"action": "fail_immediately"},
                }
            ],
        },
    }

    task = DummyTask()

    assert BehaviorTreeRunner(task, tree, registry).run() == BehaviorTreeStatus.FAILURE
    assert calls == ["fail"]
    assert task.info["Repeat Successes"] == "0/1"


def test_screen_detection_and_drag_actions_use_task_api():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "screen drag",
        "screens": {
            "Home": {"all": ["Start"]},
            "Bag": {"all": ["BagTitle"]},
        },
        "root": {
            "uid": "root",
            "type": "sequence",
            "name": "root",
            "children": [
                {
                    "uid": "detect",
                    "type": "action",
                    "name": "detect",
                    "params": {"action": "detect_screen"},
                },
                {
                    "uid": "screen",
                    "type": "condition",
                    "name": "screen",
                    "params": {"condition": "current_screen_is", "screen": "Home", "detect": False},
                },
                {
                    "uid": "drag",
                    "type": "action",
                    "name": "drag",
                    "params": {
                        "action": "drag_relative",
                        "from_x": 0.1,
                        "from_y": 0.2,
                        "to_x": 0.8,
                        "to_y": 0.9,
                        "duration": 0.3,
                        "settle_time": 0.4,
                        "after_sleep": 0.5,
                    },
                },
                {
                    "uid": "drag-template",
                    "type": "action",
                    "name": "drag template",
                    "params": {
                        "action": "drag_template_to_relative",
                        "template": "Start",
                        "relative_x": 0.5,
                        "relative_y": 0.5,
                        "to_x": 0.4,
                        "to_y": 0.6,
                    },
                },
            ],
        },
    }

    task = TemplateTask()
    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.info["Current Screen"] == "Home"
    assert task.relative_swipes == [(0.1, 0.2, 0.8, 0.9, 0.3, 0.4)]
    assert task.slept == [0.5]
    assert task.swipes == [(25, 40, 400, 300, 0.5, 0.1, 0)]


def test_drag_template_to_template_uses_source_and_target_boxes():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "drag template to template",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "drag",
            "params": {
                "action": "drag_template_to_template",
                "source_template": "Wheat",
                "target_template": "Field",
                "source_relative_x": 0.5,
                "source_relative_y": 0.5,
                "target_relative_x": 0.25,
                "target_relative_y": 0.75,
                "duration": 0.4,
                "after_sleep": 0.6,
            },
        },
    }

    task = TemplateTask()
    task.visible_templates = {"Wheat", "Field"}
    task.find_one = lambda feature_name=None, **kwargs: {
        "Wheat": DummyBox(10, 20, 40, 60),
        "Field": DummyBox(100, 200, 80, 120),
    }.get(feature_name)

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.swipes == [(30, 50, 120, 290, 0.4, 0.6, 0)]


def test_drag_template_to_template_can_drag_until_no_target_matches():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "drag all targets",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "drag all",
            "params": {
                "action": "drag_template_to_template",
                "source_template": "Wheat",
                "target_template": "Field",
                "drag_all_targets": True,
                "max_drag_count": 6,
                "duration": 0.4,
                "after_sleep": 0.6,
            },
        },
    }

    task = TemplateTask()
    targets = [
        DummyBox(100, 200, 80, 120),
        DummyBox(200, 300, 80, 120),
        DummyBox(300, 400, 80, 120),
    ]

    def find_one(feature_name=None, **kwargs):
        if feature_name == "Wheat":
            return DummyBox(10, 20, 40, 60)
        if feature_name == "Field" and targets:
            return targets.pop(0)
        return None

    task.find_one = find_one

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert len(task.swipes) == 3
    assert task.swipes[0] == (30, 50, 140, 260, 0.4, 0.6, 0)
    assert task.swipes[-1] == (30, 50, 340, 460, 0.4, 0.6, 0)


def test_drag_relative_to_template_uses_relative_source_and_target_box():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "drag relative to template",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "drag",
            "params": {
                "action": "drag_relative_to_template",
                "from_x": 0.25,
                "from_y": 0.4,
                "target_template": "Field",
                "target_relative_x": 0.25,
                "target_relative_y": 0.75,
                "duration": 0.4,
                "after_sleep": 0.6,
            },
        },
    }

    task = TemplateTask()
    task.visible_templates = {"Field"}
    task.found_box = DummyBox(100, 200, 80, 120)

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.swipes == [(250, 200, 120, 290, 0.4, 0.6, 0)]


def test_drag_relative_to_template_can_drag_until_no_target_matches():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "drag relative to all targets",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "drag all",
            "params": {
                "action": "drag_relative_to_template",
                "from_x": 0.25,
                "from_y": 0.4,
                "target_template": "Field",
                "drag_all_targets": True,
                "max_drag_count": 6,
                "duration": 0.4,
                "after_sleep": 0.6,
            },
        },
    }

    task = TemplateTask()
    targets = [
        DummyBox(100, 200, 80, 120),
        DummyBox(200, 300, 80, 120),
        DummyBox(300, 400, 80, 120),
    ]

    def find_one(feature_name=None, **kwargs):
        if feature_name == "Field" and targets:
            return targets.pop(0)
        return None

    task.find_one = find_one

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert len(task.swipes) == 3
    assert task.swipes[0] == (250, 200, 140, 260, 0.4, 0.6, 0)
    assert task.swipes[-1] == (250, 200, 340, 460, 0.4, 0.6, 0)


def test_click_level_up_confirm_uses_target_level_ocr_regex():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "level up confirm",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "confirm",
            "params": {
                "action": "click_level_up_confirm",
                "target_level": 3,
                "time_out": 2,
                "after_sleep": 0.4,
            },
        },
    }
    task = OCRClickTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert len(task.ocr_clicks) == 1
    assert task.ocr_clicks[0]["match"].pattern == r"确定\s*升至\s*3\s*级"
    assert task.ocr_clicks[0]["time_out"] == 2
    assert task.ocr_clicks[0]["after_sleep"] == 0.4


def test_click_level_up_confirm_returns_failure_when_ocr_unavailable():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "level up confirm",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "confirm",
            "params": {
                "action": "click_level_up_confirm",
                "target_level": 3,
            },
        },
    }
    task = UnavailableOCRTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.FAILURE
    assert task.info["OCR Error"] == "OCR is not configured"
    assert task.ocr_clicks[0]["match"].pattern == r"确定\s*升至\s*3\s*级"


def test_ocr_visible_condition_uses_regex_match():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "ocr visible",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "has upgrade",
            "params": {
                "condition": "ocr_visible",
                "match": r"确定\s*升至\s*\d+\s*级",
                "regex": True,
            },
        },
    }
    task = OCRClickTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert len(task.ocr_calls) == 1
    assert task.ocr_calls[0]["match"].pattern == r"确定\s*升至\s*\d+\s*级"


def test_ocr_visible_condition_uses_template_as_ocr_box():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "ocr in template box",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "has task title",
            "params": {
                "condition": "ocr_visible",
                "match": "清理任务",
                "box_template": "Start",
                "threshold": 0.8,
            },
        },
    }
    task = TemplateOCRTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert task.find_calls == [
        (
            "Start",
            {
                "horizontal_variance": 0.0,
                "vertical_variance": 0.0,
                "threshold": 0.8,
                "use_gray_scale": False,
                "box": None,
            },
        )
    ]
    assert task.ocr_calls[0]["box"] is task.found_box
    assert task.ocr_calls[0]["match"] == "清理任务"


def test_click_ocr_fails_when_ocr_box_template_is_missing():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "click ocr in missing template box",
        "root": {
            "uid": "root",
            "type": "action",
            "name": "click",
            "params": {
                "action": "click_ocr",
                "match": "领取",
                "box_template": "MissingPanel",
            },
        },
    }
    task = TemplateOCRTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.FAILURE
    assert task.find_calls[0][0] == "MissingPanel"
    assert task.ocr_clicks == []
    assert task.info["OCR Box Template"] == "not found: MissingPanel"


def test_ocr_visible_returns_false_when_ocr_unavailable():
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "ocr visible",
        "root": {
            "uid": "root",
            "type": "condition",
            "name": "has upgrade",
            "params": {
                "condition": "ocr_visible",
                "match": r"确定\s*升至\s*\d+\s*级",
                "regex": True,
            },
        },
    }
    task = UnavailableOCRTask()

    status = BehaviorTreeRunner(task, tree).run()

    assert status == BehaviorTreeStatus.FAILURE
    assert task.info["OCR Error"] == "OCR is not configured"
    assert task.ocr_calls[0]["match"].pattern == r"确定\s*升至\s*\d+\s*级"


def test_runner_sequence_selector_retry_timeout_and_actions():
    registry = BehaviorTreeRegistry()
    calls = []
    visible = {"ok": False}

    registry.register_condition("visible", lambda context, params: visible["ok"])

    def pass_action(context, params):
        calls.append(params.get("label", "pass"))
        return True

    def fail_once(context, params):
        calls.append("fail_once")
        if calls.count("fail_once") == 1:
            return False
        return True

    registry.register_action("pass", pass_action)
    registry.register_action("fail_once", fail_once)
    registry.register_action("wait", lambda context, params: context.task.sleep(params.get("seconds", 0)) or True)
    registry.register_action("screenshot", lambda context, params: context.task.screenshot(params["name"]) or True)

    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "runner",
        "root": {
            "uid": "root",
            "type": "sequence",
            "name": "root",
            "children": [
                {
                    "uid": "selector",
                    "type": "selector",
                    "name": "selector",
                    "children": [
                        {"uid": "cond", "type": "condition", "name": "cond", "params": {"condition": "visible"}},
                        {"uid": "act", "type": "action", "name": "act", "params": {"action": "pass", "label": "fallback"}},
                    ],
                },
                {
                    "uid": "retry",
                    "type": "retry",
                    "name": "retry",
                    "params": {"times": 2},
                    "children": [
                        {"uid": "fail-once", "type": "action", "name": "fail once", "params": {"action": "fail_once"}}
                    ],
                },
                {
                    "uid": "timeout",
                    "type": "timeout",
                    "name": "timeout",
                    "params": {"seconds": 0.1, "interval": 0},
                    "children": [
                        {"uid": "shot", "type": "screenshot", "name": "shot", "params": {"name": "runner_shot"}}
                    ],
                },
            ],
        },
    }

    task = DummyTask()
    status = BehaviorTreeRunner(task, tree, registry).run()

    assert status == BehaviorTreeStatus.SUCCESS
    assert calls == ["fallback", "fail_once", "fail_once"]
    assert task.shots == [("runner_shot", False)]
    assert task.info["Behavior Tree Result"] == BehaviorTreeStatus.SUCCESS

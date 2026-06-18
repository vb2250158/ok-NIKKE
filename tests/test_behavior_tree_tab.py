import json
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QGraphicsPathItem, QGraphicsView, QLineEdit, QScrollArea, QSizePolicy

from ok import og
from ok.gui.tasks.BehaviorTreeTab import BehaviorTreeTab, NodeTypeDropdown, TemplateListEditor
from ok.task.behavior_tree import VISIBLE_IN_TASK_LIST_KEY, default_behavior_tree_registry


class DummyTaskManager:
    def __init__(self, tree_folder):
        self.behavior_tree_loader = SimpleNamespace(
            tree_folder=str(tree_folder),
            errors={},
            registry=default_behavior_tree_registry,
            tasks_by_path={},
        )
        self.refresh_count = 0

    def refresh_behavior_tree_tasks(self, emit=True):
        self.refresh_count += 1
        return []


def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    return instance


def setup_tab(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None)
    og.task_manager = DummyTaskManager(tmp_path)
    return BehaviorTreeTab()


def test_create_tree_loads_new_file_into_editor(tmp_path):
    tab = setup_tab(tmp_path)

    tab.create_tree()

    assert tab.file_list.count() == 1
    assert tab.current_path is not None
    assert tab.tree_data is not None
    assert tab.tree_widget.topLevelItemCount() == 1
    assert tab.graph_view.node_items
    assert tab.name_edit.text().startswith("行为树任务")


def test_copy_tree_regenerates_uid_and_loads_copy(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    original_uid = tab.tree_data["uid"]

    tab.copy_tree()

    assert tab.file_list.count() == 2
    assert tab.tree_data["uid"] != original_uid
    assert tab.tree_data["name"].endswith("Copy")


def test_save_tree_commits_task_list_visibility(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()

    tab.visible_in_task_list_check.setChecked(False)
    assert tab.save_tree() is True

    saved = json.loads(open(tab.current_path, encoding="utf-8").read())
    assert saved[VISIBLE_IN_TASK_LIST_KEY] is False


def test_save_tree_commits_selected_node_json(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    root = tab.tree_widget.topLevelItem(0)
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    node = json.loads(tab.node_json_edit.toPlainText())
    node["name"] = "改名根节点"
    node["uid"] = "用户不应该改掉 uid"
    tab.node_json_edit.setPlainText(json.dumps(node, ensure_ascii=False))

    assert tab.save_tree() is True

    saved = json.loads(open(tab.current_path, encoding="utf-8").read())
    assert saved["root"]["name"] == "改名根节点"
    assert saved["root"]["uid"] != "用户不应该改掉 uid"


def test_undo_redo_restores_behavior_tree_node_structure_and_properties(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    root_uid = root.data(0, Qt.UserRole)
    original_child_uids = [
        child.get("uid")
        for child in tab.tree_data["root"].get("children") or []
    ]

    tab.add_child_node()
    child = tab.tree_widget.currentItem()
    child_uid = child.data(0, Qt.UserRole)

    tab.undo_visual_flow_edit()

    assert tab.tree_data["root"]["uid"] == root_uid
    assert [child.get("uid") for child in tab.tree_data["root"].get("children") or []] == original_child_uids
    assert child_uid not in tab.node_by_uid

    tab.redo_visual_flow_edit()

    assert child_uid in tab.node_by_uid
    assert tab.tree_widget.currentItem().data(0, Qt.UserRole) == child_uid

    tab.selected_node_name_edit.setText("可撤回行为节点")

    assert tab.node_by_uid[child_uid]["name"] == "可撤回行为节点"

    tab.undo_visual_flow_edit()

    assert tab.node_by_uid[child_uid]["name"] != "可撤回行为节点"
    assert tab.selected_node_name_edit.text() != "可撤回行为节点"

    tab.redo_visual_flow_edit()

    assert tab.node_by_uid[child_uid]["name"] == "可撤回行为节点"
    assert tab.selected_node_name_edit.text() == "可撤回行为节点"


def test_node_property_panel_reflects_params_and_updates_json(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("action")

    tab.add_child_node()

    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)
    action_widget = tab.param_widgets["action"][1]
    assert isinstance(action_widget, QComboBox)
    assert "from_x" in tab.param_widgets

    action_widget.setCurrentText("relative_click")
    app().processEvents()

    assert tab.tree_data["root"]["children"][1]["params"]["action"] == "relative_click"
    assert "x" in tab.param_widgets
    x_widget = tab.param_widgets["x"][1]
    assert isinstance(x_widget, QLineEdit)

    x_widget.setText("0.25")
    tab.selected_node_comment_edit.setPlainText("用于测试的注释")

    node = json.loads(tab.node_json_edit.toPlainText())
    assert node["params"]["x"] == 0.25
    assert node["comment"] == "用于测试的注释"


def test_behavior_tree_graph_highlights_adjacent_edges_for_selected_node(tmp_path):
    tab = setup_tab(tmp_path)
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "Tree",
        "root": {
            "uid": "root",
            "type": "sequence",
            "name": "Root",
            "children": [
                {"uid": "child", "type": "action", "name": "Child", "params": {"action": "relative_click"}},
            ],
        },
    }

    tab.set_tree_data(str(tmp_path / "tree.json"), tree)
    tab.graph_view.select_uid("")
    edge = tab.graph_view.edge_line_items[("root", "child")]
    assert isinstance(edge, QGraphicsPathItem)
    base_style = edge.pen().style()
    base_color = edge.pen().color()

    tab.graph_view.select_uid("child")

    assert edge.pen().style() == Qt.CustomDashLine
    assert edge.pen().color() == QColor("#4aa3ff")
    first_offset = edge.pen().dashOffset()

    tab.graph_view.tick_edge_animation()

    assert edge.pen().dashOffset() != first_offset

    tab.graph_view.select_uid("")

    assert edge.pen().style() == base_style
    assert edge.pen().color() == base_color


def test_condition_node_uses_template_annotation_list_editor(tmp_path):
    tab = setup_tab(tmp_path)
    og.executor.feature_set = SimpleNamespace(feature_dict={"Start": object(), "Confirm": object()})
    tab.reload_templates()
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("condition")

    tab.add_child_node()

    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)
    assert tab.tree_data["root"]["children"][1]["params"]["condition"] == "templates_visible"
    templates_widget = tab.param_widgets["templates"][1]
    assert isinstance(templates_widget, TemplateListEditor)
    assert templates_widget.rows[0][1].findText("Start") >= 0

    templates_widget.rows[0][1].setCurrentText("Start")
    templates_widget.add_row("Confirm")

    node = json.loads(tab.node_json_edit.toPlainText())
    assert node["params"]["templates"] == ["Start", "Confirm"]


def test_template_param_editors_preserve_visual_rule_template_refs(tmp_path):
    tab = setup_tab(tmp_path)
    og.executor.feature_set = SimpleNamespace(
        feature_dict={"Farm": object(), "Farm_1": object(), "Farm_2": object(), "Confirm": object()},
        visual_rule_dict={"Farm": object()},
    )
    tab.reload_templates()
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("condition")

    tab.add_child_node()

    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)
    templates_widget = tab.param_widgets["templates"][1]
    rule_combo = templates_widget.rows[0][1]
    assert rule_combo.findText("规则模板  Farm") >= 0
    assert rule_combo.findText("Farm") >= 0

    rule_combo.setCurrentText("规则模板  Farm")
    templates_widget.add_row("Confirm")

    node = json.loads(tab.node_json_edit.toPlainText())
    assert node["params"]["templates"] == [
        {"name": "Farm", "type": "rule"},
        "Confirm",
    ]

    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("action")
    tab.add_child_node()
    action = tab.tree_widget.topLevelItem(0).child(tab.tree_widget.topLevelItem(0).childCount() - 1)
    tab.tree_widget.setCurrentItem(action)
    action_combo = tab.param_widgets["action"][1]
    action_combo.setCurrentIndex(action_combo.findData("click_template"))
    app().processEvents()
    template_combo = tab.param_widgets["template"][1]
    template_combo.setCurrentText("规则模板  Farm")

    node = json.loads(tab.node_json_edit.toPlainText())
    assert node["params"]["template"] == {"name": "Farm", "type": "rule"}


def test_node_type_dropdown_uses_cascading_categories_and_stable_values(tmp_path):
    tab = setup_tab(tmp_path)

    assert isinstance(tab.node_type_combo, NodeTypeDropdown)
    assert tab.node_type_combo.is_searchable()
    assert tab.node_type_combo.sizePolicy().horizontalPolicy() == QSizePolicy.Expanding
    assert tab.node_type_combo.button.sizePolicy().horizontalPolicy() == QSizePolicy.Expanding
    assert tab.node_type_combo.button.minimumHeight() >= 32
    categories = {spec.category for spec in tab.node_type_combo.specs}
    assert {"Composite Node", "Condition Node", "Action Node", "Decorator Node"} <= categories
    assert any(spec.node_type == "condition" for spec in tab.node_type_combo.specs)
    assert any(spec.node_type == "subtree" for spec in tab.node_type_combo.specs)

    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("condition")
    tab.add_child_node()

    assert tab.tree_data["root"]["children"][1]["type"] == "condition"


def test_subtree_node_uses_behavior_tree_path_choice(tmp_path):
    tab = setup_tab(tmp_path)
    child_task = SimpleNamespace(name="可复用子树", tree_path=str(tmp_path / "child.json"))
    og.task_manager.behavior_tree_loader.tasks_by_path[str(tmp_path / "child.json")] = child_task
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("subtree")

    tab.add_child_node()

    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)
    combo = tab.param_widgets["tree_path"][1]
    assert isinstance(combo, QComboBox)
    assert combo.currentText() == "可复用子树"
    assert combo.currentData() == "child.json"
    assert tab.tree_data["root"]["children"][1]["params"]["tree_path"] == "child.json"


def test_new_node_default_name_uses_node_type_label_instead_of_internal_value(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("condition")

    tab.add_child_node()

    child = tab.tree_data["root"]["children"][1]
    assert child["type"] == "condition"
    assert child["name"] == tab.tr("Condition")
    assert child["name"] != "condition"


def test_template_dropdowns_are_searchable(tmp_path):
    tab = setup_tab(tmp_path)
    og.executor.feature_set = SimpleNamespace(feature_dict={"Start": object(), "Confirm": object()})
    tab.reload_templates()
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.node_type_combo.set_current_node_type("condition")
    tab.add_child_node()
    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)

    templates_widget = tab.param_widgets["templates"][1]

    assert tab.template_combo.isEditable()
    assert templates_widget.rows[0][1].isEditable()
    assert templates_widget.rows[0][1].completer().filterMode() == Qt.MatchContains


def test_copy_selected_node_duplicates_subtree_with_new_uid(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    tab.tree_widget.setCurrentItem(root)
    tab.add_child_node()
    child = tab.tree_widget.topLevelItem(0).child(1)
    tab.tree_widget.setCurrentItem(child)
    original_uid = child.data(0, 0x0100)

    tab.copy_selected_node()

    children = tab.tree_data["root"]["children"]
    assert len(children) == 3
    assert children[2]["uid"] != original_uid
    assert children[2]["name"].endswith("Copy")
    assert children[2]["uid"] in tab.graph_view.node_items


def test_screenshot_event_updates_name_and_preview(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    task = SimpleNamespace(tree_uid=tab.tree_data["uid"])
    frame = np.zeros((20, 30, 3), dtype=np.uint8)

    tab.on_screenshot(task, "shot_name", frame)

    assert tab.last_screenshot_label.text() == "shot_name"
    assert tab.screenshot_preview.pixmap() is not None


def test_graph_node_status_updates_from_runtime_event(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    uid = tab.tree_data["root"]["uid"]
    task = SimpleNamespace(tree_uid=tab.tree_data["uid"])

    tab.on_node_status(task, {"tree_uid": tab.tree_data["uid"], "node_uid": uid, "status": "running"})

    assert tab.graph_view.node_items[uid].status == "running"


def test_graph_nodes_have_visual_type_and_status_badges(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    uid = tab.tree_data["root"]["uid"]
    node_item = tab.graph_view.node_items[uid]

    assert node_item.type_strip is not None
    assert node_item.status_dot is not None
    tab.graph_view.set_node_status(uid, "success")

    assert node_item.status == "success"
    assert tab.graph_view.zoom == 1.0


def test_graph_canvas_supports_drag_panning(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()

    assert tab.graph_view.dragMode() == QGraphicsView.NoDrag
    assert tab.graph_view.isInteractive()
    assert not tab.graph_view.scene.itemsBoundingRect().isNull()
    assert "_layout_width" not in tab.tree_data["root"]
    node = json.loads(tab.node_json_edit.toPlainText() or "{}")
    assert "_layout_width" not in node


def test_graph_canvas_pans_with_middle_or_right_button_from_node(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    tab.graph_view.resize(320, 260)
    tab.graph_view.resetTransform()
    tab.graph_view.setSceneRect(0, 0, 1600, 1200)
    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(420)
    app_instance.processEvents()

    uid = tab.tree_data["root"]["uid"]
    node_item = tab.graph_view.node_items[uid]
    start = tab.graph_view.mapFromScene(node_item.sceneBoundingRect().center())

    for button in [Qt.MiddleButton, Qt.RightButton]:
        tab.graph_view.horizontalScrollBar().setValue(500)
        tab.graph_view.verticalScrollBar().setValue(420)
        start_h = tab.graph_view.horizontalScrollBar().value()
        start_v = tab.graph_view.verticalScrollBar().value()

        QTest.mousePress(tab.graph_view.viewport(), button, pos=start)
        QTest.mouseMove(tab.graph_view.viewport(), pos=start + QPoint(40, 35))
        QTest.mouseRelease(tab.graph_view.viewport(), button, pos=start + QPoint(40, 35))

        assert tab.graph_view.horizontalScrollBar().value() != start_h
        assert tab.graph_view.verticalScrollBar().value() != start_v


def test_graph_canvas_left_drag_does_not_pan_view(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    tab.graph_view.resize(320, 260)
    tab.graph_view.resetTransform()
    tab.graph_view.setSceneRect(0, 0, 1600, 1200)
    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(420)
    app_instance.processEvents()

    uid = tab.tree_data["root"]["uid"]
    node_item = tab.graph_view.node_items[uid]
    start = tab.graph_view.mapFromScene(node_item.sceneBoundingRect().center())
    start_h = tab.graph_view.horizontalScrollBar().value()
    start_v = tab.graph_view.verticalScrollBar().value()

    QTest.mousePress(tab.graph_view.viewport(), Qt.LeftButton, pos=start)
    QTest.mouseMove(tab.graph_view.viewport(), pos=start + QPoint(40, 35))
    QTest.mouseRelease(tab.graph_view.viewport(), Qt.LeftButton, pos=start + QPoint(40, 35))

    assert tab.graph_view.horizontalScrollBar().value() == start_h
    assert tab.graph_view.verticalScrollBar().value() == start_v


def test_graph_canvas_left_drag_on_blank_area_pans_view(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    tab.graph_view.resize(320, 260)
    tab.graph_view.resetTransform()
    tab.graph_view.setSceneRect(0, 0, 1600, 1200)
    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(420)
    app_instance.processEvents()

    start = QPoint(260, 220)
    start_h = tab.graph_view.horizontalScrollBar().value()
    start_v = tab.graph_view.verticalScrollBar().value()

    QTest.mousePress(tab.graph_view.viewport(), Qt.LeftButton, pos=start)
    QTest.mouseMove(tab.graph_view.viewport(), pos=start + QPoint(40, 35))
    QTest.mouseRelease(tab.graph_view.viewport(), Qt.LeftButton, pos=start + QPoint(40, 35))

    assert tab.graph_view.horizontalScrollBar().value() != start_h
    assert tab.graph_view.verticalScrollBar().value() != start_v


def test_behavior_tree_canvas_toolbar_stays_fixed_when_view_scrolls_and_zooms(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    tab.graph_view.resize(420, 320)
    tab.graph_view.show()
    tab.graph_view.setSceneRect(0, 0, 2000, 1800)
    app_instance.processEvents()
    tab.position_canvas_node_toolbar()
    before_rect = tab.canvas_node_toolbar.geometry()
    before_viewport_rect = tab.graph_view.viewport().geometry()

    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(480)
    tab.graph_view.scale(1.2, 1.2)
    tab.graph_view.zoom = 1.2
    tab.position_canvas_node_toolbar()

    assert before_rect.top() == before_viewport_rect.top() + 12
    assert before_rect.right() <= before_viewport_rect.right()
    viewport_rect = tab.graph_view.viewport().geometry()
    assert tab.canvas_node_toolbar.geometry().top() == viewport_rect.top() + 12
    assert tab.canvas_node_toolbar.geometry().right() <= viewport_rect.right()


def test_graph_canvas_ctrl_wheel_zooms_view(tmp_path):
    class WheelEvent:
        def __init__(self):
            self.accepted = False

        def modifiers(self):
            return Qt.ControlModifier

        def angleDelta(self):
            return QPoint(0, 120)

        def accept(self):
            self.accepted = True

    tab = setup_tab(tmp_path)
    event = WheelEvent()

    tab.graph_view.wheelEvent(event)

    assert event.accepted
    assert tab.graph_view.zoom > 1.0


def test_graph_canvas_rebuild_keeps_current_zoom_like_flow_chart_view(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    tab.graph_view.scale(1.4, 1.4)
    tab.graph_view.zoom = 1.4
    before_scale = tab.graph_view.transform().m11()
    before_zoom = tab.graph_view.zoom

    tab.graph_view.rebuild(tab.tree_data["root"])

    assert tab.graph_view.zoom == before_zoom
    assert abs(tab.graph_view.transform().m11() - before_scale) < 0.001


def test_loading_behavior_tree_resets_tiny_zoom_to_readable_scale(tmp_path):
    tab = setup_tab(tmp_path)
    tree = {
        "schemaVersion": 1,
        "uid": "tree",
        "name": "Tree",
        "root": {
            "uid": "root",
            "type": "sequence",
            "name": "Root",
            "children": [
                {"uid": "child", "type": "action", "name": "Child", "params": {"action": "relative_click"}},
            ],
        },
    }
    tab.graph_view.scale(0.35, 0.35)
    tab.graph_view.zoom = 0.35

    tab.set_tree_data(str(tmp_path / "tree.json"), tree, reset_view=True)

    assert tab.graph_view.zoom == 1.0
    assert abs(tab.graph_view.transform().m11() - 1.0) < 0.001
    assert tab.graph_view.node_items["root"].sceneBoundingRect().width() >= 180


def test_graph_canvas_clicking_node_still_selects_it(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    child = root.child(0)
    tab.tree_widget.setCurrentItem(root)
    app_instance.processEvents()

    child_uid = child.data(0, Qt.UserRole)
    child_item = tab.graph_view.node_items[child_uid]
    point = tab.graph_view.mapFromScene(child_item.sceneBoundingRect().center())

    QTest.mouseClick(tab.graph_view.viewport(), Qt.LeftButton, pos=point)

    assert tab.tree_widget.currentItem() is child


def test_layout_keeps_toolbar_above_three_region_splitter_and_scrolls_right_panel(tmp_path):
    tab = setup_tab(tmp_path)

    assert tab.splitter.count() == 3
    assert tab.splitter.widget(0) is tab.file_list
    assert tab.splitter.widget(1) is tab.graph_view
    assert tab.splitter.widget(2) is tab.property_scroll
    assert isinstance(tab.property_scroll, QScrollArea)
    assert tab.property_scroll.widget() is tab.property_panel
    assert tab.property_scroll.widgetResizable()
    assert tab.vBoxLayout.stretch(tab.vBoxLayout.indexOf(tab.splitter)) == 1


def test_selecting_node_resets_property_scroll_to_top(tmp_path):
    app_instance = app()
    tab = setup_tab(tmp_path)
    tab.create_tree()
    root = tab.tree_widget.topLevelItem(0)
    child = root.child(0)
    tab.property_scroll.verticalScrollBar().setValue(999)

    tab.tree_widget.setCurrentItem(child)
    app_instance.processEvents()
    app_instance.processEvents()

    assert tab.property_scroll.verticalScrollBar().value() == 0


def test_delete_tree_removes_file_and_clears_editor(tmp_path, monkeypatch):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    path = tab.current_path

    monkeypatch.setattr("ok.gui.tasks.BehaviorTreeTab.MessageBox", lambda *args, **kwargs: SimpleNamespace(exec=lambda: True))
    tab.delete_tree()

    assert not path or not __import__("os").path.exists(path)
    assert tab.file_list.count() == 0
    assert tab.tree_data is None


def test_running_tree_disables_editor_until_stopped(tmp_path):
    tab = setup_tab(tmp_path)
    tab.create_tree()
    task = SimpleNamespace(
        running=False,
        enabled=True,
        disable=lambda: None,
    )
    og.task_manager.behavior_tree_loader.tasks_by_path[__import__("os").path.normpath(tab.current_path)] = task
    removed = []

    def cancel_onetime_task(cancel_task):
        removed.append(cancel_task)
        cancel_task.enabled = False

    og.executor = SimpleNamespace(current_task=None, cancel_onetime_task=cancel_onetime_task)

    tab.update_run_buttons(task)

    assert not tab.save_button.isEnabled()
    assert not tab.selected_node_type_combo.isEnabled()
    assert not tab.node_type_combo.isEnabled()
    assert not tab.add_child_button.isEnabled()
    assert tab.stop_button.isEnabled()

    tab.stop_running_tree()

    assert removed == [task]
    assert tab.save_button.isEnabled()
    assert tab.selected_node_type_combo.isEnabled()
    assert tab.node_type_combo.isEnabled()
    assert tab.add_child_button.isEnabled()

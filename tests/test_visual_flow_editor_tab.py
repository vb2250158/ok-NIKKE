from types import SimpleNamespace

import json
import xml.etree.ElementTree as ET

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
    QGraphicsTextItem,
    QGraphicsView,
    QLineEdit,
    QPlainTextEdit,
    QTabWidget,
)

from ok import og
from ok.gui.tasks.BehaviorTreeTab import BehaviorTreeTab
from ok.gui.visual_flow.flow_data import FlowChartFlowData
from ok.gui.visual_flow.flow_chart_view import (
    FLOW_EDGE_KEY_ROLE,
    FLOW_EDGE_ANIMATION_ROLE,
    FLOW_EDGE_MARKER_ROLE,
    FLOW_GROUP_LABEL_ROLE,
    FLOW_GROUP_STYLE_ROLE,
    FLOW_NODE_HEIGHT,
    FLOW_NODE_SHAPE_ROLE,
    FLOW_NODE_WIDTH,
    FlowChartView,
)
from ok.gui.visual_flow.flow_chart_tab import FlowChartTab
from ok.gui.visual_flow.node_editor_model import VisualNodeParamEditorModel
from ok.gui.visual_flow.render_model import FlowChartRenderModel
from ok.gui.visual_flow.visual_flow_tab import FLOW_TYPE_ROLE, PATH_ROLE, VisualFlowTab
from ok.gui.visual_flow.visual_flow_editor_tab import VisualFlowEditorTab
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowPropertyPanel
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowInfoDialog
from ok.task.behavior_tree import create_default_behavior_tree, default_behavior_tree_registry
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART, VISUAL_FLOW_TYPE_KEY


class DummyTaskManager:
    def __init__(self, tmp_path):
        self.behavior_tree_loader = SimpleNamespace(
            tree_folder=str(tmp_path / "trees"),
            errors={},
            registry=default_behavior_tree_registry,
            tasks_by_path={},
        )
        self.flow_chart_loader = SimpleNamespace(
            flow_folder=str(tmp_path / "flows"),
            errors={},
            tasks_by_path={},
        )

    def refresh_behavior_tree_tasks(self, emit=True):
        return []

    def refresh_flow_chart_tasks(self, emit=True):
        return []


def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    return instance


def test_visual_flow_property_panel_translations_are_not_question_marks():
    required_sources = {
        "New",
        "Copy",
        "Delete",
        "Save",
        "Refresh",
        "Run Selected Task",
        "Stop Task",
    }
    for path in ["ok/gui/i18n/zh_CN.ts", "ok/gui/i18n/zh_TW.ts"]:
        root = ET.parse(path).getroot()
        for context in root.findall("context"):
            if context.findtext("name") != "VisualFlowPropertyPanel":
                continue
            bad = [
                (message.findtext("source"), message.findtext("translation"))
                for message in context.findall("message")
                if "?" in (message.findtext("translation") or "")
            ]
            assert bad == []
            translated_sources = {
                message.findtext("source")
                for message in context.findall("message")
                if message.findtext("translation")
            }
            assert required_sources <= translated_sources


def test_visual_flow_editors_share_base_toolbar(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)

    behavior_tree_tab = BehaviorTreeTab()
    flow_chart_tab = FlowChartTab()

    assert isinstance(behavior_tree_tab, VisualFlowEditorTab)
    assert isinstance(flow_chart_tab, VisualFlowEditorTab)
    behavior_tree_buttons = [
        behavior_tree_tab.new_button.text(),
        behavior_tree_tab.copy_button.text(),
        behavior_tree_tab.delete_button.text(),
        behavior_tree_tab.save_button.text(),
        behavior_tree_tab.refresh_button.text(),
        behavior_tree_tab.run_button.text(),
        behavior_tree_tab.stop_button.text(),
    ]
    flow_chart_buttons = [
        flow_chart_tab.new_button.text(),
        flow_chart_tab.copy_button.text(),
        flow_chart_tab.delete_button.text(),
        flow_chart_tab.save_button.text(),
        flow_chart_tab.refresh_button.text(),
        flow_chart_tab.run_button.text(),
        flow_chart_tab.stop_button.text(),
    ]

    assert flow_chart_buttons == behavior_tree_buttons


def test_visual_flow_editors_share_property_panel_class(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)

    behavior_tree_tab = BehaviorTreeTab()
    flow_chart_tab = FlowChartTab()

    assert isinstance(behavior_tree_tab.property_scroll, VisualFlowPropertyPanel)
    assert isinstance(flow_chart_tab.property_panel, VisualFlowPropertyPanel)


def test_visual_flow_task_info_is_not_in_right_property_panel(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)

    behavior_tree_tab = BehaviorTreeTab()
    flow_chart_tab = FlowChartTab()

    assert behavior_tree_tab.property_scroll.task_form_widget.isHidden()
    assert flow_chart_tab.property_panel.task_form_widget.isHidden()
    assert behavior_tree_tab.info_button.text() == flow_chart_tab.info_button.text()
    assert behavior_tree_tab.info_button.isEnabled()
    assert flow_chart_tab.info_button.isEnabled()
    assert behavior_tree_tab.property_scroll.new_node_type_combo is None
    assert behavior_tree_tab.canvas_node_toolbar.parent() is behavior_tree_tab.graph_view
    assert behavior_tree_tab.add_child_button.parent() is behavior_tree_tab.canvas_node_toolbar
    assert flow_chart_tab.property_panel.new_node_type_combo is None
    assert flow_chart_tab.canvas_node_toolbar.parent() is flow_chart_tab.graph_view
    assert flow_chart_tab.add_node_button.parent() is flow_chart_tab.canvas_node_toolbar


def test_visual_flow_info_dialog_uses_multiline_description():
    app()
    dialog = VisualFlowInfoDialog("Info", "Name", "第一行\n第二行", True)

    assert isinstance(dialog.description_edit, QPlainTextEdit)
    assert dialog.description_edit.toPlainText() == "第一行\n第二行"

    dialog.description_edit.setPlainText("更新说明\n继续说明")

    assert dialog.read_header()["description"] == "更新说明\n继续说明"


def test_flow_chart_node_structure_actions_live_on_canvas_toolbar(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.create_flow()
    first_uid = tab.selected_uid

    tab.new_node_type_combo.set_current_node_type("wait")
    tab.add_node()

    assert tab.selected_uid != first_uid
    assert len(tab.flow_data.data["nodes"]) == 2
    assert tab.flow_data.data["edges"][-1]["from"] == first_uid
    assert tab.flow_data.data["edges"][-1]["to"] == tab.selected_uid
    assert tab.graph_view.node_items[tab.selected_uid].selected


def test_flow_chart_canvas_toolbar_stays_fixed_when_view_scrolls_and_zooms(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.graph_view.resize(420, 320)
    tab.graph_view.show()
    tab.graph_view.scene_obj.setSceneRect(0, 0, 2000, 1800)
    tab.position_canvas_node_toolbar()
    before = tab.canvas_node_toolbar.geometry()

    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(480)
    tab.graph_view.scale(1.2, 1.2)
    tab.graph_view.zoom = 1.2
    tab.position_canvas_node_toolbar()

    assert tab.canvas_node_toolbar.geometry().topLeft() == before.topLeft()
    viewport_rect = tab.graph_view.viewport().geometry()
    assert tab.canvas_node_toolbar.geometry().right() <= viewport_rect.right()


def test_flow_chart_undo_redo_restores_node_structure_and_properties(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.create_flow()
    first_uid = tab.selected_uid

    tab.add_node()
    added_uid = tab.selected_uid

    tab.undo_visual_flow_edit()

    assert [node["uid"] for node in tab.flow_data.data["nodes"]] == [first_uid]
    assert tab.flow_data.data["edges"] == []
    assert tab.selected_uid == first_uid

    tab.redo_visual_flow_edit()

    assert [node["uid"] for node in tab.flow_data.data["nodes"]] == [first_uid, added_uid]
    assert tab.flow_data.data["edges"][-1]["to"] == added_uid
    assert tab.selected_uid == added_uid

    tab.node_name_edit.setText("可撤回节点")

    assert tab.flow_data.node(added_uid).get("name") == "可撤回节点"

    tab.undo_visual_flow_edit()

    assert tab.flow_data.node(added_uid).get("name") != "可撤回节点"
    assert tab.node_name_edit.text() != "可撤回节点"

    tab.redo_visual_flow_edit()

    assert tab.flow_data.node(added_uid).get("name") == "可撤回节点"
    assert tab.node_name_edit.text() == "可撤回节点"


def test_flow_chart_info_dialog_updates_task_header(tmp_path, monkeypatch):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.create_flow()

    class FakeInfoDialog:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return True

        def read_header(self):
            return {
                "name": "弹窗流程图",
                "description": "双击配置",
                "visible_in_task_list": True,
            }

    monkeypatch.setattr("ok.gui.visual_flow.flow_chart_tab.VisualFlowInfoDialog", FakeInfoDialog)

    tab.show_visual_flow_info()

    assert tab.flow_data.name == "弹窗流程图"
    assert tab.flow_data.description == "双击配置"
    assert tab.flow_data.visible_in_task_list is True
    assert tab.property_panel.task_name_edit.text() == "弹窗流程图"


def test_behavior_tree_info_dialog_updates_task_header(tmp_path, monkeypatch):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = BehaviorTreeTab()
    tab.create_tree()

    class FakeInfoDialog:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return True

        def read_header(self):
            return {
                "name": "弹窗行为树",
                "description": "右上角配置",
                "visible_in_task_list": False,
            }

    monkeypatch.setattr("ok.gui.tasks.BehaviorTreeTab.VisualFlowInfoDialog", FakeInfoDialog)

    tab.show_visual_flow_info()

    assert tab.tree_data["name"] == "弹窗行为树"
    assert tab.tree_data["description"] == "右上角配置"
    assert tab.tree_data["visibleInTaskList"] is False
    assert tab.property_scroll.task_name_edit.text() == "弹窗行为树"


def test_visual_flow_editors_share_node_param_editor_module(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)

    behavior_tree_tab = BehaviorTreeTab()
    flow_chart_tab = FlowChartTab()

    assert isinstance(behavior_tree_tab.node_param_editor, VisualNodeParamEditorModel)
    assert isinstance(flow_chart_tab.node_param_editor, VisualNodeParamEditorModel)


def test_flow_chart_render_model_extracts_specs_before_qt_rendering(tmp_path):
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "diagramNoteVisible": True,
        "description": "Render model note",
        "subgraphs": [{"id": "prep", "title": "准备", "nodes": ["a"]}],
        "visualEdges": ["prep --> |handoff| b"],
        "nodes": [
            {"uid": "a", "type": "start", "name": "A"},
            {"uid": "b", "type": "end", "name": "B"},
        ],
        "edges": [{"from": "a", "to": "b", "label": "next"}],
    }
    flow_data = FlowChartFlowData(str(tmp_path / "flow.json"), data)
    nodes = list(flow_data.wrapper_by_uid.values())

    model = FlowChartRenderModel.from_flow_data(flow_data, nodes, {"a": (10, 20), "b": (30, 40)})

    assert [node.uid for node in model.nodes] == ["a", "b"]
    assert [(edge.source_uid, edge.target_uid, edge.visual["label"]) for edge in model.edges] == [("a", "b", "next")]
    assert [(group.label, group.uids) for group in model.groups] == [("准备", ("a",))]
    assert [(edge.source, edge.target, edge.visual["label"]) for edge in model.visual_edges] == [("prep", "b", "handoff")]
    assert model.diagram_note is not None
    assert model.diagram_note.visible is True


def test_visual_flow_canvases_do_not_use_always_hand_drag_cursor(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)

    behavior_tree_tab = BehaviorTreeTab()
    flow_chart_tab = FlowChartTab()

    assert behavior_tree_tab.graph_view.dragMode() == QGraphicsView.NoDrag
    assert flow_chart_tab.graph_view.dragMode() == QGraphicsView.NoDrag


def test_visual_flow_tab_uses_one_grouped_resource_list(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tree_folder = tmp_path / "trees"
    flow_folder = tmp_path / "flows"
    tree_folder.mkdir()
    flow_folder.mkdir()
    tree_path = tree_folder / "child_tree.json"
    flow_path = flow_folder / "main_flow.json"
    tree_path.write_text(json.dumps(create_default_behavior_tree("Tree"), ensure_ascii=False), encoding="utf-8")
    flow_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "flow",
        "name": "Flow",
        "nodes": [],
        "edges": [],
    }, ensure_ascii=False), encoding="utf-8")

    tab = VisualFlowTab()

    assert not tab.findChildren(QTabWidget)
    assert tab.resource_tree.topLevelItemCount() == 2
    assert tab.resource_tree.topLevelItem(0).text(0).startswith(tab.tr("流程图"))
    assert tab.resource_tree.topLevelItem(1).text(0).startswith(tab.tr("行为树"))
    flow_item = tab.resource_tree.topLevelItem(0).child(0)
    tree_item = tab.resource_tree.topLevelItem(1).child(0)
    assert flow_item.text(0) == f"{tab.tr('流程图')} - Flow"
    assert tree_item.text(0) == f"{tab.tr('行为树')} - Tree"
    assert "main_flow.json" in flow_item.toolTip(0)
    assert "child_tree.json" in tree_item.toolTip(0)
    assert flow_item.data(0, FLOW_TYPE_ROLE) == FLOW_TYPE_FLOW_CHART
    assert tree_item.data(0, FLOW_TYPE_ROLE) == FLOW_TYPE_BEHAVIOR_TREE
    assert flow_item.data(0, PATH_ROLE).endswith("main_flow.json")
    assert tree_item.data(0, PATH_ROLE).endswith("child_tree.json")

    tab.resource_tree.setCurrentItem(tree_item)
    assert tab.editor_stack.currentWidget() is tab.behavior_tree_tab

    flow_group = tab.resource_tree.topLevelItem(0)
    tab.resource_tree.setCurrentItem(flow_group)
    assert tab.editor_stack.currentWidget() is tab.flow_chart_tab

    tab.search_edit.setText("Tree")
    app().processEvents()

    assert flow_item.isHidden()
    assert not tree_item.isHidden()

    tab.resource_tree.setCurrentItem(tree_item)

    assert tab.editor_stack.currentWidget() is tab.behavior_tree_tab
    assert tab.behavior_tree_tab.current_path.endswith("child_tree.json")


def test_visual_flow_tab_opens_child_references_across_flow_types(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tree_folder = tmp_path / "trees"
    flow_folder = tmp_path / "flows"
    tree_folder.mkdir()
    flow_folder.mkdir()
    tree_path = tree_folder / "child_tree.json"
    flow_path = flow_folder / "main_flow.json"
    tree_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_BEHAVIOR_TREE,
        "uid": "tree",
        "name": "Tree",
        "root": {
            "uid": "run-flow",
            "type": "run_flow_chart",
            "name": "Run Flow",
            "params": {"flow_path": "main_flow.json"},
        },
    }, ensure_ascii=False), encoding="utf-8")
    flow_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "run-tree",
                "type": "run_behavior_tree",
                "name": "Run Tree",
                "params": {"tree_path": "child_tree.json"},
            }
        ],
        "edges": [],
    }, ensure_ascii=False), encoding="utf-8")

    tab = VisualFlowTab()

    assert tab.flow_chart_tab.graph_view.open_child_visual_flow("run-tree") is True
    assert tab.editor_stack.currentWidget() is tab.behavior_tree_tab
    assert tab.behavior_tree_tab.current_path.endswith("child_tree.json")

    assert tab.behavior_tree_tab.open_child_visual_flow("run-flow") is True
    assert tab.editor_stack.currentWidget() is tab.flow_chart_tab
    assert tab.flow_chart_tab.flow_data.path.endswith("main_flow.json")


def test_visual_flow_tab_replays_cached_subtree_status_after_navigation(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tree_folder = tmp_path / "trees"
    flow_folder = tmp_path / "flows"
    tree_folder.mkdir()
    flow_folder.mkdir()
    tree_path = tree_folder / "child_tree.json"
    flow_path = flow_folder / "parent_flow.json"
    tree_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_BEHAVIOR_TREE,
        "uid": "child-tree",
        "name": "Child Tree",
        "root": {
            "uid": "child-root",
            "type": "sequence",
            "name": "Child Root",
            "children": [
                {
                    "uid": "child-action",
                    "type": "action",
                    "name": "Child Action",
                    "params": {"action": "click_template"},
                },
            ],
        },
    }, ensure_ascii=False), encoding="utf-8")
    flow_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "parent-flow",
        "name": "Parent Flow",
        "nodes": [
            {
                "uid": "run-tree",
                "type": "run_behavior_tree",
                "name": "Run Tree",
                "params": {"tree_path": "child_tree.json"},
            }
        ],
        "edges": [],
    }, ensure_ascii=False), encoding="utf-8")

    tab = VisualFlowTab()
    parent_item = tab.find_resource_item(FLOW_TYPE_FLOW_CHART, str(flow_path))
    tab.resource_tree.setCurrentItem(parent_item)

    tab.behavior_tree_tab.on_node_status(None, {
        "tree_uid": "child-tree",
        "node_uid": "child-root",
        "status": "success",
        "statuses": {"child-root": "success", "child-action": "running"},
    })

    assert tab.flow_chart_tab.graph_view.open_child_visual_flow("run-tree") is True
    assert tab.editor_stack.currentWidget() is tab.behavior_tree_tab
    assert tab.behavior_tree_tab.current_path.endswith("child_tree.json")

    child_root = tab.behavior_tree_tab.graph_view.node_items["child-root"]
    child_action = tab.behavior_tree_tab.graph_view.node_items["child-action"]
    assert child_root.status == "success"
    assert child_root.brush().color() == child_root.fill_color("success")
    assert child_action.status == "running"
    assert child_action.brush().color() == child_action.fill_color("running")


def test_visual_flow_tab_replays_cached_subflow_status_after_navigation(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    flow_folder = tmp_path / "flows"
    flow_folder.mkdir()
    parent_path = flow_folder / "parent.json"
    child_path = flow_folder / "child.json"
    parent_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "parent-flow",
        "name": "Parent",
        "nodes": [
            {
                "uid": "run-child",
                "type": "run_flow_chart",
                "name": "Run Child",
                "params": {"flow_path": "child.json"},
            },
        ],
        "edges": [],
    }, ensure_ascii=False), encoding="utf-8")
    child_path.write_text(json.dumps({
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "child-flow",
        "name": "Child",
        "nodes": [
            {"uid": "child-start", "type": "action", "name": "Child Start"},
            {"uid": "child-end", "type": "wait", "name": "Child End"},
        ],
        "edges": [{"from": "child-start", "to": "child-end", "label": "next"}],
    }, ensure_ascii=False), encoding="utf-8")

    tab = VisualFlowTab()
    parent_item = tab.find_resource_item(FLOW_TYPE_FLOW_CHART, str(parent_path))
    tab.resource_tree.setCurrentItem(parent_item)

    tab.flow_chart_tab.on_node_status(None, {
        "tree_uid": "child-flow",
        "node_uid": "child-start",
        "status": "success",
        "statuses": {"child-start": "success", "child-end": "running"},
    })

    assert tab.flow_chart_tab.graph_view.open_child_visual_flow("run-child") is True
    assert tab.editor_stack.currentWidget() is tab.flow_chart_tab
    assert tab.flow_chart_tab.flow_data.path.endswith("child.json")

    child_start = tab.flow_chart_tab.graph_view.node_items["child-start"]
    child_end = tab.flow_chart_tab.graph_view.node_items["child-end"]
    assert child_start.status == "success"
    assert child_start.wrapper_item.brush().color() == child_start.status_fill_color("success")
    assert child_end.status == "running"
    assert child_end.wrapper_item.brush().color() == child_end.status_fill_color("running")
    expected_edge_color = tab.flow_chart_tab.graph_view.edge_status_color("success", "running")
    edge_line = tab.flow_chart_tab.graph_view.edge_line_items[("child-start", "child-end")]
    assert edge_line.pen().color() == expected_edge_color
    edge_labels = tab.flow_chart_tab.graph_view.edge_label_items[("child-start", "child-end")]
    assert any(
        isinstance(item, QGraphicsSimpleTextItem) and item.brush().color() == expected_edge_color
        for item in edge_labels
    )


def test_flow_chart_tab_ignores_behavior_tree_status_events_with_same_uid(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    flow = {
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": "shared-uid",
        "name": "Flow",
        "nodes": [
            {"uid": "node", "type": "wait", "name": "Node", "params": {"seconds": 0}},
        ],
        "edges": [],
    }
    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), flow))

    tab.on_node_status(None, {
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_BEHAVIOR_TREE,
        "tree_uid": "shared-uid",
        "node_uid": "node",
        "status": "running",
    })

    assert tab.graph_view.node_items["node"].status == ""
    assert tab.node_statuses_by_flow_uid == {}


def test_behavior_tree_tab_ignores_flow_chart_status_events_with_same_uid(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = BehaviorTreeTab()
    tree = {
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_BEHAVIOR_TREE,
        "uid": "shared-uid",
        "name": "Tree",
        "root": {
            "uid": "node",
            "type": "sequence",
            "name": "Node",
            "children": [],
        },
    }
    tab.set_tree_data(str(tmp_path / "trees" / "tree.json"), tree)

    tab.on_node_status(None, {
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "tree_uid": "shared-uid",
        "node_uid": "node",
        "status": "running",
    })

    assert tab.graph_view.node_items["node"].status == ""
    assert tab.node_statuses_by_tree_uid == {}


def test_flow_chart_run_behavior_tree_node_uses_tree_path_dropdown(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    og.task_manager.behavior_tree_loader.tasks_by_path = {
        str(tmp_path / "trees" / "close.json"): SimpleNamespace(name="关闭公告", tree_path=str(tmp_path / "trees" / "close.json")),
        str(tmp_path / "trees" / "enter.json"): SimpleNamespace(name="进入游戏", tree_path=str(tmp_path / "trees" / "enter.json")),
    }
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "流程图",
        "nodes": [
            {
                "uid": "run-tree",
                "type": "run_behavior_tree",
                "name": "运行行为树",
                "params": {"tree_path": "close.json"},
            }
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    _spec, combo = tab.node_param_widgets["tree_path"]
    assert combo.count() == 2
    assert combo.currentData() == "close.json"

    combo.setCurrentIndex(combo.findData("enter.json"))

    assert data["nodes"][0]["params"]["tree_path"] == "enter.json"


def test_flow_chart_child_reference_nodes_show_jump_badge(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "run-child",
                "type": "run_flow_chart",
                "name": "运行子流程",
                "params": {"flow_path": "child.json"},
            },
            {
                "uid": "plain",
                "type": "action",
                "name": "普通动作",
                "params": {"action": "click_template"},
            },
        ],
        "edges": [{"from": "run-child", "to": "plain"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    child_item = tab.graph_view.node_items["run-child"]
    plain_item = tab.graph_view.node_items["plain"]
    assert len(child_item.jump_items) == 2
    assert any(isinstance(item, QGraphicsSimpleTextItem) and item.text() == ">>" for item in child_item.jump_items)
    assert "子流程图: child.json" in child_item.jump_items[0].toolTip()
    assert plain_item.jump_items == []


def test_flow_chart_action_node_uses_shared_template_param_editor(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=SimpleNamespace(feature_dict={"Start": object(), "Confirm": object()}), current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "流程图",
        "nodes": [
            {
                "uid": "click-start",
                "type": "action",
                "name": "点击开始",
                "params": {
                    "action": "click_template",
                    "template": "Start",
                    "threshold": 0.72,
                },
            }
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert tab.node_type_combo.current_node_type() == "action"
    flow_node_types = {spec.node_type for spec in tab.node_type_combo.specs}
    assert "sequence" not in flow_node_types
    assert "selector" not in flow_node_types
    assert "flow_choice" in flow_node_types
    assert {"start", "end"}.issubset(flow_node_types)
    assert {"action", "template", "threshold"}.issubset(tab.node_param_widgets.keys())
    _spec, action_combo = tab.node_param_widgets["action"]
    assert action_combo.currentText() == "Click Template"
    assert action_combo.currentData() == "click_template"
    _spec, threshold_edit = tab.node_param_widgets["threshold"]
    assert isinstance(threshold_edit, QLineEdit)
    assert threshold_edit.text() == "0.72"
    _spec, template_combo = tab.node_param_widgets["template"]
    assert template_combo.currentText() == "Start"

    template_combo.setCurrentText("Confirm")

    assert data["nodes"][0]["params"]["template"] == "Confirm"


def test_flow_chart_template_param_editor_preserves_visual_rule_template_ref(tmp_path):
    app()
    og.executor = SimpleNamespace(
        feature_set=SimpleNamespace(
            feature_dict={"Farm": object(), "Farm_1": object(), "Farm_2": object()},
            visual_rule_dict={"Farm": object()},
        ),
        current_task=None,
    )
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "流程图",
        "nodes": [
            {
                "uid": "click-farm",
                "type": "action",
                "name": "点击农田",
                "params": {
                    "action": "click_template",
                    "template": {"name": "Farm", "type": "rule"},
                },
            }
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    _spec, template_combo = tab.node_param_widgets["template"]
    assert template_combo.currentText() == "规则模板  Farm"
    assert template_combo.findText("Farm") >= 0

    template_combo.setCurrentText("Farm")

    assert data["nodes"][0]["params"]["template"] == "Farm"

    template_combo.setCurrentText("规则模板  Farm")

    assert data["nodes"][0]["params"]["template"] == {"name": "Farm", "type": "rule"}


def test_flow_chart_advanced_json_edits_whole_node_payload(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    flow_path = tmp_path / "flows" / "flow.json"
    flow_path.parent.mkdir()
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "build",
                "type": "action",
                "name": "Build",
                "params": {"action": "click_template", "template": "Mill"},
                "visual": {"templates": ["Mill", "Confirm"]},
            }
        ],
        "edges": [],
    }
    tab.set_flow_data(FlowChartFlowData(str(flow_path), data))

    edited = json.loads(tab.node_detail_edit.toPlainText())
    edited["name"] = "Build Mill"
    edited["visual"]["templates"].append("Jump")
    tab.node_detail_edit.setPlainText(json.dumps(edited, ensure_ascii=False))

    assert tab.save_visual_flow() is True

    saved = json.loads(flow_path.read_text(encoding="utf-8"))
    assert saved["nodes"][0]["name"] == "Build Mill"
    assert saved["nodes"][0]["visual"]["templates"] == ["Mill", "Confirm", "Jump"]


def test_flow_chart_view_uses_layered_layout_instead_of_stale_positions(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "流程图",
        "nodes": [
            {
                "uid": "top",
                "type": "screenshot",
                "name": "顶部",
                "position": {"x": 30, "y": 80},
                "params": {"name": "top"},
            },
            {
                "uid": "deep",
                "type": "action",
                "name": "底部",
                "position": {"x": 300, "y": 2000},
                "params": {"action": "relative_click"},
            },
        ],
        "edges": [{"from": "top", "to": "deep"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    top = tab.graph_view.node_items["top"].pos()
    deep = tab.graph_view.node_items["deep"].pos()
    assert deep.y() > top.y()
    assert deep.x() == top.x()
    assert tab.graph_view.scene_obj.sceneRect().bottom() < 1000


def test_flow_chart_view_uses_node_positions_when_layout_is_manual(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Manual Flow",
        "layout": {"mode": "manual"},
        "nodes": [
            {
                "uid": "left",
                "type": "screenshot",
                "name": "Left",
                "position": {"x": 30, "y": 80},
            },
            {
                "uid": "right",
                "type": "action",
                "name": "Right",
                "position": {"x": 360, "y": 180},
                "params": {"action": "relative_click"},
            },
        ],
        "edges": [{"from": "left", "to": "right"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert tab.graph_view.node_items["left"].pos() == QPointF(30, 80)
    assert tab.graph_view.node_items["right"].pos() == QPointF(360, 180)


def test_flow_chart_view_manual_layout_falls_back_to_auto_for_nodes_without_positions(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Manual Flow",
        "layout": {"auto": False},
        "nodes": [
            {
                "uid": "fixed",
                "type": "screenshot",
                "name": "Fixed",
                "position": {"x": 120, "y": 240},
            },
            {
                "uid": "auto",
                "type": "action",
                "name": "Auto",
                "params": {"action": "relative_click"},
            },
        ],
        "edges": [{"from": "fixed", "to": "auto"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert tab.graph_view.node_items["fixed"].pos() == QPointF(120, 240)
    assert tab.graph_view.node_items["auto"].pos() != QPointF(0, 0)
    assert tab.graph_view.node_items["auto"].pos() != QPointF(120, 240)


def test_flow_chart_view_layered_layout_stacks_parallel_nodes(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "first",
                "type": "action",
                "name": "First",
                "params": {"action": "click_template"},
            },
            {
                "uid": "second",
                "type": "action",
                "name": "Second",
                "params": {"action": "click_template"},
            },
            {
                "uid": "third",
                "type": "action",
                "name": "Third",
                "params": {"action": "click_template"},
            },
        ],
        "edges": [{"from": "first", "to": "second"}, {"from": "first", "to": "third"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    first_x = tab.graph_view.node_items["first"].pos().x()
    first_y = tab.graph_view.node_items["first"].pos().y()
    second_x = tab.graph_view.node_items["second"].pos().x()
    second_y = tab.graph_view.node_items["second"].pos().y()
    third_x = tab.graph_view.node_items["third"].pos().x()
    third_y = tab.graph_view.node_items["third"].pos().y()
    assert second_y > first_y
    assert third_y == second_y
    assert third_x >= second_x + 244
    assert first_x == (second_x + third_x) / 2


def test_flow_chart_view_uses_data_driven_rank_and_order_hints(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {
                "uid": "left",
                "type": "action",
                "name": "Left",
                "visual": {"order": 2},
                "params": {"action": "click_template"},
            },
            {
                "uid": "right",
                "type": "action",
                "name": "Right",
                "visual": {"order": 1},
                "params": {"action": "click_template"},
            },
            {
                "uid": "later",
                "type": "wait",
                "name": "Later",
                "visual": {"rank": 3},
                "params": {"seconds": 1},
            },
        ],
        "edges": [
            {"from": "start", "to": "left"},
            {"from": "start", "to": "right"},
            {"from": "start", "to": "later"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"].pos()
    left = tab.graph_view.node_items["left"].pos()
    right = tab.graph_view.node_items["right"].pos()
    later = tab.graph_view.node_items["later"].pos()
    assert right.x() < left.x()
    assert later.y() > left.y()
    assert later.y() == start.y() + (FLOW_NODE_HEIGHT + 110) * 3


def test_flow_chart_view_uses_flow_level_rank_and_order_hints(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {
            "sameRank": [["left", "right"]],
            "nodeRanks": {"later": 3},
            "nodeOrders": {"right": 1, "left": 2},
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {"uid": "left", "type": "action", "name": "Left", "params": {"action": "click_template"}},
            {"uid": "right", "type": "action", "name": "Right", "params": {"action": "click_template"}},
            {"uid": "later", "type": "wait", "name": "Later", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "start", "to": "left"},
            {"from": "start", "to": "right"},
            {"from": "start", "to": "later"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"].pos()
    left = tab.graph_view.node_items["left"].pos()
    right = tab.graph_view.node_items["right"].pos()
    later = tab.graph_view.node_items["later"].pos()
    assert right.x() < left.x()
    assert right.y() == left.y()
    assert later.y() == start.y() + (FLOW_NODE_HEIGHT + 110) * 3


def test_flow_chart_view_uses_flow_level_layout_spacing(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {
            "rankSep": 160,
            "nodeSep": 80,
            "marginY": 55,
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {"uid": "left", "type": "action", "name": "Left", "params": {"action": "click_template"}},
            {"uid": "right", "type": "action", "name": "Right", "params": {"action": "click_template"}},
        ],
        "edges": [
            {"from": "start", "to": "left"},
            {"from": "start", "to": "right"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"].pos()
    left = tab.graph_view.node_items["left"].pos()
    right = tab.graph_view.node_items["right"].pos()
    assert start.y() == 55
    assert left.y() == start.y() + FLOW_NODE_HEIGHT + 160
    assert right.y() == left.y()
    assert right.x() - left.x() >= FLOW_NODE_WIDTH + 80


def test_flow_chart_view_uses_mermaid_direction_from_flow_data(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "metadata": {"layout": {"direction": "LR"}},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {"uid": "middle", "type": "action", "name": "Middle", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "End", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "start", "to": "middle"},
            {"from": "middle", "to": "end"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"].pos()
    middle = tab.graph_view.node_items["middle"].pos()
    end = tab.graph_view.node_items["end"].pos()
    assert middle.x() > start.x()
    assert end.x() > middle.x()
    assert start.y() == middle.y() == end.y()


def test_flow_chart_view_uses_mermaid_rl_direction_from_flow_data(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "metadata": {"layout": {"direction": "RL"}},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {"uid": "middle", "type": "action", "name": "Middle", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "End", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "start", "to": "middle"},
            {"from": "middle", "to": "end"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"].pos()
    middle = tab.graph_view.node_items["middle"].pos()
    end = tab.graph_view.node_items["end"].pos()
    assert middle.x() < start.x()
    assert end.x() < middle.x()
    assert start.y() == middle.y() == end.y()


def test_flow_chart_view_keeps_template_previews_on_layered_nodes(tmp_path):
    app()
    image_path = tmp_path / "screen.png"
    image = QImage(40, 24, QImage.Format_RGB32)
    image.fill(QColor("#445566"))
    assert image.save(str(image_path))
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_path.name, "width": 40, "height": 24}],
        "annotations": [{"id": 1, "image_id": 1, "category_id": 7, "bbox": [10, 5, 20, 10]}],
        "categories": [{"id": 7, "name": "Start", "supercategory": ""}],
    }, ensure_ascii=False), encoding="utf-8")
    og.config = {"template_matching": {"coco_feature_json": str(coco_path)}}
    og.executor = SimpleNamespace(feature_set=SimpleNamespace(feature_dict={"Start": object()}), current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "click-start",
                "type": "action",
                "name": "Click Start",
                "params": {"action": "click_template", "template": "Start"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    node_item = tab.graph_view.node_items["click-start"]
    assert node_item.childItems()
    assert any(isinstance(child, QGraphicsPixmapItem) for child in node_item.childItems())


def test_flow_chart_view_shows_grid_for_many_template_previews(tmp_path):
    app()
    image_path = tmp_path / "screen.png"
    image = QImage(120, 80, QImage.Format_RGB32)
    image.fill(QColor("#445566"))
    assert image.save(str(image_path))
    template_names = [f"Template {index}" for index in range(1, 7)]
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_path.name, "width": 120, "height": 80}],
        "annotations": [
            {"id": index, "image_id": 1, "category_id": index, "bbox": [index * 4, index * 3, 18, 18]}
            for index in range(1, 7)
        ],
        "categories": [
            {"id": index, "name": name, "supercategory": ""}
            for index, name in enumerate(template_names, start=1)
        ],
    }, ensure_ascii=False), encoding="utf-8")
    og.config = {"template_matching": {"coco_feature_json": str(coco_path)}}
    og.executor = SimpleNamespace(feature_set=SimpleNamespace(feature_dict={name: object() for name in template_names}), current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "multi-template",
                "type": "action",
                "name": "Multi Template",
                "params": {"action": "click_template", "templates": template_names},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    node_item = tab.graph_view.node_items["multi-template"]
    preview_borders = [
        child
        for child in node_item.childItems()
        if isinstance(child, QGraphicsRectItem)
        and child.toolTip() == "\n".join(template_names)
        and child.rect().width() <= 22
    ]
    preview_images = [
        child
        for child in node_item.childItems()
        if isinstance(child, QGraphicsPixmapItem)
    ]
    assert len(preview_borders) == 6
    assert len(preview_images) == 6
    assert len({round(border.pos().y() + border.rect().y(), 2) for border in preview_borders}) == 2
    assert max(border.rect().right() + border.pos().x() for border in preview_borders) <= FLOW_NODE_WIDTH


def test_flow_chart_view_shows_explicit_visual_image_preview(tmp_path):
    app()
    flow_folder = tmp_path / "flows"
    image_folder = flow_folder / "images"
    image_folder.mkdir(parents=True)
    image_path = image_folder / "entry.png"
    image = QImage(48, 32, QImage.Format_RGB32)
    image.fill(QColor("#aa7733"))
    assert image.save(str(image_path))
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "entry",
                "type": "screenshot",
                "name": "入口截图",
                "visual": {"image": "images/entry.png"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(flow_folder / "flow.json"), data))

    node_item = tab.graph_view.node_items["entry"]
    preview_images = [child for child in node_item.childItems() if isinstance(child, QGraphicsPixmapItem)]
    preview_borders = [
        child
        for child in node_item.childItems()
        if isinstance(child, QGraphicsRectItem) and child.toolTip() == str(image_path)
    ]
    assert len(preview_images) == 1
    assert preview_images[0].toolTip() == str(image_path)
    assert preview_borders


def test_flow_chart_view_uses_decision_wrapper_and_branch_edge_labels(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "choice",
                "type": "flow_choice",
                "name": "还有订单?",
                "branches": [
                    {"condition": "has_order", "to": "submit"},
                    {"to": "exit"},
                ],
            },
            {
                "uid": "submit",
                "type": "action",
                "name": "提交",
                "params": {"action": "click_template"},
            },
            {
                "uid": "exit",
                "type": "wait",
                "name": "退出",
                "params": {"seconds": 1},
            },
        ],
        "edges": [{"from": "choice", "to": "submit"}, {"from": "choice", "to": "exit"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    choice_item = tab.graph_view.node_items["choice"]
    assert isinstance(choice_item.wrapper_item, QGraphicsRectItem)
    assert choice_item.shape_marker_item is not None
    labels = {
        item.text()
        for item in tab.graph_view.scene_obj.items()
        if isinstance(item, QGraphicsSimpleTextItem)
    }
    assert {"has_order", "else"} <= labels


def test_flow_chart_view_uses_mermaid_like_node_wrappers(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "shot", "type": "screenshot", "name": "截图", "params": {"name": "shot"}},
            {"uid": "sub", "type": "run_behavior_tree", "name": "子流程", "params": {"tree_path": "child.json"}},
            {"uid": "wait", "type": "wait", "name": "等待", "params": {"seconds": 1}},
            {"uid": "act", "type": "action", "name": "动作", "params": {"action": "click_template"}},
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    screenshot_wrapper = tab.graph_view.node_items["shot"].wrapper_item
    subroutine_wrapper = tab.graph_view.node_items["sub"].wrapper_item
    wait_wrapper = tab.graph_view.node_items["wait"].wrapper_item
    action_wrapper = tab.graph_view.node_items["act"].wrapper_item
    assert isinstance(screenshot_wrapper, QGraphicsRectItem)
    assert screenshot_wrapper.data(FLOW_NODE_SHAPE_ROLE) == "input"
    assert tab.graph_view.node_items["shot"].shape_marker_item is not None
    assert isinstance(subroutine_wrapper, QGraphicsRectItem)
    assert subroutine_wrapper.data(FLOW_NODE_SHAPE_ROLE) == "subroutine"
    assert tab.graph_view.node_items["sub"].shape_marker_item is not None
    assert isinstance(wait_wrapper, QGraphicsRectItem)
    assert wait_wrapper.data(FLOW_NODE_SHAPE_ROLE) == "rounded"
    assert tab.graph_view.node_items["wait"].shape_marker_item is not None
    assert isinstance(action_wrapper, QGraphicsRectItem)
    assert action_wrapper.data(FLOW_NODE_SHAPE_ROLE) == "rectangle"
    assert tab.graph_view.node_items["act"].shape_marker_item is None


def test_flow_chart_edge_label_prefers_explicit_edge_label(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "choice",
                "type": "flow_choice",
                "name": "是否继续",
                "branches": [{"condition": "branch_condition", "to": "next"}],
            },
            {"uid": "next", "type": "action", "name": "下一步", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "choice", "to": "next", "label": "edge label"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    labels = {
        item.text()
        for item in tab.graph_view.scene_obj.items()
        if isinstance(item, QGraphicsSimpleTextItem)
    }
    assert "edge label" in labels
    assert "branch_condition" not in labels


def test_flow_chart_edge_labels_can_be_defined_at_top_level(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeLabels": {
            "start->review": "等待遮罩关闭",
            "#1": {"note": "回到主流程"},
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "开始", "params": {"action": "click_template"}},
            {"uid": "review", "type": "wait", "name": "检查", "params": {"seconds": 1}},
            {"uid": "done", "type": "wait", "name": "结束", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "start", "to": "review"},
            {"from": "review", "to": "done"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    labels = {
        item.text()
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem)
    }
    assert "等待遮罩关闭" in labels
    assert "回到主流程" in labels


def test_flow_chart_edge_label_prefers_edge_value_over_top_level_label(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeLabels": {"start->end": "top level label"},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End"},
        ],
        "edges": [
            {"from": "start", "to": "end", "label": "edge label"},
        ],
    })

    edge_visual = flow_data.wrapper("start").edge_visual("end")
    assert edge_visual["label"] == "edge label"


def test_flow_chart_template_choice_edge_labels_use_branch_template_options(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "choice",
                "type": "flow_choice",
                "name": "是否还有可清理任务",
                "branches": [
                    {
                        "condition": "template_visible",
                        "template": "任务面板_便签领取奖励",
                        "to": "task-reward",
                    },
                    {
                        "condition": "template_visible",
                        "template": "小岛指南_阶段小结领取奖励",
                        "to": "stage-reward",
                    },
                    {"to": "none"},
                ],
            },
            {"uid": "task-reward", "type": "action", "name": "领取便签", "params": {"action": "click_template"}},
            {"uid": "stage-reward", "type": "action", "name": "领取阶段", "params": {"action": "click_template"}},
            {"uid": "none", "type": "wait", "name": "无任务", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "choice", "to": "task-reward"},
            {"from": "choice", "to": "stage-reward"},
            {"from": "choice", "to": "none"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    labels = {
        item.text()
        for item in tab.graph_view.scene_obj.items()
        if isinstance(item, QGraphicsSimpleTextItem)
    }
    assert "便签领取奖励" in labels
    assert "阶段小结领取奖励" in labels
    assert "else" in labels
    assert "template_visible" not in labels


def test_flow_chart_edge_style_and_color_are_data_driven(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "开始", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "结束", "params": {"seconds": 1}},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "虚线边",
                "style": "dashed",
                "color": "#f2994a",
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    edge_lines = [
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsPathItem)
    ]
    assert edge_lines
    assert edge_lines[0].pen().style() == Qt.DashLine
    assert edge_lines[0].pen().color() == QColor("#f2994a")


def test_flow_chart_edge_pen_supports_mermaid_css_width_and_dasharray(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyles": {
            "0": "stroke:#eb5757;stroke-width:5px;stroke-dasharray:5 3",
        },
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end"}],
    }

    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data)
    edge_visual = flow_data.wrapper("start").edge_visual("end")
    assert edge_visual["color"] == "#eb5757"
    assert edge_visual["stroke-width"] == "5px"
    assert edge_visual["stroke-dasharray"] == "5 3"

    tab.set_flow_data(flow_data)

    edge_line = next(item for item in tab.graph_view.edge_items if isinstance(item, QGraphicsPathItem))
    assert edge_line.pen().color() == QColor("#eb5757")
    assert edge_line.pen().widthF() == 5
    assert edge_line.pen().style() == Qt.DashLine


def test_flow_chart_edge_note_can_render_as_line_annotation(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "开始", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "结束", "params": {"seconds": 1}},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "visual": {
                    "note": "等待登录遮罩关闭",
                    "labelColor": "#f2c94c",
                    "labelBackground": "#1b2a35",
                    "labelBorderColor": "#56ccf2",
                    "labelPosition": "end",
                    "labelOffset": {"x": 12, "y": -10},
                },
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    label_items = [
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "等待登录遮罩关闭"
    ]
    background_items = [
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsRectItem) and item.brush().color() == QColor("#1b2a35")
    ]
    assert label_items
    assert label_items[0].brush().color() == QColor("#f2c94c")
    assert background_items
    assert background_items[0].pen().color() == QColor("#56ccf2")


def test_flow_chart_edge_long_annotation_wraps_and_keeps_full_tooltip(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    label = "等待登录遮罩关闭后再继续执行后续流程，否则不要假成功"
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "开始", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "结束", "params": {"seconds": 1}},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "visual": {
                    "note": label,
                    "labelLineChars": 9,
                    "labelMaxLines": 3,
                },
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    label_items = [
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.toolTip() == label
    ]
    assert label_items
    assert "\n" in label_items[0].text()
    assert "等待登录遮罩关闭" in label_items[0].text()


def test_flow_chart_edge_label_supports_mermaid_like_markdown_strings(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "**成功**\n_继续_",
                "visual": {"markdownLabel": True, "labelColor": "#f2c94c"},
            },
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    label_text = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsTextItem)
    )
    html = label_text.toHtml()
    assert "font-weight:700" in html
    assert "font-style:italic" in html
    assert label_text.toPlainText() == "成功\n继续"
    assert label_text.defaultTextColor() == QColor("#f2c94c")


def test_flow_chart_markdown_edge_label_recolors_with_runtime_status(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "**成功**",
                "visual": {"markdownLabel": True, "labelColor": "#f2c94c"},
            },
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    label_text = next(item for item in tab.graph_view.edge_items if isinstance(item, QGraphicsTextItem))
    label_background = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsRectItem) and item.toolTip() == "**成功**"
    )
    base_text_color = label_text.defaultTextColor()
    base_border_color = label_background.pen().color()

    tab.graph_view.set_edge_statuses({"start": "success", "end": "running"})

    assert label_text.defaultTextColor() == QColor("#4aa3ff")
    assert label_background.pen().color() == QColor("#4aa3ff")

    tab.graph_view.clear_edge_statuses()

    assert label_text.defaultTextColor() == base_text_color
    assert label_background.pen().color() == base_border_color


def test_flow_chart_edge_tooltip_is_shared_by_line_marker_and_label(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tooltip = "完整说明：等待登录遮罩关闭，失败时不要继续往下跑。"
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "开始", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "结束", "params": {"seconds": 1}},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "等待遮罩",
                "visual": {
                    "tooltip": tooltip,
                    "head": "circle",
                    "labelBackground": "#1b2a35",
                },
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    edge_line = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsPathItem) and not item.data(FLOW_EDGE_MARKER_ROLE)
    )
    marker = next(
        item
        for item in tab.graph_view.edge_items
        if item.data(FLOW_EDGE_MARKER_ROLE) == "circle"
    )
    label_text = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "等待遮罩"
    )
    label_background = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsRectItem) and item.brush().color() == QColor("#1b2a35")
    )
    assert edge_line.toolTip() == tooltip
    assert marker.toolTip() == tooltip
    assert label_text.toolTip() == tooltip
    assert label_background.toolTip() == tooltip


def test_flow_chart_edge_visual_exposes_label_style_data(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "comment": "retry branch",
                "style": "labelColor:#ffffff;labelBackground:#333333;labelOffsetX:8;labelOffsetY:-4",
            }
        ],
    })

    edge_visual = flow_data.wrapper("start").edge_visual("end")

    assert edge_visual["label"] == "retry branch"
    assert edge_visual["labelColor"] == "#ffffff"
    assert edge_visual["labelBackground"] == "#333333"
    assert edge_visual["labelOffsetX"] == "8"
    assert edge_visual["labelOffsetY"] == "-4"


def test_flow_chart_edge_visual_exposes_label_side_data(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "guard",
                "visual": {"labelPlacement": "above", "labelGap": 22},
            }
        ],
    })

    edge_visual = flow_data.wrapper("start").edge_visual("end")

    assert edge_visual["labelSide"] == "above"
    assert edge_visual["labelDistanceFromLine"] == 22


def test_flow_chart_edge_visual_exposes_markdown_label_style(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeLabels": {"start->end": "**成功**\n_继续_"},
        "linkStyles": {"0": "markdownLabel:true;labelColor:#ffffff"},
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end"}],
    })

    edge_visual = flow_data.wrapper("start").edge_visual("end")

    assert edge_visual["label"] == "**成功**\n_继续_"
    assert edge_visual["markdownLabel"] == "true"
    assert edge_visual["labelColor"] == "#ffffff"


def test_flow_chart_edge_annotation_object_carries_label_style(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeAnnotations": {
            "start->end": {
                "label": "等待遮罩",
                "labelColor": "#f2c94c",
                "labelBackground": "#1b2a35",
                "labelBorderColor": "#56ccf2",
                "labelPosition": "end",
                "tooltip": "完整说明",
                "visual": {"labelOffsetX": 10},
            },
        },
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end"}],
    }

    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data)
    edge_visual = flow_data.wrapper("start").edge_visual("end")

    assert edge_visual["label"] == "等待遮罩"
    assert edge_visual["labelColor"] == "#f2c94c"
    assert edge_visual["labelBackground"] == "#1b2a35"
    assert edge_visual["labelBorderColor"] == "#56ccf2"
    assert edge_visual["labelPosition"] == "end"
    assert edge_visual["labelOffsetX"] == 10

    tab.set_flow_data(flow_data)
    label_item = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "等待遮罩"
    )
    background = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsRectItem) and item.toolTip() == "完整说明"
    )
    assert label_item.brush().color() == QColor("#f2c94c")
    assert label_item.toolTip() == "完整说明"
    assert background.brush().color() == QColor("#1b2a35")
    assert background.pen().color() == QColor("#56ccf2")


def test_flow_chart_edge_label_position_accepts_ratio_aliases(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeAnnotations": {
            "start->end": {
                "label": "quarter",
                "labelPercent": 25,
            },
        },
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end"}],
    })

    edge_visual = flow_data.wrapper("start").edge_visual("end")

    assert edge_visual["labelPosition"] == 25
    assert FlowChartView.edge_label_position(edge_visual) == 0.25
    assert FlowChartView.edge_label_position({"labelAtPercent": "75%"}) == 0.75
    assert FlowChartView.edge_label_position({"labelRatio": 0.3}) == 0.3
    assert FlowChartView.edge_label_position({"labelPosition": "near-target"}) == 0.75


def test_flow_chart_edge_label_ratio_controls_rendered_position(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "quarter",
                "visual": {"labelPosition": "25%"},
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    path_item = tab.graph_view.edge_line_items[("start", "end")]
    expected = path_item.path().pointAtPercent(0.25)
    label_item = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "quarter"
    )
    actual = label_item.sceneBoundingRect().center()

    assert abs(actual.x() - expected.x()) < 3
    assert abs(actual.y() - expected.y()) < 3


def test_flow_chart_edge_label_side_offsets_from_line(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"direction": "TD"},
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "above",
                "visual": {"labelPosition": "middle", "labelSide": "above", "labelDistanceFromLine": 24},
            }
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    path_item = tab.graph_view.edge_line_items[("start", "end")]
    center_on_line = path_item.path().pointAtPercent(0.5)
    label_item = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "above"
    )
    actual = label_item.sceneBoundingRect().center()

    assert actual.x() > center_on_line.x() + 18
    assert abs(actual.y() - center_on_line.y()) < 3


def test_flow_chart_edge_rank_span_is_data_driven(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "far", "type": "wait", "name": "Far"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "far",
                "visual": {"rankSpan": 4},
            }
        ],
    })

    wrapper = flow_data.wrapper("start")

    assert wrapper.edge_minlen("far") == 4
    assert wrapper.edge_visual("far")["minlen"] == 4


def test_flow_chart_edge_markers_are_data_driven(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "review",
                "visual": {"head": "circle", "tail": "cross"},
            },
            {
                "from": "review",
                "to": "done",
                "arrowType": "both",
            },
        ],
    })

    start_visual = flow_data.wrapper("start").edge_visual("review")
    review_visual = flow_data.wrapper("review").edge_visual("done")

    assert start_visual["head"] == "circle"
    assert start_visual["tail"] == "cross"
    assert review_visual["head"] == "arrow"
    assert review_visual["tail"] == "arrow"


def test_flow_chart_edge_visual_supports_class_defs(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeClassDefs": {
            "danger": "stroke:#eb5757;lineStyle:dashed;head:cross;tail:circle;rankSpan:3",
            "loop": {
                "lineColor": "#f2c94c",
                "style": "thick",
                "arrowType": "both",
            },
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "review",
                "class": "danger",
                "visual": {"head": "arrow"},
            },
            {
                "from": "review",
                "to": "done",
                "classes": ["loop"],
            },
        ],
    })

    danger = flow_data.wrapper("start").edge_visual("review")
    loop = flow_data.wrapper("review").edge_visual("done")

    assert danger["style"] == "dashed"
    assert danger["color"] == "#eb5757"
    assert danger["head"] == "arrow"
    assert danger["tail"] == "circle"
    assert danger["minlen"] == 3
    assert loop["style"] == "thick"
    assert loop["color"] == "#f2c94c"
    assert loop["head"] == "arrow"
    assert loop["tail"] == "arrow"


def test_flow_chart_edge_visual_supports_top_level_class_assignments(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeClassDefs": {
            "danger": "stroke:#eb5757;lineStyle:dashed;head:cross",
            "loop": "stroke:#f2c94c;arrowType:both",
            "audit": "stroke:#56ccf2;lineStyle:dotted;tail:circle",
        },
        "edgeClassAssignments": {
            "start->review": "danger",
            "loop": ["review->done"],
            "#2": "audit",
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
            {"uid": "audit", "type": "wait", "name": "Audit"},
        ],
        "edges": [
            {"from": "start", "to": "review"},
            {"from": "review", "to": "done"},
            {"from": "done", "to": "audit"},
        ],
    })

    danger = flow_data.wrapper("start").edge_visual("review")
    loop = flow_data.wrapper("review").edge_visual("done")
    audit = flow_data.wrapper("done").edge_visual("audit")

    assert danger["style"] == "dashed"
    assert danger["color"] == "#eb5757"
    assert danger["head"] == "cross"
    assert loop["color"] == "#f2c94c"
    assert loop["head"] == "arrow"
    assert loop["tail"] == "arrow"
    assert audit["style"] == "dotted"
    assert audit["color"] == "#56ccf2"
    assert audit["tail"] == "circle"


def test_flow_chart_edge_visual_supports_mermaid_like_edge_ids(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyles": {
            "edge:review-edge": "stroke:#eb5757;lineStyle:dashed;labelColor:#ffffff",
            "audit-edge": {"lineColor": "#56ccf2", "tail": "circle"},
        },
        "edgeClassDefs": {
            "critical": "head:cross;rankSpan:3",
            "audit": "lineStyle:dotted",
        },
        "edgeClassAssignments": {
            "review-edge": "critical",
            "audit": ["#audit-edge"],
        },
        "edgeLabels": {
            "review-edge": "需要复核",
            "link:audit-edge": {"annotation": "审计记录"},
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
        ],
        "edges": [
            {"uid": "review-edge", "from": "start", "to": "review"},
            {"id": "audit-edge", "from": "review", "to": "done"},
        ],
    })

    review = flow_data.wrapper("start").edge_visual("review")
    audit = flow_data.wrapper("review").edge_visual("done")

    assert review["label"] == "需要复核"
    assert review["style"] == "dashed"
    assert review["color"] == "#eb5757"
    assert review["head"] == "cross"
    assert review["minlen"] == 3
    assert review["labelColor"] == "#ffffff"
    assert audit["label"] == "审计记录"
    assert audit["style"] == "dotted"
    assert audit["color"] == "#56ccf2"
    assert audit["tail"] == "circle"


def test_flow_chart_edge_visual_supports_mermaid_like_edge_animation(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyles": {
            "edge:animated-edge": "animation:fast;stroke:#eb5757",
        },
        "edgeClassDefs": {
            "slow": {"animate": True, "animationSpeed": "slow"},
        },
        "edgeClassAssignments": {
            "slow": ["review->done"],
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
        ],
        "edges": [
            {"uid": "animated-edge", "from": "start", "to": "review"},
            {"from": "review", "to": "done"},
        ],
    })

    animated = flow_data.wrapper("start").edge_visual("review")
    slow = flow_data.wrapper("review").edge_visual("done")

    assert animated["animate"] is True
    assert animated["animationSpeed"] == "fast"
    assert animated["color"] == "#eb5757"
    assert slow["animate"] is True
    assert slow["animationSpeed"] == "slow"


def test_flow_chart_edge_visual_inherits_default_styles_before_class_and_edge_overrides(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "edgeClassDefs": {
            "default": "stroke:#667788;lineStyle:dotted;head:circle;tail:cross;minlen:2",
            "fast": "lineStyle:thick;head:arrow;rankSpan:3",
        },
        "edgeDefaults": {
            "lineColor": "#778899",
            "tail": "circle",
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
            {"uid": "audit", "type": "wait", "name": "Audit"},
        ],
        "edges": [
            {"from": "start", "to": "review"},
            {"from": "review", "to": "done", "class": "fast"},
            {
                "from": "done",
                "to": "audit",
                "class": "fast",
                "visual": {"lineColor": "#eb5757", "head": "none", "minlen": 1},
            },
        ],
    })

    default_edge = flow_data.wrapper("start").edge_visual("review")
    fast_edge = flow_data.wrapper("review").edge_visual("done")
    override_edge = flow_data.wrapper("done").edge_visual("audit")

    assert default_edge["style"] == "dotted"
    assert default_edge["color"] == "#778899"
    assert default_edge["head"] == "circle"
    assert default_edge["tail"] == "circle"
    assert default_edge["minlen"] == 2
    assert fast_edge["style"] == "thick"
    assert fast_edge["color"] == "#778899"
    assert fast_edge["head"] == "arrow"
    assert fast_edge["tail"] == "circle"
    assert fast_edge["minlen"] == 3
    assert override_edge["style"] == "thick"
    assert override_edge["color"] == "#eb5757"
    assert override_edge["head"] == "none"
    assert override_edge["tail"] == "circle"
    assert override_edge["minlen"] == 1


def test_flow_chart_edge_visual_supports_mermaid_link_styles_by_index(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyles": {
            "0": "stroke:#ff0000;lineStyle:dashed;labelColor:#ffffff;head:circle;rankSpan:2",
            "1": {
                "lineColor": "#00ff00",
                "style": "dotted",
                "tail": "cross",
                "labelBackground": "#222222",
            },
        },
        "edgeClassDefs": {
            "fast": "stroke:#0000ff;lineStyle:thick;head:arrow;rankSpan:4",
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
        ],
        "edges": [
            {"from": "start", "to": "review"},
            {"from": "review", "to": "done", "class": "fast", "visual": {"lineColor": "#eb5757"}},
        ],
    })

    first = flow_data.wrapper("start").edge_visual("review")
    second = flow_data.wrapper("review").edge_visual("done")

    assert first["style"] == "dashed"
    assert first["color"] == "#ff0000"
    assert first["head"] == "circle"
    assert first["minlen"] == 2
    assert first["labelColor"] == "#ffffff"
    assert second["style"] == "thick"
    assert second["color"] == "#eb5757"
    assert second["head"] == "arrow"
    assert second["tail"] == "cross"
    assert second["minlen"] == 4
    assert second["labelBackground"] == "#222222"


def test_flow_chart_edge_visual_supports_link_style_list_syntax(tmp_path):
    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyle": [
            "stroke:#111111;lineStyle:dotted",
            "stroke:#222222;head:none",
        ],
        "nodes": [
            {"uid": "a", "type": "action", "name": "A"},
            {"uid": "b", "type": "action", "name": "B"},
            {"uid": "c", "type": "action", "name": "C"},
        ],
        "edges": [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c"},
        ],
    })

    first = flow_data.wrapper("a").edge_visual("b")
    second = flow_data.wrapper("b").edge_visual("c")

    assert first["style"] == "dotted"
    assert first["color"] == "#111111"
    assert second["color"] == "#222222"
    assert second["head"] == "none"


def test_flow_chart_edge_visual_supports_data_driven_curve_styles(tmp_path):
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "linkStyles": {"0": "curve:straight"},
        "nodes": [
            {"uid": "a", "type": "action", "name": "A"},
            {"uid": "b", "type": "action", "name": "B"},
            {"uid": "c", "type": "action", "name": "C"},
        ],
        "edges": [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c", "visual": {"curve": "step"}},
        ],
    }

    flow_data = FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data)

    assert flow_data.wrapper("a").edge_visual("b")["curve"] == "straight"
    assert flow_data.wrapper("b").edge_visual("c")["curve"] == "step"


def test_flow_chart_view_draws_edge_markers(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "review", "type": "wait", "name": "Review"},
            {"uid": "done", "type": "wait", "name": "Done"},
            {"uid": "plain", "type": "wait", "name": "Plain"},
        ],
        "edges": [
            {
                "from": "start",
                "to": "review",
                "visual": {"head": "circle", "tail": "cross"},
            },
            {
                "from": "review",
                "to": "done",
                "arrowType": "both",
            },
            {
                "from": "done",
                "to": "plain",
                "head": "none",
            },
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    markers = [
        item.data(FLOW_EDGE_MARKER_ROLE)
        for item in tab.graph_view.edge_items
        if item.data(FLOW_EDGE_MARKER_ROLE)
    ]
    assert markers.count("circle") == 1
    assert markers.count("cross") == 1
    assert markers.count("arrow") == 2


def test_flow_chart_view_animates_data_driven_edges(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {
                "uid": "fast-edge",
                "from": "start",
                "to": "end",
                "visual": {"animate": True, "animationSpeed": "fast"},
            },
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    animated_line = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsPathItem) and item.data(FLOW_EDGE_ANIMATION_ROLE) == "fast"
    )
    first_offset = animated_line.pen().dashOffset()

    tab.graph_view.tick_edge_animation()

    assert tab.graph_view.animation_timer.isActive()
    assert animated_line.pen().style() == Qt.CustomDashLine
    assert animated_line.pen().dashOffset() != first_offset


def test_flow_chart_view_highlights_adjacent_edges_for_selected_node(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "middle", "type": "action", "name": "Middle", "params": {"action": "click_template"}},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {"from": "start", "to": "middle"},
            {"from": "middle", "to": "end"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")
    incoming = tab.graph_view.edge_line_items[("start", "middle")]
    outgoing = tab.graph_view.edge_line_items[("middle", "end")]
    incoming_base_style = incoming.pen().style()
    incoming_base_color = incoming.pen().color()

    tab.graph_view.set_selected_uid("middle")

    assert incoming.pen().style() == Qt.CustomDashLine
    assert outgoing.pen().style() == Qt.CustomDashLine
    assert incoming.pen().color() == QColor("#4aa3ff")
    assert outgoing.pen().color() == QColor("#4aa3ff")
    assert incoming.data(FLOW_EDGE_ANIMATION_ROLE) == "fast"
    first_offset = incoming.pen().dashOffset()

    tab.graph_view.tick_edge_animation()

    assert incoming.pen().dashOffset() != first_offset

    tab.graph_view.set_selected_uid("")

    assert incoming.pen().style() == incoming_base_style
    assert incoming.pen().color() == incoming_base_color
    assert not incoming.data(FLOW_EDGE_ANIMATION_ROLE)


def test_flow_chart_edges_use_horizontal_anchors_for_lr_layout(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"direction": "LR"},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end", "visual": {"animate": True}}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start_item = tab.graph_view.node_items["start"]
    end_item = tab.graph_view.node_items["end"]
    edge_path = next(item.path() for item in tab.graph_view.edge_items if isinstance(item, QGraphicsPathItem))
    first = edge_path.elementAt(0)
    last = edge_path.elementAt(edge_path.elementCount() - 1)

    assert end_item.pos().x() > start_item.pos().x()
    assert first.x == start_item.pos().x() + FLOW_NODE_WIDTH
    assert first.y == start_item.pos().y() + FLOW_NODE_HEIGHT / 2
    assert last.x == end_item.pos().x()
    assert last.y == end_item.pos().y() + FLOW_NODE_HEIGHT / 2


def test_flow_chart_edges_keep_vertical_anchors_for_td_layout(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"direction": "TD"},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end", "visual": {"animate": True}}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start_item = tab.graph_view.node_items["start"]
    end_item = tab.graph_view.node_items["end"]
    edge_path = next(item.path() for item in tab.graph_view.edge_items if isinstance(item, QGraphicsPathItem))
    first = edge_path.elementAt(0)
    last = edge_path.elementAt(edge_path.elementCount() - 1)

    assert end_item.pos().y() > start_item.pos().y()
    assert first.x == start_item.pos().x() + FLOW_NODE_WIDTH / 2
    assert first.y == start_item.pos().y() + FLOW_NODE_HEIGHT
    assert last.x == end_item.pos().x() + FLOW_NODE_WIDTH / 2
    assert last.y == end_item.pos().y()


def test_flow_chart_edges_render_mermaid_like_curve_styles(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"mode": "manual"},
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "position": {"x": 40, "y": 80}},
            {"uid": "middle", "type": "action", "name": "Middle", "position": {"x": 360, "y": 80}},
            {"uid": "end", "type": "wait", "name": "End", "position": {"x": 680, "y": 180}},
        ],
        "edges": [
            {"from": "start", "to": "middle", "style": "curve:straight"},
            {"from": "middle", "to": "end", "visual": {"curve": "step"}},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    paths = [item.path() for item in tab.graph_view.edge_items if isinstance(item, QGraphicsPathItem)]
    assert len(paths) == 2
    straight_path, step_path = paths
    assert straight_path.elementCount() == 2
    assert step_path.elementCount() == 4
    first_step_corner = step_path.elementAt(1)
    second_step_corner = step_path.elementAt(2)
    assert first_step_corner.x == second_step_corner.x


def test_flow_chart_node_visual_shape_overrides_default_wrapper(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "prepare",
                "type": "action",
                "name": "准备",
                "shape": "hexagon",
                "params": {"action": "click_template"},
            },
            {
                "uid": "terminal",
                "type": "action",
                "name": "结束",
                "visual": {"shape": "terminal"},
                "params": {"action": "click_template"},
            },
            {
                "uid": "circle",
                "type": "wait",
                "name": "圆形",
                "visual": {"shape": "circle"},
                "params": {"seconds": 1},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert isinstance(tab.graph_view.node_items["prepare"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["prepare"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "hexagon"
    assert tab.graph_view.node_items["prepare"].shape_marker_item is not None
    assert isinstance(tab.graph_view.node_items["terminal"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["terminal"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "stadium"
    assert tab.graph_view.node_items["terminal"].shape_marker_item is not None
    assert isinstance(tab.graph_view.node_items["circle"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["circle"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "circle"
    assert tab.graph_view.node_items["circle"].shape_marker_item is not None


def test_flow_chart_node_type_uses_semantic_default_wrappers(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
            {"uid": "db", "type": "database", "name": "DB"},
            {"uid": "doc", "type": "document", "name": "Doc"},
            {"uid": "manual", "type": "manual_input", "name": "Manual"},
            {"uid": "custom-end", "type": "end", "name": "Custom End", "visual": {"shape": "rect"}},
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert tab.graph_view.node_items["start"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "stadium"
    assert tab.graph_view.node_items["end"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "double-circle"
    assert tab.graph_view.node_items["db"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "database"
    assert tab.graph_view.node_items["doc"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "document"
    assert tab.graph_view.node_items["manual"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "manual-input"
    assert tab.graph_view.node_items["custom-end"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "rectangle"


def test_flow_chart_node_visual_shape_supports_common_mermaid_wrappers(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "db", "type": "action", "name": "DB", "visual": {"shape": "database"}},
            {"uid": "doc", "type": "action", "name": "Doc", "visual": {"shape": "doc"}},
            {"uid": "manual", "type": "action", "name": "Manual", "visual": {"shape": "manual-input"}},
            {"uid": "card", "type": "action", "name": "Card", "visual": {"shape": "notched-rectangle"}},
            {"uid": "cloud", "type": "action", "name": "Cloud", "visual": {"shape": "cloud"}},
            {"uid": "stop", "type": "wait", "name": "Stop", "visual": {"shape": "double-circle"}},
            {"uid": "asym", "type": "action", "name": "Asym", "visual": {"shape": "asym"}},
            {"uid": "trap", "type": "action", "name": "Trap", "visual": {"shape": "trap-b"}},
            {"uid": "tri", "type": "action", "name": "Tri", "visual": {"shape": "tri"}},
            {"uid": "hourglass", "type": "action", "name": "Hourglass", "visual": {"shape": "collate"}},
            {"uid": "bolt", "type": "action", "name": "Bolt", "visual": {"shape": "bolt"}},
            {"uid": "fork", "type": "action", "name": "Fork", "visual": {"shape": "fork"}},
            {"uid": "filled", "type": "action", "name": "Filled", "visual": {"shape": "f-circ"}},
            {"uid": "stacked", "type": "action", "name": "Stacked", "visual": {"shape": "st-rect"}},
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert isinstance(tab.graph_view.node_items["db"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["db"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "database"
    assert isinstance(tab.graph_view.node_items["doc"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["doc"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "document"
    assert isinstance(tab.graph_view.node_items["manual"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["manual"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "manual-input"
    assert isinstance(tab.graph_view.node_items["card"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["card"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "card"
    assert isinstance(tab.graph_view.node_items["cloud"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["cloud"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "cloud"
    assert isinstance(tab.graph_view.node_items["stop"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["stop"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "double-circle"
    assert isinstance(tab.graph_view.node_items["asym"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["asym"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "asymmetric"
    assert isinstance(tab.graph_view.node_items["trap"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["trap"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "trapezoid-bottom"
    assert isinstance(tab.graph_view.node_items["tri"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["tri"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "triangle"
    assert isinstance(tab.graph_view.node_items["hourglass"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["hourglass"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "hourglass"
    assert isinstance(tab.graph_view.node_items["bolt"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["bolt"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "bolt"
    assert isinstance(tab.graph_view.node_items["fork"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["fork"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "fork"
    assert isinstance(tab.graph_view.node_items["filled"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["filled"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "filled-circle"
    assert isinstance(tab.graph_view.node_items["stacked"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["stacked"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "stacked-rectangle"
    for uid in ("db", "doc", "manual", "card", "cloud", "stop", "asym", "trap", "tri", "hourglass", "bolt", "fork", "filled", "stacked"):
        assert tab.graph_view.node_items[uid].shape_marker_item is not None


def test_flow_chart_node_shapes_can_be_defined_at_flow_level(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodeShapes": {
            "choice": "diamond",
            "database": {"shape": "database"},
            "local-wins": "diamond",
        },
        "nodeWrappers": [
            {"nodes": ["document"], "wrapper": "doc"},
            {"node": "manual", "shape": "manual-input"},
        ],
        "nodes": [
            {"uid": "choice", "type": "action", "name": "Choice"},
            {"uid": "database", "type": "action", "name": "Database"},
            {"uid": "document", "type": "action", "name": "Document"},
            {"uid": "manual", "type": "action", "name": "Manual"},
            {"uid": "local-wins", "type": "action", "name": "Local Wins", "visual": {"shape": "terminal"}},
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert isinstance(tab.graph_view.node_items["choice"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["choice"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "decision"
    assert tab.graph_view.node_items["choice"].shape_marker_item is not None
    assert isinstance(tab.graph_view.node_items["database"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["database"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "database"
    assert isinstance(tab.graph_view.node_items["document"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["document"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "document"
    assert isinstance(tab.graph_view.node_items["manual"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["manual"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "manual-input"
    assert isinstance(tab.graph_view.node_items["local-wins"].wrapper_item, QGraphicsRectItem)
    assert tab.graph_view.node_items["local-wins"].wrapper_item.data(FLOW_NODE_SHAPE_ROLE) == "stadium"


def test_flow_chart_node_style_is_data_driven(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "visual-style",
                "type": "action",
                "name": "Visual Style",
                "params": {"action": "click_template"},
                "visual": {
                    "fill": "#101820",
                    "stroke": "#f2aa4c",
                    "textColor": "#ffffff",
                    "detailColor": "#9ec5fe",
                    "accentColor": "#ff3366",
                },
            },
            {
                "uid": "css-style",
                "type": "wait",
                "name": "CSS Style",
                "params": {"seconds": 1},
                "style": "fill:#123456;stroke:#abcdef;color:#fedcba;accentColor:#44ff88",
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    visual_item = tab.graph_view.node_items["visual-style"]
    assert visual_item.wrapper_item.brush().color() == QColor("#101820")
    assert visual_item.wrapper_item.pen().color() == QColor("#f2aa4c")
    assert visual_item.title_item.brush().color() == QColor("#ffffff")
    assert visual_item.detail_item.brush().color() == QColor("#9ec5fe")
    assert visual_item.strip_item.brush().color() == QColor("#ff3366")

    css_item = tab.graph_view.node_items["css-style"]
    assert css_item.wrapper_item.brush().color() == QColor("#123456")
    assert css_item.wrapper_item.pen().color() == QColor("#abcdef")
    assert css_item.title_item.brush().color() == QColor("#fedcba")
    assert css_item.strip_item.brush().color() == QColor("#44ff88")


def test_flow_chart_node_tooltip_keeps_full_title_detail_and_notes(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    long_name = "这是一个很长的子流程节点标题用于验证卡片截断后仍能查看完整内容"
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "subflow",
                "type": "run_flow_chart",
                "name": long_name,
                "params": {"flow_path": "template_matching_level1_30_detail_flowchart.json"},
                "visual": {
                    "note": "用于验证 tooltip 保留完整说明",
                    "missing": "缺少真实生产流程模板",
                },
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    node_item = tab.graph_view.node_items["subflow"]

    assert node_item.title_item.text().endswith("...")
    tooltip = node_item.toolTip()
    assert long_name in tooltip
    assert "子流程图: template_matching_level1_30_detail_flowchart.json" in tooltip
    assert "用于验证 tooltip 保留完整说明" in tooltip
    assert "缺少真实生产流程模板" in tooltip
    assert node_item.title_item.toolTip() == tooltip
    assert node_item.detail_item.toolTip() == tooltip

    node_item.set_status("running")

    assert "status: running" in node_item.toolTip()
    assert node_item.status_dot.toolTip() == node_item.toolTip()


def test_flow_chart_missing_template_nodes_get_warning_marker(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    missing = "缺少真实生产流程模板"
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "missing-node",
                "type": "action",
                "name": "缺模板节点",
                "visual": {
                    "placeholder": True,
                    "missing": missing,
                },
                "params": {"action": "click_template"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    node_item = tab.graph_view.node_items["missing-node"]
    assert node_item.has_missing_marker is True
    assert len(node_item.warning_items) == 2
    assert any(isinstance(item, QGraphicsPolygonItem) for item in node_item.warning_items)
    assert any(isinstance(item, QGraphicsSimpleTextItem) and item.text() == "!" for item in node_item.warning_items)
    node_item.set_selected(False)
    assert node_item.wrapper_item.pen().style() == Qt.DashLine
    assert node_item.wrapper_item.pen().color() == QColor("#f2c94c")
    assert node_item.strip_item.brush().color() == QColor("#f2c94c")
    assert missing in node_item.warning_items[0].toolTip()


def test_flow_chart_node_note_can_render_as_visible_callout(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "hidden-note",
                "type": "action",
                "name": "Hidden Note",
                "note": "默认只进入 tooltip",
                "params": {"action": "click_template"},
            },
            {
                "uid": "visible-note",
                "type": "action",
                "name": "Visible Note",
                "note": "缺模板时先保留占位说明",
                "visual": {
                    "showNote": True,
                    "noteLineChars": 5,
                    "noteMaxLines": 2,
                    "noteColor": "#f2c94c",
                    "noteBackground": "#1b2a35",
                    "noteBorderColor": "#56ccf2",
                    "notePosition": "right",
                },
                "params": {"action": "click_template"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    hidden = tab.graph_view.node_items["hidden-note"]
    visible = tab.graph_view.node_items["visible-note"]
    assert hidden.note_items == []
    note_text = next(item for item in visible.note_items if isinstance(item, QGraphicsSimpleTextItem))
    note_background = next(item for item in visible.note_items if isinstance(item, QGraphicsRectItem))
    assert note_text.text() == "缺模板时先\n保留占位说..."
    assert note_text.brush().color() == QColor("#f2c94c")
    assert note_background.brush().color() == QColor("#1b2a35")
    assert note_background.pen().color() == QColor("#56ccf2")
    assert note_text.pos().x() > FLOW_NODE_WIDTH
    assert "缺模板时先保留占位说明" in note_text.toolTip()


def test_flow_chart_node_display_label_can_differ_from_task_name(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "internal-node-id",
                "type": "action",
                "name": "internal_automation_step",
                "visual": {
                    "label": "提交订单",
                    "note": "可视化标题和执行名分离",
                },
                "params": {"action": "click_template"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    node_item = tab.graph_view.node_items["internal-node-id"]
    assert node_item.title_item.text() == "提交订单"
    assert node_item.node.name == "internal_automation_step"
    tooltip = node_item.toolTip()
    assert "提交订单" in tooltip
    assert "name: internal_automation_step" in tooltip
    assert "uid: internal-node-id" in tooltip
    assert "可视化标题和执行名分离" in tooltip


def test_flow_chart_node_labels_and_notes_can_be_defined_at_top_level(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodeLabels": {
            "start": "关闭公告",
            "submit": {"title": "提交订单"},
        },
        "nodeNotes": {
            "start": "顶层备注进入 tooltip",
            "submit": {
                "note": "需要等订单按钮出现",
                "showNote": True,
                "noteLineChars": 4,
                "noteMaxLines": 2,
                "noteColor": "#f2c94c",
                "noteBackground": "#1b2a35",
                "noteBorderColor": "#56ccf2",
            },
        },
        "nodes": [
            {"uid": "start", "type": "action", "name": "internal_start", "params": {"action": "click_template"}},
            {"uid": "submit", "type": "action", "name": "internal_submit", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "start", "to": "submit"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    start = tab.graph_view.node_items["start"]
    submit = tab.graph_view.node_items["submit"]
    assert start.title_item.text() == "关闭公告"
    assert start.node.name == "internal_start"
    assert "顶层备注进入 tooltip" in start.toolTip()
    assert submit.title_item.text() == "提交订单"
    note_text = next(item for item in submit.note_items if isinstance(item, QGraphicsSimpleTextItem))
    note_background = next(item for item in submit.note_items if isinstance(item, QGraphicsRectItem))
    assert note_text.text() == "需要等订\n单按钮出..."
    assert note_text.brush().color() == QColor("#f2c94c")
    assert note_background.brush().color() == QColor("#1b2a35")
    assert note_background.pen().color() == QColor("#56ccf2")
    assert "需要等订单按钮出现" in submit.toolTip()


def test_flow_chart_node_labels_support_mermaid_like_multiline_wrapping(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "wrapped",
                "type": "action",
                "name": "wrapped_internal_step",
                "visual": {
                    "label": "关闭公告然后删除存档",
                    "wrapLabel": True,
                    "labelLineChars": 4,
                    "labelMaxLines": 2,
                    "labelMaxChars": 50,
                    "wrapDetail": True,
                    "detailLineChars": 6,
                    "detailMaxLines": 2,
                    "detailMaxChars": 50,
                },
                "params": {"action": "click_template_until_gone"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    node_item = tab.graph_view.node_items["wrapped"]
    assert node_item.title_item.text() == "关闭公告\n然后删除..."
    assert "\n" in node_item.detail_item.text()
    assert node_item.detail_item.pos().y() > 38
    assert "关闭公告然后删除存档" in node_item.toolTip()


def test_flow_chart_node_labels_support_mermaid_like_markdown_strings(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "markdown",
                "type": "action",
                "name": "markdown_internal_step",
                "visual": {
                    "label": "**提交订单**\n_等待确认_",
                    "markdownLabel": True,
                    "wrapLabel": True,
                    "labelMaxLines": 2,
                },
                "params": {"action": "click_template"},
            },
            {
                "uid": "plain",
                "type": "wait",
                "name": "Plain",
                "params": {"seconds": 1},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    markdown_item = tab.graph_view.node_items["markdown"]
    plain_item = tab.graph_view.node_items["plain"]
    assert isinstance(markdown_item.title_item, QGraphicsTextItem)
    title_html = markdown_item.title_item.toHtml()
    assert "font-weight:700" in title_html
    assert "font-style:italic" in title_html
    assert markdown_item.title_item.toPlainText() == "提交订单\n等待确认"
    assert isinstance(plain_item.title_item, QGraphicsSimpleTextItem)


def test_flow_chart_node_style_supports_mermaid_class_defs(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "danger": "fill:#4a1f24;stroke:#eb5757;color:#ffffff;accentColor:#ff6b6b",
            "muted": {
                "fill": "#20252b",
                "stroke": "#8a8a8a",
                "textColor": "#d0d4da",
            },
        },
        "nodes": [
            {
                "uid": "delete",
                "type": "action",
                "name": "Delete",
                "class": "danger",
                "params": {"action": "click_template"},
            },
            {
                "uid": "wait",
                "type": "wait",
                "name": "Wait",
                "visual": {"classes": ["muted"], "stroke": "#f2c94c"},
                "params": {"seconds": 1},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    delete_item = tab.graph_view.node_items["delete"]
    wait_item = tab.graph_view.node_items["wait"]
    assert delete_item.wrapper_item.brush().color() == QColor("#4a1f24")
    assert delete_item.wrapper_item.pen().color() == QColor("#eb5757")
    assert delete_item.title_item.brush().color() == QColor("#ffffff")
    assert delete_item.strip_item.brush().color() == QColor("#ff6b6b")
    assert wait_item.wrapper_item.brush().color() == QColor("#20252b")
    assert wait_item.wrapper_item.pen().color() == QColor("#f2c94c")
    assert wait_item.title_item.brush().color() == QColor("#d0d4da")


def test_flow_chart_nodes_can_render_data_driven_badges(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "blocked": "badge:P0;badgeColor:#1f2328;badgeBackground:#f2c94c;badgeBorderColor:#8a6d00",
        },
        "nodeBadges": {
            "optional": {
                "text": "optional",
                "color": "#ffffff",
                "background": "#2c1f3d",
                "borderColor": "#bb6bd9",
            },
        },
        "nodes": [
            {
                "uid": "blocked",
                "type": "action",
                "name": "Blocked",
                "class": "blocked",
                "params": {"action": "click_template"},
            },
            {
                "uid": "optional",
                "type": "wait",
                "name": "Optional",
                "params": {"seconds": 1},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    blocked = tab.graph_view.node_items["blocked"]
    optional = tab.graph_view.node_items["optional"]
    blocked_text = next(item for item in blocked.badge_items if isinstance(item, QGraphicsSimpleTextItem))
    blocked_background = next(item for item in blocked.badge_items if isinstance(item, QGraphicsRectItem))
    optional_text = next(item for item in optional.badge_items if isinstance(item, QGraphicsSimpleTextItem))
    optional_background = next(item for item in optional.badge_items if isinstance(item, QGraphicsRectItem))
    assert blocked_text.text() == "P0"
    assert blocked_text.brush().color() == QColor("#1f2328")
    assert blocked_background.brush().color() == QColor("#f2c94c")
    assert blocked_background.pen().color() == QColor("#8a6d00")
    assert blocked_text.toolTip() == blocked.toolTip()
    assert optional_text.text() == "optional"
    assert optional_background.brush().color() == QColor("#2c1f3d")
    assert optional_background.pen().color() == QColor("#bb6bd9")


def test_flow_chart_node_style_supports_mermaid_css_border_fields(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "warn": "fill:#222222;stroke:#f2c94c;stroke-width:4px;stroke-dasharray:5 3;color:#ffffff",
        },
        "nodes": [
            {
                "uid": "warn",
                "type": "action",
                "name": "Warn",
                "class": "warn",
                "params": {"action": "click_template"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    item = tab.graph_view.node_items["warn"]
    pen = item.wrapper_item.pen()
    assert item.wrapper_item.brush().color() == QColor("#222222")
    assert pen.color() == QColor("#f2c94c")
    assert pen.widthF() == 4
    assert pen.style() == Qt.DashLine
    assert item.title_item.brush().color() == QColor("#ffffff")


def test_flow_chart_node_style_supports_mermaid_like_node_style_assignments(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "default": "fill:#111111;stroke:#222222;color:#eeeeee",
            "warn": "fill:#222222;stroke:#f2c94c;color:#ffffff",
        },
        "nodeStyles": {
            "start": "fill:#102030;stroke:#56ccf2;stroke-width:3px;color:#dff6ff",
            "review": {"fill": "#3b2f1f", "stroke": "#f2994a", "textColor": "#fff4d6"},
        },
        "nodeStyleAssignments": [
            {
                "node": "done",
                "style": "fill:#20351f;stroke:#27ae60;color:#d8ffd8",
                "visual": {"accentColor": "#6fcf97"},
            },
        ],
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "review", "type": "action", "name": "Review", "class": "warn"},
            {"uid": "done", "type": "end", "name": "Done"},
            {
                "uid": "local",
                "type": "action",
                "name": "Local",
                "class": "warn",
                "visual": {"fill": "#4a1f24", "textColor": "#fedcba"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    start = tab.graph_view.node_items["start"]
    review = tab.graph_view.node_items["review"]
    done = tab.graph_view.node_items["done"]
    local = tab.graph_view.node_items["local"]
    assert start.wrapper_item.brush().color() == QColor("#102030")
    assert start.wrapper_item.pen().color() == QColor("#56ccf2")
    assert start.wrapper_item.pen().widthF() == 3
    assert start.title_item.brush().color() == QColor("#dff6ff")
    assert review.wrapper_item.brush().color() == QColor("#3b2f1f")
    assert review.wrapper_item.pen().color() == QColor("#f2994a")
    assert review.title_item.brush().color() == QColor("#fff4d6")
    assert done.wrapper_item.brush().color() == QColor("#20351f")
    assert done.wrapper_item.pen().color() == QColor("#27ae60")
    assert done.title_item.brush().color() == QColor("#d8ffd8")
    assert done.strip_item.brush().color() == QColor("#6fcf97")
    assert local.wrapper_item.brush().color() == QColor("#4a1f24")
    assert local.wrapper_item.pen().color() == QColor("#f2c94c")
    assert local.title_item.brush().color() == QColor("#fedcba")


def test_flow_chart_node_style_supports_top_level_class_assignments(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "danger": "fill:#4a1f24;stroke:#eb5757;color:#ffffff",
            "muted": "fill:#20252b;stroke:#8a8a8a;color:#d0d4da",
            "debug": "fill:#101820;stroke:#56ccf2;color:#f2c94c",
        },
        "nodeClassAssignments": {
            "delete": "danger",
            "muted": ["wait"],
        },
        "classAssignments": [
            "debug-node debug",
        ],
        "nodes": [
            {"uid": "delete", "type": "action", "name": "Delete", "params": {"action": "click_template"}},
            {"uid": "wait", "type": "wait", "name": "Wait", "params": {"seconds": 1}},
            {"uid": "debug-node", "type": "screenshot", "name": "Debug"},
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    delete_item = tab.graph_view.node_items["delete"]
    wait_item = tab.graph_view.node_items["wait"]
    debug_item = tab.graph_view.node_items["debug-node"]
    assert delete_item.wrapper_item.brush().color() == QColor("#4a1f24")
    assert delete_item.wrapper_item.pen().color() == QColor("#eb5757")
    assert wait_item.wrapper_item.brush().color() == QColor("#20252b")
    assert wait_item.title_item.brush().color() == QColor("#d0d4da")
    assert debug_item.wrapper_item.brush().color() == QColor("#101820")
    assert debug_item.wrapper_item.pen().color() == QColor("#56ccf2")
    assert debug_item.title_item.brush().color() == QColor("#f2c94c")


def test_flow_chart_node_style_inherits_default_styles_before_class_and_node_overrides(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "classDefs": {
            "default": "fill:#111111;stroke:#222222;color:#eeeeee;accentColor:#333333",
            "danger": "stroke:#eb5757;accentColor:#ff6b6b",
        },
        "nodeDefaults": {
            "fill": "#102030",
            "textColor": "#ffffff",
            "detailColor": "#9ec5fe",
        },
        "nodes": [
            {"uid": "plain", "type": "wait", "name": "Plain", "params": {"seconds": 1}},
            {"uid": "delete", "type": "action", "name": "Delete", "class": "danger"},
            {
                "uid": "override",
                "type": "action",
                "name": "Override",
                "class": "danger",
                "visual": {"fill": "#4a1f24", "textColor": "#fedcba"},
            },
        ],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    tab.graph_view.set_selected_uid("")

    plain_item = tab.graph_view.node_items["plain"]
    delete_item = tab.graph_view.node_items["delete"]
    override_item = tab.graph_view.node_items["override"]

    assert plain_item.wrapper_item.brush().color() == QColor("#102030")
    assert plain_item.wrapper_item.pen().color() == QColor("#222222")
    assert plain_item.title_item.brush().color() == QColor("#ffffff")
    assert plain_item.detail_item.brush().color() == QColor("#9ec5fe")
    assert plain_item.strip_item.brush().color() == QColor("#333333")
    assert delete_item.wrapper_item.brush().color() == QColor("#102030")
    assert delete_item.wrapper_item.pen().color() == QColor("#eb5757")
    assert delete_item.strip_item.brush().color() == QColor("#ff6b6b")
    assert override_item.wrapper_item.brush().color() == QColor("#4a1f24")
    assert override_item.wrapper_item.pen().color() == QColor("#eb5757")
    assert override_item.title_item.brush().color() == QColor("#fedcba")


def test_flow_chart_node_status_events_recolor_nodes_like_behavior_tree(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow-status",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "action", "name": "Start", "params": {"action": "click_template"}},
            {"uid": "end", "type": "wait", "name": "End", "params": {"seconds": 1}},
        ],
        "edges": [
            {
                "from": "start",
                "to": "end",
                "label": "next",
                "visual": {
                    "animate": True,
                    "tail": "circle",
                    "head": "arrow",
                    "labelColor": "#f2c94c",
                    "labelBorderColor": "#59636e",
                },
            },
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    tab.on_node_status(None, {
        "tree_uid": "flow-status",
        "node_uid": "start",
        "status": "running",
        "statuses": {"start": "running"},
    })

    start_item = tab.graph_view.node_items["start"]
    end_item = tab.graph_view.node_items["end"]
    edge_line = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsPathItem) and item.data(FLOW_EDGE_KEY_ROLE) == "start->end"
    )
    edge_label = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "next"
    )
    edge_label_background = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsRectItem) and item.toolTip() == "next"
    )
    arrow_marker = next(
        item
        for item in tab.graph_view.edge_items
        if item.data(FLOW_EDGE_MARKER_ROLE) == "arrow"
    )
    circle_marker = next(
        item
        for item in tab.graph_view.edge_items
        if item.data(FLOW_EDGE_MARKER_ROLE) == "circle"
    )
    base_edge_pen = edge_line.pen()
    base_label_color = edge_label.brush().color()
    base_label_border_color = edge_label_background.pen().color()
    base_arrow_color = arrow_marker.brush().color()
    base_circle_pen_color = circle_marker.pen().color()
    assert edge_line.data(FLOW_EDGE_ANIMATION_ROLE) == "slow"
    assert base_edge_pen.style() == Qt.CustomDashLine
    assert start_item.status == "running"
    assert start_item.wrapper_item.brush().color() == start_item.status_fill_color("running")
    assert start_item.wrapper_item.pen().color() == QColor("#4aa3ff")
    assert start_item.status_dot.brush().color() == start_item.status_color("running")
    assert edge_line.pen().color() == base_edge_pen.color()

    tab.on_node_status(None, {
        "tree_uid": "flow-status",
        "node_uid": "start",
        "status": "success",
        "statuses": {"start": "success", "end": "running"},
    })

    assert start_item.wrapper_item.brush().color() == start_item.status_fill_color("success")
    assert edge_line.pen().color() == QColor("#4aa3ff")
    assert edge_line.pen().widthF() > base_edge_pen.widthF()
    assert edge_label.brush().color() == QColor("#4aa3ff")
    assert edge_label_background.pen().color() == QColor("#4aa3ff")
    assert arrow_marker.brush().color() == QColor("#4aa3ff")
    assert circle_marker.pen().color() == QColor("#4aa3ff")

    tab.on_node_status(None, {
        "tree_uid": "flow-status",
        "node_uid": "end",
        "status": "running",
        "statuses": {"end": "running"},
    })

    assert start_item.status == ""
    assert start_item.wrapper_item.brush().color() == start_item.base_fill_color
    assert end_item.status == "running"
    assert end_item.wrapper_item.brush().color() == end_item.status_fill_color("running")
    assert edge_line.pen().color() == base_edge_pen.color()
    assert edge_line.pen().style() == Qt.CustomDashLine
    assert edge_line.data(FLOW_EDGE_ANIMATION_ROLE) == "slow"
    assert edge_label.brush().color() == base_label_color
    assert edge_label_background.pen().color() == base_label_border_color
    assert arrow_marker.brush().color() == base_arrow_color
    assert circle_marker.pen().color() == base_circle_pen_color


def test_flow_chart_replays_cached_subflow_status_after_opening_child_flow(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    parent = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "parent-flow",
        "name": "Parent",
        "nodes": [
            {
                "uid": "run-child",
                "type": "run_flow_chart",
                "name": "Run Child",
                "params": {"flow_path": "child.json"},
            },
        ],
        "edges": [],
    }
    child = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "child-flow",
        "name": "Child",
        "nodes": [
            {"uid": "child-start", "type": "action", "name": "Child Start", "params": {"action": "click_template"}},
            {"uid": "child-end", "type": "wait", "name": "Child End", "params": {"seconds": 1}},
        ],
        "edges": [{"from": "child-start", "to": "child-end"}],
    }
    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "parent.json"), parent))

    tab.on_node_status(None, {
        "tree_uid": "child-flow",
        "node_uid": "child-start",
        "status": "success",
        "statuses": {"child-start": "success", "child-end": "running"},
    })

    assert "child-start" not in tab.graph_view.node_items
    assert tab.node_statuses_by_flow_uid["child-flow"]["child-start"] == "success"

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "child.json"), child))

    child_start = tab.graph_view.node_items["child-start"]
    child_end = tab.graph_view.node_items["child-end"]
    assert child_start.status == "success"
    assert child_start.wrapper_item.brush().color() == child_start.status_fill_color("success")
    assert child_end.status == "running"
    assert child_end.wrapper_item.brush().color() == child_end.status_fill_color("running")


def test_flow_chart_replays_cached_subflow_status_by_path_after_opening_child_flow(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    child_path = tmp_path / "flows" / "child.json"
    child = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "child-flow",
        "name": "Child",
        "nodes": [
            {"uid": "child-start", "type": "action", "name": "Child Start", "params": {"action": "click_template"}},
            {"uid": "child-end", "type": "wait", "name": "Child End", "params": {"seconds": 1}},
        ],
        "edges": [{"from": "child-start", "to": "child-end"}],
    }

    tab.on_node_status(None, {
        "tree_uid": "stale-child-flow-uid",
        "tree_path": str(child_path),
        "node_uid": "child-start",
        "status": "success",
        "statuses": {"child-start": "success", "child-end": "running"},
    })
    tab.set_flow_data(FlowChartFlowData(str(child_path), child))

    child_start = tab.graph_view.node_items["child-start"]
    child_end = tab.graph_view.node_items["child-end"]
    assert child_start.status == "success"
    assert child_start.wrapper_item.brush().color() == child_start.status_fill_color("success")
    assert child_end.status == "running"
    assert child_end.wrapper_item.brush().color() == child_end.status_fill_color("running")


def test_flow_chart_replays_cached_subflow_status_from_relative_runtime_path(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    child_path = tmp_path / "flows" / "child.json"
    child = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "child-flow",
        "name": "Child",
        "nodes": [
            {"uid": "child-start", "type": "action", "name": "Child Start", "params": {"action": "click_template"}},
            {"uid": "child-end", "type": "wait", "name": "Child End", "params": {"seconds": 1}},
        ],
        "edges": [{"from": "child-start", "to": "child-end"}],
    }

    tab.on_node_status(None, {
        "tree_uid": "",
        "tree_path": "child.json",
        "node_uid": "child-start",
        "status": "success",
        "statuses": {"child-start": "success", "child-end": "running"},
    })
    tab.set_flow_data(FlowChartFlowData(str(child_path), child))

    child_start = tab.graph_view.node_items["child-start"]
    child_end = tab.graph_view.node_items["child-end"]
    assert child_start.status == "success"
    assert child_start.wrapper_item.brush().color() == child_start.status_fill_color("success")
    assert child_end.status == "running"
    assert child_end.wrapper_item.brush().color() == child_end.status_fill_color("running")


def test_behavior_tree_replays_cached_subtree_status_after_opening_child_tree(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = BehaviorTreeTab()
    parent = {
        "schemaVersion": 1,
        "uid": "parent-tree",
        "name": "Parent",
        "root": {
            "uid": "parent-root",
            "type": "sequence",
            "name": "Parent Root",
            "children": [
                {
                    "uid": "run-child",
                    "type": "subtree",
                    "name": "Run Child",
                    "params": {"tree_path": "child.json"},
                },
            ],
        },
    }
    child = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "Child",
        "root": {
            "uid": "child-root",
            "type": "sequence",
            "name": "Child Root",
            "children": [
                {
                    "uid": "child-action",
                    "type": "action",
                    "name": "Child Action",
                    "params": {"action": "click_template"},
                },
            ],
        },
    }
    tab.set_tree_data(str(tmp_path / "trees" / "parent.json"), parent)

    tab.on_node_status(None, {
        "tree_uid": "child-tree",
        "node_uid": "child-root",
        "status": "running",
        "statuses": {"child-root": "success", "child-action": "running"},
    })

    assert "child-root" not in tab.graph_view.node_items
    assert tab.node_statuses_by_tree_uid["child-tree"]["child-root"] == "success"

    tab.set_tree_data(str(tmp_path / "trees" / "child.json"), child)

    child_root = tab.graph_view.node_items["child-root"]
    child_action = tab.graph_view.node_items["child-action"]
    assert child_root.status == "success"
    assert child_root.brush().color() == child_root.fill_color("success")
    assert child_action.status == "running"
    assert child_action.brush().color() == child_action.fill_color("running")

    tab.on_node_status(None, {
        "tree_uid": "child-tree",
        "node_uid": "child-action",
        "status": "success",
        "statuses": {"child-root": "success", "child-action": "success"},
    })

    assert child_root.status == "success"
    assert child_action.status == "success"
    assert child_action.brush().color() == child_action.fill_color("success")


def test_behavior_tree_replays_cached_subtree_status_by_path_after_opening_child_tree(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = BehaviorTreeTab()
    child_path = tmp_path / "trees" / "child.json"
    child = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "Child",
        "root": {
            "uid": "child-root",
            "type": "sequence",
            "name": "Child Root",
            "children": [
                {
                    "uid": "child-action",
                    "type": "action",
                    "name": "Child Action",
                    "params": {"action": "click_template"},
                },
            ],
        },
    }

    tab.on_node_status(None, {
        "tree_uid": "stale-child-tree-uid",
        "tree_path": str(child_path),
        "node_uid": "child-root",
        "status": "success",
        "statuses": {"child-root": "success", "child-action": "running"},
    })
    tab.set_tree_data(str(child_path), child)

    child_root = tab.graph_view.node_items["child-root"]
    child_action = tab.graph_view.node_items["child-action"]
    assert child_root.status == "success"
    assert child_root.brush().color() == child_root.fill_color("success")
    assert child_action.status == "running"
    assert child_action.brush().color() == child_action.fill_color("running")


def test_behavior_tree_replays_cached_subtree_status_from_relative_runtime_path(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = BehaviorTreeTab()
    child_path = tmp_path / "trees" / "child.json"
    child = {
        "schemaVersion": 1,
        "uid": "child-tree",
        "name": "Child",
        "root": {
            "uid": "child-root",
            "type": "sequence",
            "name": "Child Root",
            "children": [
                {
                    "uid": "child-action",
                    "type": "action",
                    "name": "Child Action",
                    "params": {"action": "click_template"},
                },
            ],
        },
    }

    tab.on_node_status(None, {
        "tree_uid": "",
        "tree_path": "child.json",
        "node_uid": "child-root",
        "status": "success",
        "statuses": {"child-root": "success", "child-action": "running"},
    })
    tab.set_tree_data(str(child_path), child)

    child_root = tab.graph_view.node_items["child-root"]
    child_action = tab.graph_view.node_items["child-action"]
    assert child_root.status == "success"
    assert child_root.brush().color() == child_root.fill_color("success")
    assert child_action.status == "running"
    assert child_action.brush().color() == child_action.fill_color("running")


def test_flow_chart_view_draws_mermaid_like_groups_from_node_data(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "l1-start",
                "type": "screenshot",
                "name": "Level 1 Shot",
                "visual": {"level": 1},
            },
            {
                "uid": "l1-action",
                "type": "action",
                "name": "Level 1 Action",
                "params": {"action": "click_template"},
                "visual": {"level": 1},
            },
            {
                "uid": "cleanup",
                "type": "wait",
                "name": "Cleanup",
                "params": {"seconds": 1},
                "visual": {"group": "Cleanup"},
            },
        ],
        "edges": [
            {"from": "l1-start", "to": "l1-action"},
            {"from": "l1-action", "to": "cleanup"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group_items = tab.graph_view.group_items
    labels = {item.data(FLOW_GROUP_LABEL_ROLE) for item in group_items}
    assert labels == {"Level 1", "Cleanup"}

    level_group = next(item for item in group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Level 1")
    assert level_group.zValue() < tab.graph_view.node_items["l1-start"].wrapper_item.zValue()
    assert level_group.rect().contains(tab.graph_view.node_items["l1-start"].sceneBoundingRect())
    assert level_group.rect().contains(tab.graph_view.node_items["l1-action"].sceneBoundingRect())
    assert not level_group.rect().contains(tab.graph_view.node_items["cleanup"].sceneBoundingRect().center())


def test_flow_chart_view_draws_styled_groups_from_top_level_subgraphs(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "preflight",
                "title": "Preflight",
                "nodes": ["start", "login"],
                "style": "fill:#102030;stroke:#56ccf2;lineStyle:solid;labelColor:#ffffff;fillAlpha:0.5",
            },
        ],
        "nodes": [
            {
                "uid": "start",
                "type": "screenshot",
                "name": "Start",
                "visual": {"group": "Preflight"},
            },
            {
                "uid": "login",
                "type": "action",
                "name": "Login",
                "params": {"action": "click_template"},
                "visual": {"group": "Preflight"},
            },
            {
                "uid": "play",
                "type": "action",
                "name": "Play",
                "params": {"action": "click_template"},
                "visual": {"group": "Main"},
            },
        ],
        "edges": [
            {"from": "start", "to": "login"},
            {"from": "login", "to": "play"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group_items = tab.graph_view.group_items
    labels = {item.data(FLOW_GROUP_LABEL_ROLE) for item in group_items}
    assert labels == {"Preflight", "Main"}
    preflight = next(item for item in group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Preflight")
    style = preflight.data(FLOW_GROUP_STYLE_ROLE)
    assert style["fill"] == "#102030"
    assert style["stroke"] == "#56ccf2"
    assert preflight.brush().color().name() == "#102030"
    assert preflight.brush().color().alpha() == 127
    assert preflight.pen().color() == QColor("#56ccf2")
    assert preflight.pen().style() == Qt.SolidLine
    assert preflight.rect().contains(tab.graph_view.node_items["start"].sceneBoundingRect())
    assert preflight.rect().contains(tab.graph_view.node_items["login"].sceneBoundingRect())
    assert not preflight.rect().contains(tab.graph_view.node_items["play"].sceneBoundingRect().center())


def test_flow_chart_view_draws_nested_mermaid_like_subgraphs(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "level-group",
                "title": "Level 1-5",
                "style": "stroke:#f2c94c;fill:#221f12;fillAlpha:0.35",
                "subgraphs": [
                    {
                        "id": "orders",
                        "title": "订单",
                        "nodes": ["order-shot", "order-click"],
                        "style": "stroke:#56ccf2;fill:#102030;fillAlpha:0.45",
                    },
                    {
                        "id": "build",
                        "title": "建造",
                        "nodes": ["build-shot", "build-click"],
                        "style": "stroke:#eb5757;fill:#220000;fillAlpha:0.45",
                    },
                ],
            },
        ],
        "nodes": [
            {"uid": "order-shot", "type": "screenshot", "name": "Order Shot"},
            {"uid": "order-click", "type": "action", "name": "Order Click", "params": {"action": "click_template"}},
            {"uid": "build-shot", "type": "screenshot", "name": "Build Shot"},
            {"uid": "build-click", "type": "action", "name": "Build Click", "params": {"action": "click_template"}},
        ],
        "edges": [
            {"from": "order-shot", "to": "order-click"},
            {"from": "build-shot", "to": "build-click"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    groups = {item.data(FLOW_GROUP_LABEL_ROLE): item for item in tab.graph_view.group_items}
    assert set(groups) == {"Level 1-5", "订单", "建造"}
    parent = groups["Level 1-5"]
    orders = groups["订单"]
    build = groups["建造"]
    assert parent.rect().contains(orders.rect())
    assert parent.rect().contains(build.rect())
    assert parent.pen().color() == QColor("#f2c94c")
    assert orders.pen().color() == QColor("#56ccf2")
    assert build.pen().color() == QColor("#eb5757")
    assert parent.rect().contains(tab.graph_view.node_items["order-click"].sceneBoundingRect())
    assert parent.rect().contains(tab.graph_view.node_items["build-click"].sceneBoundingRect())


def test_flow_chart_nested_subgraph_children_dict_expands_to_parent_group(tmp_path):
    data = {
        "subgraphs": {
            "parent": {
                "title": "Parent",
                "children": {
                    "child-a": {"title": "A", "nodes": ["a1", "a2"]},
                    "child-b": {"title": "B", "nodes": ["b1"]},
                },
            }
        }
    }

    specs = FlowChartRenderModel.group_specs_from_value(data["subgraphs"], data)
    by_label = {label: set(nodes) for label, nodes, _style in specs}

    assert by_label["Parent"] == {"a1", "a2", "b1"}
    assert by_label["A"] == {"a1", "a2"}
    assert by_label["B"] == {"b1"}


def test_flow_chart_view_draws_visual_edges_from_subgraph_to_node(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "preflight",
                "title": "Preflight",
                "nodes": ["start", "login"],
            },
        ],
        "visualEdges": [
            {
                "from": "preflight",
                "to": "play",
                "label": "进入主流程",
                "style": "dashed",
                "labelPosition": "30%",
            },
        ],
        "nodes": [
            {"uid": "start", "type": "screenshot", "name": "Start"},
            {"uid": "login", "type": "action", "name": "Login", "params": {"action": "click_template"}},
            {"uid": "play", "type": "action", "name": "Play", "params": {"action": "click_template"}},
        ],
        "edges": [
            {"from": "start", "to": "login"},
            {"from": "login", "to": "play"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    visual_edge = tab.graph_view.edge_line_items[("preflight", "play")]
    preflight = tab.graph_view.group_items_by_key["preflight"]
    play = tab.graph_view.node_items["play"]
    expected_start, expected_end, _orientation = tab.graph_view.edge_anchor_points_for_rects(
        preflight.sceneBoundingRect(),
        play.sceneBoundingRect(),
    )
    label = next(
        item
        for item in tab.graph_view.edge_items
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == "进入主流程"
    )

    assert visual_edge.pen().style() == Qt.DashLine
    assert visual_edge.path().pointAtPercent(0) == expected_start
    assert visual_edge.path().pointAtPercent(1) == expected_end
    assert abs(label.sceneBoundingRect().center().x() - visual_edge.path().pointAtPercent(0.3).x()) < 3


def test_flow_chart_view_applies_local_subgraph_direction_without_external_edges(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"direction": "TD"},
        "subgraphs": [
            {
                "id": "local",
                "title": "Local LR",
                "nodes": ["a", "b", "c"],
                "direction": "LR",
            },
        ],
        "nodes": [
            {"uid": "a", "type": "start", "name": "A"},
            {"uid": "b", "type": "action", "name": "B", "params": {"action": "click_template"}},
            {"uid": "c", "type": "end", "name": "C"},
            {"uid": "outside", "type": "wait", "name": "Outside", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    a = tab.graph_view.node_items["a"].pos()
    b = tab.graph_view.node_items["b"].pos()
    c = tab.graph_view.node_items["c"].pos()
    assert a.x() < b.x() < c.x()
    assert a.y() == b.y() == c.y()


def test_flow_chart_view_keeps_parent_direction_when_subgraph_has_external_edges(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "layout": {"direction": "TD"},
        "subgraphs": [
            {
                "id": "local",
                "title": "Local LR",
                "nodes": ["a", "b"],
                "direction": "LR",
            },
        ],
        "nodes": [
            {"uid": "a", "type": "start", "name": "A"},
            {"uid": "b", "type": "action", "name": "B", "params": {"action": "click_template"}},
            {"uid": "outside", "type": "end", "name": "Outside"},
        ],
        "edges": [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "outside"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    a = tab.graph_view.node_items["a"].pos()
    b = tab.graph_view.node_items["b"].pos()
    outside = tab.graph_view.node_items["outside"].pos()
    assert a.y() < b.y() < outside.y()
    assert a.x() == b.x() == outside.x()


def test_flow_chart_view_parses_mermaid_like_visual_edge_strings(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [{"id": "sg", "label": "登录准备", "nodes": ["start"]}],
        "subgraphEdges": ["sg --> |继续| done"],
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "done", "type": "end", "name": "Done"},
        ],
        "edges": [{"from": "start", "to": "done"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert ("sg", "done") in tab.graph_view.edge_line_items
    assert any(
        isinstance(item, QGraphicsSimpleTextItem) and item.text() == "继续"
        for item in tab.graph_view.edge_items
    )


def test_flow_chart_group_label_supports_mermaid_like_markdown_strings(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "sg",
                "label": "**预处理**\n_登录_",
                "nodes": ["prepare", "login"],
                "visual": {"markdownLabel": True, "labelColor": "#f2c94c"},
            },
        ],
        "nodes": [
            {"uid": "prepare", "type": "start", "name": "Prepare"},
            {"uid": "login", "type": "action", "name": "Login", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "prepare", "to": "login"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "**预处理**\n_登录_")
    title = next(child for child in group.childItems() if isinstance(child, QGraphicsTextItem))
    html = title.toHtml()
    assert "font-weight:700" in html
    assert "font-style:italic" in html
    assert title.toPlainText() == "预处理\n登录"
    assert title.defaultTextColor() == QColor("#f2c94c")


def test_flow_chart_group_note_can_render_as_visible_callout(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "sg",
                "label": "预处理",
                "nodes": ["prepare", "login"],
                "note": "实机验证：短加载遮罩必须消失后再继续",
                "noteVisible": True,
                "noteLineChars": 8,
                "noteMaxLines": 2,
                "noteColor": "#f2c94c",
                "noteBackground": "#1b2a35",
                "noteBorderColor": "#56ccf2",
                "notePosition": "bottom",
            },
        ],
        "nodes": [
            {"uid": "prepare", "type": "start", "name": "Prepare"},
            {"uid": "login", "type": "action", "name": "Login", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "prepare", "to": "login"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "预处理")
    note_text = next(item for item in group.note_items if isinstance(item, QGraphicsSimpleTextItem))
    note_background = next(item for item in group.note_items if isinstance(item, QGraphicsRectItem))
    assert "\n" in note_text.text()
    assert note_text.text().endswith("...")
    assert "实机验证" in note_text.text()
    assert "遮罩必须" in note_text.text()
    assert note_text.brush().color() == QColor("#f2c94c")
    assert note_background.brush().color() == QColor("#1b2a35")
    assert note_background.pen().color() == QColor("#56ccf2")
    assert note_text.scenePos().y() > group.rect().bottom()
    assert "短加载遮罩必须消失" in note_text.toolTip()
    assert "短加载遮罩必须消失" in group.toolTip()


def test_flow_chart_group_note_stays_tooltip_only_by_default(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphs": [
            {
                "id": "sg",
                "label": "预处理",
                "nodes": ["prepare", "login"],
                "description": "这里只进入 tooltip",
            },
        ],
        "nodes": [
            {"uid": "prepare", "type": "start", "name": "Prepare"},
            {"uid": "login", "type": "action", "name": "Login", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "prepare", "to": "login"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "预处理")
    assert group.note_items == []
    assert "这里只进入 tooltip" in group.toolTip()


def test_flow_chart_diagram_note_can_render_as_visible_callout(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Level 1-30 自动化",
        "description": "实机验证仍被真实模板缺口阻塞",
        "diagramNoteVisible": True,
        "diagramNotePosition": "top-right",
        "diagramNoteStyle": {
            "noteColor": "#f2c94c",
            "noteBackground": "#1b2a35",
            "noteBorderColor": "#56ccf2",
            "noteLineChars": 12,
            "noteMaxLines": 3,
        },
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "done", "type": "end", "name": "Done"},
        ],
        "edges": [{"from": "start", "to": "done"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert len(tab.graph_view.diagram_note_items) == 1
    note = tab.graph_view.diagram_note_items[0]
    note_text = next(item for item in note.childItems() if isinstance(item, QGraphicsSimpleTextItem))
    assert note.brush().color() == QColor("#1b2a35")
    assert note.pen().color() == QColor("#56ccf2")
    assert note_text.brush().color() == QColor("#f2c94c")
    assert "Level 1-30" in note_text.text()
    assert "自动化" in note_text.text()
    assert "真实模板缺口" in note_text.toolTip()
    content_rect = tab.graph_view.scene_obj.itemsBoundingRect()
    assert note.sceneBoundingRect().right() <= content_rect.right()
    assert note.sceneBoundingRect().top() <= tab.graph_view.node_items["start"].sceneBoundingRect().top() + 20


def test_flow_chart_diagram_note_is_hidden_by_default(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "description": "默认只在右侧属性里展示",
        "nodes": [{"uid": "start", "type": "start", "name": "Start"}],
        "edges": [],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    assert tab.graph_view.diagram_note_items == []


def test_flow_chart_view_group_styles_support_class_defs(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "groupClassDefs": {
            "default": "fill:#101820;stroke:#333333;labelColor:#aaaaaa;fillAlpha:0.25",
            "critical": "stroke:#eb5757;lineStyle:solid;labelColor:#ffffff;fillAlpha:0.75",
        },
        "subgraphs": [
            {
                "title": "Critical",
                "nodes": ["start", "danger"],
                "class": "critical",
                "style": "fill:#220000",
            },
        ],
        "nodes": [
            {"uid": "start", "type": "screenshot", "name": "Start"},
            {"uid": "danger", "type": "action", "name": "Danger", "params": {"action": "click_template"}},
        ],
        "edges": [{"from": "start", "to": "danger"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Critical")
    style = group.data(FLOW_GROUP_STYLE_ROLE)
    assert style["fill"] == "#220000"
    assert style["stroke"] == "#eb5757"
    assert style["labelColor"] == "#ffffff"
    assert group.brush().color().name() == "#220000"
    assert group.brush().color().alpha() == 191
    assert group.pen().color() == QColor("#eb5757")
    assert group.pen().style() == Qt.SolidLine


def test_flow_chart_view_group_styles_support_top_level_class_assignments(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphClassDefs": {
            "critical": "fill:#220000;stroke:#eb5757;labelColor:#ffffff;fillAlpha:0.75",
            "debug": "fill:#101820;stroke:#56ccf2;labelColor:#f2c94c",
        },
        "subgraphClassAssignments": {
            "preflight": "critical",
            "debug": ["Debug Tools"],
        },
        "subgraphs": [
            {"id": "preflight", "title": "Preflight", "nodes": ["start", "login"]},
            {"id": "debug-tools", "title": "Debug Tools", "nodes": ["debug"]},
        ],
        "nodes": [
            {"uid": "start", "type": "screenshot", "name": "Start"},
            {"uid": "login", "type": "action", "name": "Login", "params": {"action": "click_template"}},
            {"uid": "debug", "type": "wait", "name": "Debug", "params": {"seconds": 1}},
        ],
        "edges": [
            {"from": "start", "to": "login"},
            {"from": "login", "to": "debug"},
        ],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    preflight = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Preflight")
    debug = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Debug Tools")
    assert preflight.brush().color().name() == "#220000"
    assert preflight.pen().color() == QColor("#eb5757")
    assert debug.brush().color().name() == "#101820"
    assert debug.pen().color() == QColor("#56ccf2")


def test_flow_chart_view_group_styles_support_mermaid_css_border_fields(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "subgraphClassDefs": {
            "debug": "fill:#101820;stroke:#f2c94c;stroke-width:3px;stroke-dasharray:4 2;labelColor:#ffffff",
        },
        "subgraphs": [
            {
                "title": "Debug",
                "nodes": ["start", "end"],
                "class": "debug",
            },
        ],
        "nodes": [
            {"uid": "start", "type": "screenshot", "name": "Start"},
            {"uid": "end", "type": "wait", "name": "End", "params": {"seconds": 1}},
        ],
        "edges": [{"from": "start", "to": "end"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))

    group = next(item for item in tab.graph_view.group_items if item.data(FLOW_GROUP_LABEL_ROLE) == "Debug")
    pen = group.pen()
    assert group.brush().color().name() == "#101820"
    assert pen.color() == QColor("#f2c94c")
    assert pen.widthF() == 3
    assert pen.style() == Qt.DashLine


def test_flow_chart_edge_click_keeps_edge_items_read_only(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.graph_view.resize(700, 300)
    tab.graph_view.show()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {
                "uid": "first",
                "type": "action",
                "name": "First",
                "position": {"x": 30, "y": 100},
                "params": {"action": "click_template"},
            },
            {
                "uid": "second",
                "type": "action",
                "name": "Second",
                "position": {"x": 330, "y": 100},
                "params": {"action": "click_template"},
            },
        ],
        "edges": [{"from": "first", "to": "second"}],
    }

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data))
    app().processEvents()

    edge_items = list(tab.graph_view.edge_items)
    assert len(edge_items) == 2

    QTest.mouseClick(
        tab.graph_view.viewport(),
        Qt.LeftButton,
        pos=tab.graph_view.mapFromScene(QPointF(145, 173)),
    )

    assert tab.graph_view.pan_start_pos is None
    assert tab.graph_view.edge_items == edge_items
    assert all(item.scene() is tab.graph_view.scene_obj for item in tab.graph_view.edge_items)


def test_flow_chart_canvas_pans_with_middle_or_right_button(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.graph_view.resize(320, 260)
    tab.graph_view.show()
    tab.graph_view.scene_obj.setSceneRect(0, 0, 1600, 1200)
    app().processEvents()

    start = QPoint(120, 120)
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


def test_flow_chart_canvas_left_drag_on_blank_area_pans_view(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    tab.graph_view.resize(320, 260)
    tab.graph_view.show()
    tab.graph_view.scene_obj.setSceneRect(0, 0, 1600, 1200)
    tab.graph_view.horizontalScrollBar().setValue(500)
    tab.graph_view.verticalScrollBar().setValue(420)
    app().processEvents()

    start = QPoint(120, 120)
    start_h = tab.graph_view.horizontalScrollBar().value()
    start_v = tab.graph_view.verticalScrollBar().value()

    QTest.mousePress(tab.graph_view.viewport(), Qt.LeftButton, pos=start)
    QTest.mouseMove(tab.graph_view.viewport(), pos=start + QPoint(40, 35))
    QTest.mouseRelease(tab.graph_view.viewport(), Qt.LeftButton, pos=start + QPoint(40, 35))

    assert tab.graph_view.horizontalScrollBar().value() != start_h
    assert tab.graph_view.verticalScrollBar().value() != start_v


def test_flow_chart_ctrl_wheel_zooms_view(tmp_path):
    class WheelEvent:
        def __init__(self):
            self.accepted = False

        def modifiers(self):
            return Qt.ControlModifier

        def angleDelta(self):
            return QPoint(0, 120)

        def accept(self):
            self.accepted = True

    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    event = WheelEvent()

    tab.graph_view.wheelEvent(event)

    assert event.accepted
    assert tab.graph_view.zoom > 1.0


def test_loading_flow_chart_resets_tiny_zoom_to_readable_scale(tmp_path):
    app()
    og.executor = SimpleNamespace(feature_set=None, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    tab = FlowChartTab()
    data = {
        "schemaVersion": 1,
        "visualFlowType": "flow_chart",
        "uid": "flow",
        "name": "Flow",
        "nodes": [
            {"uid": "start", "type": "start", "name": "Start"},
            {"uid": "end", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "start", "to": "end"}],
    }
    tab.graph_view.scale(0.35, 0.35)
    tab.graph_view.zoom = 0.35

    tab.set_flow_data(FlowChartFlowData(str(tmp_path / "flows" / "flow.json"), data), reset_view=True)

    assert tab.graph_view.zoom == 1.0
    assert abs(tab.graph_view.transform().m11() - 1.0) < 0.001
    assert tab.graph_view.node_items["start"].sceneBoundingRect().width() >= 200

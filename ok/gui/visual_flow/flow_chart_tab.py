import copy
import json
import os
import uuid

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QSplitter,
    QWidget,
)
from qfluentwidgets import BodyLabel, FluentIcon, MessageBox, ToolButton

from ok import og
from ok.feature.TemplateRef import template_choice_refs_from_names, visual_rule_template_names_from_samples
from ok.gui.Communicate import communicate
from ok.gui.visual_flow.flow_chart_view import FlowChartView
from ok.gui.visual_flow.flow_data import FlowChartFlowData
from ok.gui.visual_flow.node_editor_model import (
    VisualNodeParamEditorModel,
    flow_chart_param_specs_for_node,
)
from ok.gui.visual_flow.node_editor_widgets import (
    NodeTypeDropdown,
    flow_chart_node_type_specs,
)
from ok.gui.visual_flow.status_store import VisualFlowStatusStore
from ok.gui.visual_flow.template_preview import primary_template_name, template_preview_grid_pixmap
from ok.gui.visual_flow.visual_flow_editor_tab import VisualFlowEditorTab
from ok.gui.visual_flow.visual_flow_property_panel import localize_choice_items
from ok.gui.visual_flow.visual_flow_property_panel import vf_tr
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowInfoDialog
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowPropertyPanel
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART, VISUAL_FLOW_TYPE_KEY
from ok.util.file import workspace_path_candidates
from ok.util.logger import Logger


logger = Logger.get_logger(__name__)


class FlowChartTab(VisualFlowEditorTab):
    def __init__(self, embedded=False):
        self.embedded = embedded
        super().__init__()
        self.flow_data = None
        self.selected_uid = None
        self.updating_form = False
        self.updating_node_form = False
        self.node_param_widgets = {}
        self.status_store = VisualFlowStatusStore(self.status_path_key)
        self.node_statuses_by_flow_uid = self.status_store.by_uid
        self.node_statuses_by_flow_path = self.status_store.by_path

        self.init_status_labels()
        self.init_content()
        self.connect_signals()
        if self.embedded:
            self.configure_embedded_mode()
        else:
            self.reload_file_list()

    def init_status_labels(self):
        self.error_label = BodyLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.add_widget(self.error_label)

    def init_content(self):
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.file_list = QListWidget()
        self.graph_view = FlowChartView(self)
        self.property_panel = VisualFlowPropertyPanel(
            selected_node_type_kwargs=flow_chart_node_type_specs(),
            show_task_header=False,
        )
        self.tree_name_edit = self.property_panel.task_name_edit
        self.tree_description_edit = self.property_panel.task_description_edit
        self.tree_visible_check = self.property_panel.visible_in_task_list_check
        self.init_canvas_node_toolbar()
        self.node_name_edit = self.property_panel.node_name_edit
        self.node_enabled_check = self.property_panel.node_enabled_check
        self.node_type_combo = self.property_panel.node_type_combo
        self.node_comment_edit = self.property_panel.node_comment_edit
        self.node_param_form = self.property_panel.param_form
        self.node_param_layout = self.property_panel.param_form_layout
        self.node_param_label = self.property_panel.param_label
        self.template_preview_title = self.property_panel.template_preview_title
        self.template_preview_label = self.property_panel.template_preview_label
        self.node_detail_edit = self.property_panel.advanced_json_edit
        self.node_param_editor = VisualNodeParamEditorModel(
            self,
            self.param_choices,
            self.property_panel.add_param_row,
            self.property_panel.clear_param_rows,
            self.update_selected_node_from_form,
            self.on_param_choice_changed,
            "flow_param_name",
            flow_chart_param_specs_for_node,
            self.property_panel.set_params_visible,
        )

        self.splitter.addWidget(self.file_list)
        self.splitter.addWidget(self.graph_view)
        self.splitter.addWidget(self.property_panel)
        self.splitter.setSizes([220, 760, 360])
        self.add_widget(self.splitter, 1)
        QTimer.singleShot(0, self.position_canvas_node_toolbar)

    def configure_embedded_mode(self):
        self.file_list.hide()
        for widget in [
            self.new_button,
            self.copy_button,
            self.delete_button,
            self.save_button,
            self.refresh_button,
            self.run_button,
            self.stop_button,
            self.info_button,
        ]:
            widget.hide()
        self.splitter.setSizes([0, 780, 360])

    def init_canvas_node_toolbar(self):
        self.canvas_node_toolbar = QWidget(self.graph_view)
        self.canvas_node_toolbar.setObjectName("flowChartCanvasNodeToolbar")
        self.canvas_node_toolbar.setStyleSheet("""
            QWidget#flowChartCanvasNodeToolbar {
                background: rgba(32, 35, 39, 214);
                border: 1px solid #4a4f57;
                border-radius: 6px;
            }
        """)
        toolbar_layout = QHBoxLayout(self.canvas_node_toolbar)
        toolbar_layout.setContentsMargins(6, 6, 6, 6)
        toolbar_layout.setSpacing(6)
        self.new_node_type_combo = NodeTypeDropdown(vf_tr, **flow_chart_node_type_specs())
        self.new_node_type_combo.setFixedWidth(150)
        self.add_node_button = self.create_canvas_tool_button(FluentIcon.ADD, vf_tr("Add Node"))
        self.copy_node_button = self.create_canvas_tool_button(FluentIcon.COPY, vf_tr("Copy Node"))
        self.remove_node_button = self.create_canvas_tool_button(FluentIcon.REMOVE, vf_tr("Remove Node"))
        for widget in [
            self.new_node_type_combo,
            self.add_node_button,
            self.copy_node_button,
            self.remove_node_button,
        ]:
            toolbar_layout.addWidget(widget)
        self.canvas_node_toolbar.adjustSize()
        self.canvas_node_toolbar.raise_()
        self.graph_view.viewport().installEventFilter(self)
        self.graph_view.horizontalScrollBar().valueChanged.connect(self.position_canvas_node_toolbar)
        self.graph_view.verticalScrollBar().valueChanged.connect(self.position_canvas_node_toolbar)

    def create_canvas_tool_button(self, icon, tooltip):
        button = ToolButton(icon, self.canvas_node_toolbar)
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        return button

    def eventFilter(self, watched, event):
        if (
                hasattr(self, "graph_view")
                and watched is self.graph_view.viewport()
                and event.type() == QEvent.Resize
        ):
            self.position_canvas_node_toolbar()
        return super().eventFilter(watched, event)

    def position_canvas_node_toolbar(self):
        if not hasattr(self, "canvas_node_toolbar"):
            return
        self.canvas_node_toolbar.adjustSize()
        margin = 12
        viewport_rect = self.graph_view.viewport().geometry()
        x = max(
            viewport_rect.left() + margin,
            viewport_rect.right() - self.canvas_node_toolbar.width() - margin + 1,
        )
        y = viewport_rect.top() + margin
        self.canvas_node_toolbar.move(x, y)
        self.canvas_node_toolbar.raise_()

    def connect_signals(self):
        self.file_list.currentItemChanged.connect(self.load_selected_file)
        self.tree_name_edit.textChanged.connect(self.update_tree_header)
        self.tree_description_edit.textChanged.connect(self.update_tree_header)
        self.tree_visible_check.toggled.connect(self.update_tree_header)
        self.add_node_button.clicked.connect(self.add_node)
        self.copy_node_button.clicked.connect(self.copy_node)
        self.remove_node_button.clicked.connect(self.remove_node)
        self.node_name_edit.textChanged.connect(self.update_selected_node_from_form)
        self.node_enabled_check.toggled.connect(self.update_selected_node_from_form)
        self.node_type_combo.currentNodeTypeChanged.connect(self.on_selected_node_type_changed)
        self.node_comment_edit.textChanged.connect(self.update_selected_node_from_form)
        communicate.behavior_tree_node_status.connect(self.on_node_status)
        communicate.task_list_updated.connect(self.reload_file_list)

    def flow_folder(self):
        loader = self.flow_chart_loader()
        if loader:
            return loader.flow_folder
        loader = self.behavior_tree_loader()
        if loader:
            return os.path.abspath(os.path.join(loader.tree_folder, "..", "flows"))
        return os.path.join(os.getcwd(), "ok_tasks", "flows")

    def flow_chart_loader(self):
        task_manager = getattr(og, "task_manager", None)
        return getattr(task_manager, "flow_chart_loader", None)

    def behavior_tree_loader(self):
        task_manager = getattr(og, "task_manager", None)
        return getattr(task_manager, "behavior_tree_loader", None)

    def behavior_tree_registry(self):
        loader = self.behavior_tree_loader()
        return getattr(loader, "registry", None)

    def param_choices(self, spec):
        if spec.value_type == "template":
            return self.template_choices()
        if spec.value_type == "screen":
            screens = self.flow_data.data.get("screens") or {} if self.flow_data else {}
            return sorted(screens.keys())
        if spec.value_type == FLOW_TYPE_BEHAVIOR_TREE:
            return self.behavior_tree_choices()
        if spec.value_type == FLOW_TYPE_FLOW_CHART:
            return self.flow_chart_choices()
        if callable(spec.choices):
            choices = spec.choices()
        else:
            choices = list(spec.choices or [])
        if spec.value_type == "choice":
            return localize_choice_items(choices)
        return choices

    def template_choices(self):
        names = set()
        rule_names = set()
        feature_set = getattr(getattr(og, "executor", None), "feature_set", None)
        if feature_set is not None:
            names.update(getattr(feature_set, "feature_dict", {}).keys())
            rule_names.update(getattr(feature_set, "visual_rule_dict", {}).keys())
            if hasattr(feature_set, "template_names"):
                names.update(feature_set.template_names())
        try:
            from ok.gui.tasks.TemplateTab import load_coco
            coco_names = {
                category.get("name")
                for category in load_coco().get("categories", [])
                if category.get("name")
            }
            names.update(coco_names)
            rule_names.update(visual_rule_template_names_from_samples(coco_names))
        except Exception as exc:
            logger.error(f"Failed to load flow chart template choices: {exc}")
        for coco_path in self.template_coco_paths():
            coco_names = self.template_names_from_coco(coco_path)
            names.update(coco_names)
            rule_names.update(visual_rule_template_names_from_samples(coco_names))
        return template_choice_refs_from_names(names, rule_names)

    def template_names_from_coco(self, coco_path):
        if not coco_path:
            return []
        path = self.resolve_template_asset_path(coco_path)
        if not path or not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8-sig") as file:
                data = json.load(file)
        except Exception as exc:
            logger.error(f"Failed to load template names from {path}: {exc}")
            return []
        category_names = [
            category.get("name")
            for category in data.get("categories", [])
            if category.get("name")
        ]
        return category_names

    def template_coco_paths(self):
        paths = []
        metadata = self.flow_data.data.get("metadata") if self.flow_data else {}
        sources = metadata.get("sources") if isinstance(metadata, dict) else {}
        if isinstance(sources, dict):
            template_assets = sources.get("templateAssets")
            if template_assets:
                paths.append(template_assets)
        node = self.flow_data.node(self.selected_uid) if self.flow_data and self.selected_uid else None
        if node:
            visual = node.to_dict().get("visual") or {}
            source_image = visual.get("sourceImage") if isinstance(visual, dict) else ""
            if source_image:
                paths.append(os.path.join(os.path.dirname(str(source_image)), "coco_annotations.json"))
        return paths

    def resolve_template_asset_path(self, path):
        if not path:
            return ""
        path = os.path.normpath(str(path))
        if os.path.isdir(path):
            path = os.path.join(path, "coco_annotations.json")
        if os.path.basename(path).lower() != "coco_annotations.json":
            path = os.path.join(os.path.dirname(path), "coco_annotations.json")
        candidates = [path] if os.path.isabs(path) else []
        if not candidates:
            config = getattr(og, "config", {}) if getattr(og, "config", None) else {}
            extra_bases = []
            if self.flow_data and self.flow_data.path:
                flow_base = os.path.dirname(self.flow_data.path)
                if flow_base not in extra_bases:
                    extra_bases.append(flow_base)
            candidates = workspace_path_candidates(path, config, extra_bases=extra_bases)
        return next((candidate for candidate in candidates if os.path.exists(candidate)), candidates[0] if candidates else path)

    def update_template_preview(self, node):
        template_name = primary_template_name(node) if node else ""
        pixmap = None
        template_names = []
        if template_name:
            pixmap, template_names = template_preview_grid_pixmap(node, 72, self.template_coco_paths(), columns=3)
        self.property_panel.set_template_preview(pixmap, template_names)

    def reload_file_list(self):
        if getattr(self, "embedded", False):
            return
        selected = self.flow_data.path if self.flow_data else None
        self.file_list.blockSignals(True)
        self.file_list.clear()
        os.makedirs(self.flow_folder(), exist_ok=True)
        paths = [
            os.path.join(self.flow_folder(), name)
            for name in sorted(os.listdir(self.flow_folder()))
            if name.lower().endswith(".json")
        ]
        for path in paths:
            item = QListWidgetItem(os.path.basename(path))
            item.setData(Qt.UserRole, path)
            self.file_list.addItem(item)
            if selected and os.path.normpath(path) == os.path.normpath(selected):
                self.file_list.setCurrentItem(item)
        self.file_list.blockSignals(False)
        if self.file_list.currentItem() is None and self.file_list.count() > 0:
            self.file_list.setCurrentRow(0)
        elif self.file_list.count() == 0:
            self.set_tree_data(None, None)
        elif self.file_list.currentItem() is not None:
            self.load_selected_file(self.file_list.currentItem())

    def load_selected_file(self, current, previous=None):
        if current is None:
            return
        if previous is not None and not self.apply_selected_node_json():
            self.file_list.blockSignals(True)
            self.file_list.setCurrentItem(previous)
            self.file_list.blockSignals(False)
            return
        path = current.data(Qt.UserRole)
        try:
            self.set_flow_data(FlowChartFlowData.load(path), reset_view=True)
        except Exception as exc:
            logger.error(f"Failed to load flow file {path}: {exc}")
            self.show_error(str(exc))

    def set_tree_data(self, path, data):
        self.set_flow_data(FlowChartFlowData(path, data))

    def set_flow_data(self, flow_data, reset_view=None):
        previous_path = self.flow_data.path if self.flow_data else ""
        self.flow_data = flow_data
        self.selected_uid = None
        if flow_data and flow_data.data:
            self.selected_uid = flow_data.default_selected_uid()
        self.load_tree_form()
        self.load_node_form()
        current_path = self.flow_data.path if self.flow_data else ""
        if reset_view is None:
            reset_view = bool(current_path) and os.path.normcase(os.path.normpath(current_path)) != os.path.normcase(os.path.normpath(previous_path or ""))
        self.graph_view.rebuild(
            self.flow_data,
            self.selected_uid,
            highlight_selected_edges=False,
            reset_view=reset_view,
        )
        self.apply_cached_node_statuses()
        self.update_run_buttons()
        self.clear_visual_flow_history()

    def capture_visual_flow_history_state(self):
        if not self.flow_data:
            return None
        return {
            "path": self.flow_data.path,
            "data": copy.deepcopy(self.flow_data.data),
            "selected_uid": self.selected_uid,
        }

    def restore_visual_flow_history_state(self, state):
        if not self.flow_data or not state:
            return
        self.history_restoring = True
        try:
            self.flow_data.path = state.get("path")
            self.flow_data.data = copy.deepcopy(state.get("data") or {})
            self.flow_data.ensure_flow_type()
            self.flow_data.rebuild_index()
            selected_uid = state.get("selected_uid")
            self.selected_uid = selected_uid if self.flow_data.node(selected_uid) else self.flow_data.default_selected_uid()
            self.load_tree_form()
            self.load_node_form()
            self.graph_view.rebuild(self.flow_data, self.selected_uid)
            self.apply_cached_node_statuses()
            self.show_error("")
        finally:
            self.history_restoring = False

    def commit_visual_flow_pending_edits(self):
        return self.apply_selected_node_json()

    def on_node_status(self, task, event):
        visual_flow_type = event.get(VISUAL_FLOW_TYPE_KEY)
        if visual_flow_type and visual_flow_type != FLOW_TYPE_FLOW_CHART:
            return
        if not self.status_store.update(event):
            return
        if not self.flow_data:
            return
        if not self.status_store.matches(event, self.flow_data.data.get("uid"), self.flow_data.path):
            return
        self.apply_cached_node_statuses()

    def cache_node_status(self, flow_uid, node_uid, event):
        event = dict(event)
        event.setdefault("tree_uid", flow_uid)
        event.setdefault("node_uid", node_uid)
        self.status_store.update(event)

    def cache_node_status_by_path(self, flow_path, node_uid, event):
        event = dict(event)
        event.setdefault("tree_path", flow_path)
        event.setdefault("node_uid", node_uid)
        self.status_store.update(event)

    def status_path_key(self, path):
        if not path:
            return ""
        loader = self.flow_chart_loader()
        if loader is not None and hasattr(loader, "flow_path_key"):
            try:
                return loader.flow_path_key(path)
            except Exception:
                logger.debug(f"Failed to normalize flow path with loader: {path}", exc_info=True)
        if not os.path.isabs(path):
            path = os.path.join(self.flow_folder(), path)
        return os.path.normcase(os.path.normpath(path))

    def apply_cached_node_statuses(self):
        if not self.flow_data:
            return
        statuses = self.status_store.statuses_for(self.flow_data.data.get("uid"), self.flow_data.path)
        self.graph_view.clear_statuses()
        for uid, status in statuses.items():
            self.graph_view.set_node_status(uid, status)
        self.graph_view.set_edge_statuses(statuses)

    def load_tree_form(self):
        self.updating_form = True
        flow_data = self.flow_data
        self.property_panel.load_task_header(
            flow_data.name if flow_data else "",
            flow_data.description if flow_data else "",
            flow_data.visible_in_task_list if flow_data else True,
        )
        self.updating_form = False

    def load_node_form(self):
        self.updating_form = True
        self.updating_node_form = True
        node = self.flow_data.node(self.selected_uid) if self.flow_data and self.selected_uid else None
        if node:
            self.property_panel.load_selected_node(node, "action", self.node_json(node))
            self.rebuild_param_form(node)
            self.update_template_preview(node)
        else:
            self.property_panel.clear_selected_node("action")
            self.clear_param_form()
        self.updating_node_form = False
        self.updating_form = False

    def select_node(self, uid):
        if uid != self.selected_uid and not self.apply_selected_node_json():
            self.graph_view.set_selected_uid(self.selected_uid)
            return
        self.selected_uid = uid
        self.load_node_form()
        self.graph_view.set_selected_uid(self.selected_uid)

    def apply_selected_node_json(self):
        if self.updating_form or self.updating_node_form or not self.flow_data or not self.selected_uid:
            return True
        node = self.flow_data.node(self.selected_uid)
        if not node:
            return True
        try:
            updated = json.loads(self.property_panel.read_advanced_json() or "{}")
        except json.JSONDecodeError as exc:
            self.show_error(f"Advanced JSON: {exc}")
            return False
        if not isinstance(updated, dict):
            self.show_error("Advanced JSON must be an object.")
            return False
        raw_node = node.to_dict()
        normalized = copy.deepcopy(updated)
        normalized["uid"] = normalized.get("uid") or raw_node.get("uid")
        if raw_node != normalized:
            self.record_visual_flow_history()
        old_uid = raw_node.get("uid")
        new_uid = updated.get("uid") or old_uid
        updated["uid"] = new_uid
        raw_node.clear()
        raw_node.update(updated)
        if new_uid != old_uid:
            for edge in self.flow_data.data.get("edges") or []:
                if edge.get("from") == old_uid:
                    edge["from"] = new_uid
                if edge.get("to") == old_uid:
                    edge["to"] = new_uid
            self.selected_uid = new_uid
        self.flow_data.rebuild_index()
        self.show_error("")
        return True

    def open_child_visual_flow(self, uid):
        node = self.flow_data.node(uid) if self.flow_data else None
        reference = self.child_visual_flow_reference(node)
        if not reference:
            return False
        flow_type, path = reference
        navigator = getattr(self, "visual_flow_navigator", None)
        if navigator and hasattr(navigator, "open_resource"):
            return navigator.open_resource(flow_type, path)
        return False

    def child_visual_flow_reference(self, node):
        if not node:
            return None
        params = node.get("params") or {}
        node_type = node.get("type")
        if node_type in {"subtree", "run_behavior_tree"} and params.get("tree_path"):
            return FLOW_TYPE_BEHAVIOR_TREE, self.absolute_behavior_tree_path(params.get("tree_path"))
        if node_type in {"subflow", "run_flow_chart"} and params.get("flow_path"):
            return FLOW_TYPE_FLOW_CHART, self.absolute_flow_path(params.get("flow_path"))
        return None

    def update_tree_header(self):
        if self.updating_form or not self.flow_data:
            return
        header = self.property_panel.read_task_header()
        if (
                self.flow_data.name != header["name"]
                or self.flow_data.description != header["description"]
                or self.flow_data.visible_in_task_list != header["visible_in_task_list"]
        ):
            self.record_visual_flow_history()
        self.flow_data.name = header["name"]
        self.flow_data.description = header["description"]
        self.flow_data.visible_in_task_list = header["visible_in_task_list"]

    def show_visual_flow_info(self):
        if not self.flow_data or self.is_current_visual_flow_busy():
            return
        if not self.apply_selected_node_json():
            return
        dialog = VisualFlowInfoDialog(
            vf_tr("Flow Chart Info"),
            self.flow_data.name,
            self.flow_data.description,
            self.flow_data.visible_in_task_list,
            self.window(),
        )
        if not dialog.exec():
            return
        header = dialog.read_header()
        if (
                self.flow_data.name != header["name"]
                or self.flow_data.description != header["description"]
                or self.flow_data.visible_in_task_list != header["visible_in_task_list"]
        ):
            self.record_visual_flow_history()
        self.property_panel.load_task_header(
            header["name"],
            header["description"],
            header["visible_in_task_list"],
            block_signals=True,
        )
        self.flow_data.name = header["name"]
        self.flow_data.description = header["description"]
        self.flow_data.visible_in_task_list = header["visible_in_task_list"]

    def update_selected_node_from_form(self):
        if self.updating_form or self.updating_node_form or not self.flow_data or not self.selected_uid:
            return
        node = self.flow_data.node(self.selected_uid)
        if not node:
            return
        if getattr(self, "_skip_next_history_record", False):
            self._skip_next_history_record = False
        else:
            self.record_visual_flow_history()
        raw_node = node.to_dict()
        header = self.property_panel.read_selected_node_header()
        raw_node["name"] = header["name"]
        raw_node["type"] = header["type"]
        if header["enabled"]:
            raw_node.pop("enabled", None)
        else:
            raw_node["enabled"] = False
        raw_node["comment"] = header["comment"]
        self.node_param_editor.write_to_node(node, self.show_error)
        self.update_template_preview(node)
        self.property_panel.set_advanced_json(self.node_json(node))
        self.graph_view.rebuild(self.flow_data, self.selected_uid)

    def update_selected_node(self):
        self.update_selected_node_from_form()

    def add_node(self):
        if self.is_current_visual_flow_busy() or not self.flow_data:
            return
        if not self.apply_selected_node_json():
            return
        self.record_visual_flow_history()
        node_type = self.new_node_type_combo.current_node_type() if self.new_node_type_combo else "wait"
        new_node = self.default_node(node_type)
        selected_uid = self.selected_uid
        selected_node = self.flow_data.node(selected_uid) if selected_uid else None
        if selected_node:
            position = selected_node.to_dict().get("position") or {}
            new_node["position"] = {
                "x": int(position.get("x", 30) or 0) + 260,
                "y": int(position.get("y", 140) or 0),
            }
        self.flow_data.data.setdefault("nodes", []).append(new_node)
        if selected_uid:
            self.flow_data.data.setdefault("edges", []).append({
                "uid": str(uuid.uuid4()),
                "from": selected_uid,
                "to": new_node["uid"],
            })
        self.flow_data.rebuild_index()
        self.selected_uid = new_node["uid"]
        self.load_node_form()
        self.graph_view.rebuild(self.flow_data, self.selected_uid)

    def copy_node(self):
        if self.is_current_visual_flow_busy() or not self.flow_data or not self.selected_uid:
            return
        if not self.apply_selected_node_json():
            return
        node = self.flow_data.node(self.selected_uid)
        if not node:
            return
        self.record_visual_flow_history()
        new_node = copy.deepcopy(node.to_dict())
        new_node["uid"] = str(uuid.uuid4())
        new_node["name"] = f"{new_node.get('name', new_node.get('type', 'node'))} Copy"
        position = new_node.get("position") or {}
        new_node["position"] = {
            "x": int(position.get("x", 30) or 0) + 260,
            "y": int(position.get("y", 140) or 0) + 40,
        }
        self.flow_data.data.setdefault("nodes", []).append(new_node)
        self.flow_data.rebuild_index()
        self.selected_uid = new_node["uid"]
        self.load_node_form()
        self.graph_view.rebuild(self.flow_data, self.selected_uid)

    def remove_node(self):
        if self.is_current_visual_flow_busy() or not self.flow_data or not self.selected_uid:
            return
        uid = self.selected_uid
        nodes = self.flow_data.data.get("nodes") or []
        if len(nodes) <= 1:
            return
        self.record_visual_flow_history()
        self.flow_data.data["nodes"] = [node for node in nodes if node.get("uid") != uid]
        self.flow_data.data["edges"] = [
            edge for edge in self.flow_data.data.get("edges") or []
            if edge.get("from") != uid and edge.get("to") != uid
        ]
        self.flow_data.rebuild_index()
        self.selected_uid = self.flow_data.default_selected_uid()
        self.load_node_form()
        self.graph_view.rebuild(self.flow_data, self.selected_uid)

    def rebuild_param_form(self, node):
        registry = self.behavior_tree_registry()
        self.node_param_widgets = self.node_param_editor.rebuild(node, registry)

    def clear_param_form(self):
        self.node_param_editor.clear()
        self.node_param_widgets = self.node_param_editor.param_widgets

    def param_specs_for_node(self, node, registry=None):
        return flow_chart_param_specs_for_node(node, registry)

    def on_selected_node_type_changed(self, node_type):
        if self.updating_form or self.updating_node_form or not self.flow_data or not self.selected_uid:
            return
        node = self.flow_data.node(self.selected_uid)
        if not node:
            return
        self.record_visual_flow_history()
        self._skip_next_history_record = True
        raw_node = node.to_dict()
        raw_node["type"] = node_type
        raw_node.setdefault("params", {})
        self.updating_node_form = True
        self.rebuild_param_form(node)
        self.updating_node_form = False
        self.update_selected_node_from_form()

    def on_param_choice_changed(self):
        if self.updating_form or self.updating_node_form or not self.flow_data or not self.selected_uid:
            return
        node = self.flow_data.node(self.selected_uid)
        if not node:
            return
        sender = self.sender()
        param_name = self.node_param_editor.param_name_from_sender(sender)
        self.update_selected_node_from_form()
        if node.get("type") in {"action", "condition"} and param_name in {"action", "condition"}:
            uid = node.uid
            QTimer.singleShot(0, lambda: self.rebuild_param_form_for_node(uid))

    def rebuild_param_form_for_node(self, uid):
        node = self.flow_data.node(uid) if self.flow_data else None
        if not node:
            return
        self.updating_node_form = True
        self.rebuild_param_form(node)
        self.updating_node_form = False
        self.property_panel.set_advanced_json(self.node_json(node))

    def behavior_tree_choices(self):
        loader = self.behavior_tree_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        choices = [
            (task.name, self.relative_behavior_tree_path(getattr(task, "tree_path", "")))
            for task in sorted(tasks_by_path.values(), key=lambda item: item.name)
        ]
        return choices or self.file_choices(self.behavior_tree_folder())

    def flow_chart_choices(self):
        loader = self.flow_chart_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        current_path = os.path.normcase(os.path.normpath(self.flow_data.path if self.flow_data else ""))
        choices = []
        for task in sorted(tasks_by_path.values(), key=lambda item: item.name):
            flow_path = getattr(task, "flow_path", "")
            if os.path.normcase(os.path.normpath(flow_path)) == current_path:
                continue
            choices.append((task.name, self.relative_flow_path(flow_path)))
        return choices or self.file_choices(self.flow_folder(), exclude=current_path)

    def behavior_tree_folder(self):
        loader = self.behavior_tree_loader()
        if loader:
            return loader.tree_folder
        return os.path.abspath(os.path.join(self.flow_folder(), "..", "trees"))

    def relative_behavior_tree_path(self, tree_path):
        try:
            return os.path.relpath(tree_path, self.behavior_tree_folder())
        except ValueError:
            return tree_path

    def absolute_behavior_tree_path(self, tree_path):
        if not tree_path:
            return ""
        if os.path.isabs(tree_path):
            return os.path.normpath(tree_path)
        return os.path.normpath(os.path.join(self.behavior_tree_folder(), tree_path))

    def relative_flow_path(self, flow_path):
        try:
            return os.path.relpath(flow_path, self.flow_folder())
        except ValueError:
            return flow_path

    def absolute_flow_path(self, flow_path):
        if not flow_path:
            return ""
        if os.path.isabs(flow_path):
            return os.path.normpath(flow_path)
        return os.path.normpath(os.path.join(self.flow_folder(), flow_path))

    def file_choices(self, folder, exclude=""):
        if not folder or not os.path.isdir(folder):
            return []
        choices = []
        for name in sorted(os.listdir(folder)):
            if not name.lower().endswith(".json"):
                continue
            path = os.path.join(folder, name)
            if exclude and os.path.normcase(os.path.normpath(path)) == exclude:
                continue
            choices.append((name, name))
        return choices

    def save_flow(self):
        if not self.flow_data or not self.flow_data.path:
            return False
        try:
            if not self.apply_selected_node_json():
                return False
            self.flow_data.save()
            self.set_flow_data(self.flow_data)
            self.show_error("")
            self.refresh_flow_chart_tasks()
            return True
        except Exception as exc:
            logger.error(f"Failed to save flow {self.flow_data.path}: {exc}")
            self.show_error(str(exc))
            return False

    def save_visual_flow(self):
        return self.save_flow()

    def refresh_tasks(self):
        self.refresh_flow_chart_tasks()
        self.reload_file_list()

    def refresh_visual_flows(self):
        self.refresh_tasks()

    def refresh_flow_chart_tasks(self):
        task_manager = getattr(og, "task_manager", None)
        if task_manager and hasattr(task_manager, "refresh_flow_chart_tasks"):
            task_manager.refresh_flow_chart_tasks()

    def create_flow(self):
        os.makedirs(self.flow_folder(), exist_ok=True)
        base_name = "flow_chart"
        index = 1
        while True:
            path = os.path.join(self.flow_folder(), f"{base_name}_{index}.json")
            if not os.path.exists(path):
                break
            index += 1
        data = self.default_flow_chart(self.tr("Flow Chart {index}").format(index=index))
        self.write_flow(path, data)
        self.set_flow_data(FlowChartFlowData(path, data))
        self.refresh_flow_chart_tasks()
        self.reload_file_list()
        self.select_path(path)

    def create_visual_flow(self):
        self.create_flow()

    def copy_flow(self):
        if not self.flow_data or not self.flow_data.path:
            return
        source_name = os.path.splitext(os.path.basename(self.flow_data.path))[0]
        index = 1
        while True:
            path = os.path.join(self.flow_folder(), f"{source_name}_copy_{index}.json")
            if not os.path.exists(path):
                break
            index += 1
        data = copy.deepcopy(self.flow_data.data)
        data["uid"] = str(uuid.uuid4())
        data["name"] = f"{data.get('name', source_name)} Copy"
        self.regenerate_node_uids(data)
        self.write_flow(path, data)
        self.set_flow_data(FlowChartFlowData(path, data))
        self.refresh_flow_chart_tasks()
        self.reload_file_list()
        self.select_path(path)

    def copy_visual_flow(self):
        self.copy_flow()

    def delete_flow(self):
        if not self.flow_data or not self.flow_data.path:
            return
        w = MessageBox(self.tr("Delete Flow Chart"), os.path.basename(self.flow_data.path), self.window())
        if not w.exec():
            return
        path = self.flow_data.path
        if os.path.exists(path):
            os.remove(path)
        self.flow_data = None
        self.refresh_flow_chart_tasks()
        self.reload_file_list()

    def delete_visual_flow(self):
        self.delete_flow()

    def current_visual_flow_task(self):
        if not self.flow_data or not self.flow_data.path:
            return None
        loader = self.flow_chart_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", None)
        if not tasks_by_path:
            return None
        return tasks_by_path.get(os.path.normpath(self.flow_data.path))

    def set_editor_enabled(self, enabled):
        super().set_editor_enabled(enabled)
        self.property_panel.set_panel_editor_enabled(enabled)
        self.node_param_editor.set_widgets_enabled(enabled)
        for widget in [
            self.canvas_node_toolbar,
            self.new_node_type_combo,
            self.add_node_button,
            self.copy_node_button,
            self.remove_node_button,
        ]:
            widget.setEnabled(enabled)

    def select_path(self, path):
        norm_path = os.path.normpath(path)
        for index in range(self.file_list.count()):
            item = self.file_list.item(index)
            if os.path.normpath(item.data(Qt.UserRole)) == norm_path:
                self.file_list.setCurrentItem(item)
                break

    def write_flow(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")

    def default_flow_chart(self, name):
        return {
            "schemaVersion": 1,
            VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
            "uid": str(uuid.uuid4()),
            "name": name,
            "description": "",
            "visibleInTaskList": False,
            "nodes": [
                {
                    "uid": str(uuid.uuid4()),
                    "type": "wait",
                    "name": self.tr("Step"),
                    "position": {"x": 30, "y": 140},
                    "params": {"seconds": 0},
                }
            ],
            "edges": [],
        }

    def default_node(self, node_type):
        node_type = node_type or "wait"
        spec = self.node_type_combo.spec_by_type(node_type) if self.node_type_combo else None
        default_name = vf_tr(spec.label) if spec else node_type
        node = {
            "uid": str(uuid.uuid4()),
            "type": node_type,
            "name": default_name,
            "position": {"x": 30, "y": 140},
        }
        if node_type in {"wait", "start"}:
            node["params"] = {"seconds": 0} if node_type == "wait" else {}
        elif node_type == "screenshot":
            node["params"] = {"name": "flow_chart_screenshot"}
        elif node_type in {"subtree", "run_behavior_tree"}:
            choices = self.behavior_tree_choices()
            node["params"] = {"tree_path": choices[0][1] if choices else ""}
        elif node_type in {"subflow", "run_flow_chart"}:
            choices = self.flow_chart_choices()
            node["params"] = {"flow_path": choices[0][1] if choices else ""}
        elif node_type == "condition":
            node["params"] = {"condition": "templates_visible", "templates": []}
        elif node_type == "action":
            node["params"] = {"action": "click_template", "template": ""}
        else:
            node["params"] = {}
        return node

    def regenerate_node_uids(self, data):
        uid_map = {}
        for node in data.get("nodes") or []:
            old_uid = node.get("uid")
            new_uid = str(uuid.uuid4())
            node["uid"] = new_uid
            if old_uid:
                uid_map[old_uid] = new_uid
        for edge in data.get("edges") or []:
            edge["uid"] = str(uuid.uuid4())
            if edge.get("from") in uid_map:
                edge["from"] = uid_map[edge["from"]]
            if edge.get("to") in uid_map:
                edge["to"] = uid_map[edge["to"]]

    def show_error(self, message):
        self.error_label.setText(message or "")
        self.error_label.setVisible(bool(message))

    def node_json(self, node):
        import json
        data = node.to_dict() if hasattr(node, "to_dict") else node
        return json.dumps(data, ensure_ascii=False, indent=2)

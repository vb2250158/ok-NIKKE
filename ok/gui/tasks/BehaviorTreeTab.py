import copy
import json
import os
import uuid

from PySide6.QtCore import QEvent, QPointF, QTimer, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)
from qfluentwidgets import BodyLabel, FluentIcon, MessageBox, ToolButton

from ok import og
from ok.gui.Communicate import communicate
from ok.gui.visual_flow.node_editor_model import VisualNodeParamEditorModel
from ok.gui.visual_flow.node_editor_widgets import NodeTypeDropdown, TemplateListEditor
from ok.gui.visual_flow.status_store import VisualFlowStatusStore, event_node_uid
from ok.gui.visual_flow.template_preview import add_template_preview_items
from ok.gui.visual_flow.visual_flow_editor_tab import VisualFlowEditorTab
from ok.gui.visual_flow.visual_flow_property_panel import localize_choice_items
from ok.gui.visual_flow.visual_flow_property_panel import vf_tr
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowInfoDialog
from ok.gui.visual_flow.visual_flow_property_panel import VisualFlowPropertyPanel
from ok.feature.TemplateRef import template_choice_refs_from_names, visual_rule_template_names_from_samples
from ok.task.behavior_tree import (
    VISIBLE_IN_TASK_LIST_KEY,
    behavior_tree_node_type_spec,
    behavior_tree_node_param_specs,
    create_default_behavior_tree,
    ensure_tree_uid,
    validate_behavior_tree,
)
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART, VISUAL_FLOW_TYPE_KEY
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)


NODE_WIDTH = 190
NODE_HEIGHT = 68
NODE_X_GAP = 42
NODE_Y_GAP = 110
NODE_PREVIEW_SIZE = 38


class BehaviorTreeNodeItem(QGraphicsRectItem):
    def __init__(self, tab, node, x, y):
        super().__init__(0, 0, NODE_WIDTH, NODE_HEIGHT)
        self.tab = tab
        self.node = node
        self.uid = node.get("uid")
        self.status = ""
        self.setPos(x, y)
        self.setAcceptHoverEvents(True)
        self.setPen(QPen(QColor("#5f6b7a"), 1.5))
        self.setBrush(QBrush(QColor("#262b31")))
        self.type_strip = QGraphicsRectItem(0, 0, 7, NODE_HEIGHT, self)
        self.type_strip.setPen(QPen(Qt.NoPen))
        self.type_strip.setBrush(QBrush(self.type_color(node.get("type", ""))))
        has_preview = add_template_preview_items(
            self,
            node,
            NODE_WIDTH - 30 - 12,
            27,
            30,
            max_count=3,
        )
        if self.is_decision_node(node):
            marker = QGraphicsPolygonItem(QPolygonF([
                QPointF(18, 12),
                QPointF(25, 19),
                QPointF(18, 26),
                QPointF(11, 19),
            ]), self)
            marker.setPen(QPen(QColor("#f2c94c"), 1.4))
            marker.setBrush(QBrush(QColor("#3a3420")))
            marker.setZValue(2)
        text_width = NODE_WIDTH - 74 if has_preview else NODE_WIDTH - 18

        title = node.get("name") or self.uid or ""
        if len(title) > 24:
            title = title[:21] + "..."
        self.title_item = QGraphicsTextItem(title, self)
        self.title_item.setDefaultTextColor(QColor("#f2f4f8"))
        self.title_item.setTextWidth(text_width)
        self.title_item.setPos(30 if self.is_decision_node(node) else 9, 7)

        node_type = node.get("type", "")
        params = node.get("params") or {}
        detail = node_type
        if params.get("action"):
            detail = f"{node_type}: {params.get('action')}"
        elif params.get("condition"):
            detail = f"{node_type}: {params.get('condition')}"
        elif node_type == "subtree" and params.get("tree_path"):
            detail = f"{node_type}: {self.tab.behavior_tree_label(params.get('tree_path'))}"
        elif node_type == "run_flow_chart" and params.get("flow_path"):
            detail = f"{node_type}: {self.tab.flow_chart_label(params.get('flow_path'))}"
        self.detail_item = QGraphicsTextItem(detail, self)
        self.detail_item.setDefaultTextColor(QColor("#aeb7c2"))
        self.detail_item.setTextWidth(text_width)
        self.detail_item.setPos(9, 34)

        self.status_item = QGraphicsTextItem("", self)
        self.status_item.setDefaultTextColor(QColor("#ffffff"))
        self.status_item.setPos(NODE_WIDTH - 62, NODE_HEIGHT - 24)
        self.status_dot = QGraphicsRectItem(NODE_WIDTH - 20, 10, 10, 10, self)
        self.status_dot.setPen(QPen(Qt.NoPen))
        self.status_dot.setBrush(QBrush(QColor("#5f6b7a")))

    def set_selected(self, selected):
        color = QColor("#4aa3ff") if selected else self.status_color(self.status)
        width = 3 if selected else 1.5
        self.setPen(QPen(color, width))

    @staticmethod
    def is_decision_node(node):
        return node.get("type") in {"condition", "selector"}

    def set_status(self, status):
        self.status = status or ""
        self.setBrush(QBrush(self.fill_color(self.status)))
        self.setPen(QPen(self.status_color(self.status), 2 if status else 1.5))
        self.status_item.setPlainText(status or "")
        self.status_dot.setBrush(QBrush(self.status_color(self.status)))

    @staticmethod
    def fill_color(status):
        return {
            "running": QColor("#5a4b16"),
            "success": QColor("#143d2a"),
            "failure": QColor("#4a1f24"),
            "error": QColor("#5a1820"),
            "skipped": QColor("#33363a"),
        }.get(status, QColor("#262b31"))

    @staticmethod
    def status_color(status):
        return {
            "running": QColor("#f2c94c"),
            "success": QColor("#27ae60"),
            "failure": QColor("#eb5757"),
            "error": QColor("#eb5757"),
            "skipped": QColor("#8a8a8a"),
        }.get(status, QColor("#5f6b7a"))

    @staticmethod
    def type_color(node_type):
        return {
            "selector": QColor("#6c8cff"),
            "sequence": QColor("#37b24d"),
            "condition": QColor("#f2c94c"),
            "action": QColor("#56ccf2"),
            "repeat_until": QColor("#bb6bd9"),
            "retry": QColor("#f2994a"),
            "timeout": QColor("#eb5757"),
            "wait": QColor("#8a8a8a"),
            "screenshot": QColor("#2f80ed"),
            "subtree": QColor("#00b894"),
            "run_flow_chart": QColor("#bb6bd9"),
        }.get(node_type, QColor("#5f6b7a"))


class BehaviorTreeGraphView(QGraphicsView):
    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setInteractive(True)
        self.setMinimumWidth(560)
        self.zoom = 1.0
        self.node_items = {}
        self.edge_items = []
        self.edge_line_items = {}
        self.edge_base_pens = {}
        self.selected_edge_keys = set()
        self.edge_animation_phase = 0.0
        self.edge_animation_timer = QTimer(self)
        self.edge_animation_timer.setInterval(60)
        self.edge_animation_timer.timeout.connect(self.tick_edge_animation)
        self.layout_widths = {}
        self.pan_start_pos = None
        self.pan_start_h = 0
        self.pan_start_v = 0
        self.pan_button = None
        self.click_start_pos = None
        self.click_pressed_uid = None
        self.click_moved = False
        self.viewport().setCursor(Qt.ArrowCursor)

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        painter.fillRect(rect, QColor("#1f2328"))
        grid = 28
        left = int(rect.left()) - (int(rect.left()) % grid)
        top = int(rect.top()) - (int(rect.top()) % grid)
        pen = QPen(QColor("#2b3138"), 1)
        painter.setPen(pen)
        x = left
        while x < rect.right():
            painter.drawLine(x, rect.top(), x, rect.bottom())
            x += grid
        y = top
        while y < rect.bottom():
            painter.drawLine(rect.left(), y, rect.right(), y)
            y += grid

    def rebuild(self, root, reset_view=False):
        self.scene.clear()
        self.node_items = {}
        self.edge_items = []
        self.edge_line_items = {}
        self.edge_base_pens = {}
        self.selected_edge_keys = set()
        self.edge_animation_phase = 0.0
        self.edge_animation_timer.stop()
        self.layout_widths = {}
        if not root:
            self.scene.setSceneRect(QRectF(0, 0, 900, 420))
            return
        self._measure(root)
        total_width = max(self.layout_widths.get(root.get("uid"), NODE_WIDTH), NODE_WIDTH)
        self._place(root, 20, 20, total_width)
        self.update_scene_rect()
        if reset_view:
            self.reset_view(root.get("uid"))

    def update_scene_rect(self):
        content_rect = self.scene.itemsBoundingRect()
        if content_rect.isNull():
            self.scene.setSceneRect(QRectF(0, 0, 900, 420))
            return
        margin = 180
        padded = content_rect.adjusted(-margin, -margin, margin, margin)
        minimum = QRectF(
            0,
            0,
            max(900, content_rect.right() + margin),
            max(420, content_rect.bottom() + margin),
        )
        self.scene.setSceneRect(padded.united(minimum))

    def wheelEvent(self, event):
        if not event.modifiers() & Qt.ControlModifier:
            super().wheelEvent(event)
            return
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new_zoom = self.zoom * factor
        if 0.35 <= new_zoom <= 2.5:
            self.zoom = new_zoom
            self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in {Qt.MiddleButton, Qt.RightButton}:
            self.start_pan(event)
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            if self.node_uid_at(event.position().toPoint()) is None:
                self.start_pan(event)
                event.accept()
                return
            self.click_start_pos = event.position().toPoint()
            self.click_pressed_uid = self.node_uid_at(event.position().toPoint())
            self.click_moved = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan_start_pos is not None and self.pan_button is not None and event.buttons() & self.pan_button:
            pos = event.position().toPoint()
            delta = pos - self.pan_start_pos
            self.horizontalScrollBar().setValue(self.pan_start_h - delta.x())
            self.verticalScrollBar().setValue(self.pan_start_v - delta.y())
            event.accept()
            return
        if self.click_start_pos is not None and event.buttons() & Qt.LeftButton:
            pos = event.position().toPoint()
            delta = pos - self.click_start_pos
            if abs(delta.x()) > 3 or abs(delta.y()) > 3:
                self.click_moved = True
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.pan_button is not None and event.button() == self.pan_button and self.pan_start_pos is not None:
            self.pan_start_pos = None
            self.pan_button = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.click_start_pos is not None:
            uid = self.click_pressed_uid
            moved = self.click_moved
            self.click_start_pos = None
            self.click_pressed_uid = None
            self.click_moved = False
            if uid and not moved and self.node_uid_at(event.position().toPoint()) == uid:
                self.tab.select_node(uid)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def start_pan(self, event):
        self.pan_start_pos = event.position().toPoint()
        self.pan_start_h = self.horizontalScrollBar().value()
        self.pan_start_v = self.verticalScrollBar().value()
        self.pan_button = event.button()
        self.viewport().setCursor(Qt.ClosedHandCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            uid = self.node_uid_at(event.position().toPoint())
            if uid and self.tab.open_child_visual_flow(uid):
                event.accept()
                return
            if hasattr(self.tab, "show_visual_flow_info"):
                self.tab.show_visual_flow_info()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def node_uid_at(self, viewport_pos):
        item = self.itemAt(viewport_pos)
        while item is not None:
            if isinstance(item, BehaviorTreeNodeItem):
                return item.uid
            item = item.parentItem()
        return None

    def fit_to_content(self):
        rect = self.scene.itemsBoundingRect()
        if rect.isNull():
            return
        self.resetTransform()
        self.zoom = 1.0
        self.fitInView(QRectF(rect).adjusted(-40, -40, 40, 40), Qt.KeepAspectRatio)

    def reset_view(self, center_uid=None):
        self.resetTransform()
        self.zoom = 1.0
        item = self.node_items.get(center_uid)
        if item is not None:
            self.centerOn(item)
            return
        rect = self.scene.itemsBoundingRect()
        if not rect.isNull():
            self.centerOn(rect.center())

    def _measure(self, node):
        children = node.get("children") or []
        if not children:
            self.layout_widths[node.get("uid")] = NODE_WIDTH
            return NODE_WIDTH
        width = sum(self._measure(child) for child in children) + NODE_X_GAP * (len(children) - 1)
        self.layout_widths[node.get("uid")] = max(width, NODE_WIDTH)
        return self.layout_widths[node.get("uid")]

    def _place(self, node, x, y, width):
        node_x = x + (width - NODE_WIDTH) / 2
        item = BehaviorTreeNodeItem(self.tab, node, node_x, y)
        self.scene.addItem(item)
        self.node_items[node.get("uid")] = item

        child_x = x
        for child in node.get("children") or []:
            child_width = self.layout_widths.get(child.get("uid"), NODE_WIDTH)
            child_item = self._place(child, child_x, y + NODE_Y_GAP, child_width)
            self._add_edge(item, child_item, node.get("uid"), child.get("uid"))
            child_x += child_width + NODE_X_GAP
        return item

    def _add_edge(self, parent_item, child_item, parent_uid=None, child_uid=None):
        from PySide6.QtGui import QPainterPath
        start = parent_item.scenePos() + parent_item.rect().center()
        start.setY(start.y() + NODE_HEIGHT / 2)
        end = child_item.scenePos() + child_item.rect().center()
        end.setY(end.y() - NODE_HEIGHT / 2)
        mid_y = (start.y() + end.y()) / 2
        path = QPainterPath(start)
        path.cubicTo(start.x(), mid_y, end.x(), mid_y, end.x(), end.y())
        edge = QGraphicsPathItem(path)
        edge.setPen(QPen(QColor("#59636e"), 2))
        edge.setZValue(-1)
        self.scene.addItem(edge)
        self.edge_items.append(edge)
        if parent_uid and child_uid:
            key = (str(parent_uid), str(child_uid))
            self.edge_line_items[key] = edge
            self.edge_base_pens[edge] = QPen(edge.pen())

    def select_uid(self, uid):
        selected_uid = str(uid or "")
        for node_uid, item in self.node_items.items():
            item.set_selected(node_uid == selected_uid)
        self.selected_edge_keys = self.edge_keys_for_selected_uid(selected_uid)
        self.apply_selected_edge_styles()
        if selected_uid in self.node_items:
            self.centerOn(self.node_items[selected_uid])

    def edge_keys_for_selected_uid(self, selected_uid):
        if not selected_uid:
            return set()
        return {
            key for key in self.edge_line_items
            if key[0] == selected_uid or key[1] == selected_uid
        }

    def apply_selected_edge_styles(self):
        for edge, base_pen in list(self.edge_base_pens.items()):
            if edge.scene() is not self.scene:
                continue
            edge.setPen(QPen(base_pen))
            edge.setZValue(-1)
        for key in self.selected_edge_keys:
            edge = self.edge_line_items.get(key)
            if edge is None or edge.scene() is not self.scene:
                continue
            base_pen = self.edge_base_pens.get(edge) or edge.pen()
            pen = QPen(QColor("#4aa3ff"), max(4, int(base_pen.widthF()) + 2), Qt.CustomDashLine)
            pen.setDashPattern([10, 5])
            pen.setDashOffset(self.edge_animation_phase)
            edge.setPen(pen)
            edge.setZValue(2)
        if self.selected_edge_keys:
            self.edge_animation_timer.start()
        else:
            self.edge_animation_timer.stop()

    def tick_edge_animation(self):
        if not self.selected_edge_keys:
            self.edge_animation_timer.stop()
            return
        self.edge_animation_phase -= 3.4
        for key in list(self.selected_edge_keys):
            edge = self.edge_line_items.get(key)
            if edge is None or edge.scene() is not self.scene:
                continue
            pen = QPen(edge.pen())
            pen.setDashOffset(self.edge_animation_phase)
            edge.setPen(pen)

    def set_node_status(self, uid, status):
        item = self.node_items.get(uid)
        if item:
            item.set_status(status)

    def clear_statuses(self):
        for item in self.node_items.values():
            item.set_status("")


class BehaviorTreeTab(VisualFlowEditorTab):
    def __init__(self):
        super().__init__()
        self.tree_data = None
        self.current_path = None
        self.node_by_uid = {}
        self.item_by_uid = {}
        self.status_store = VisualFlowStatusStore(self.status_path_key)
        self.node_statuses_by_tree_uid = self.status_store.by_uid
        self.node_statuses_by_tree_path = self.status_store.by_path
        self.updating_selection = False
        self.updating_node_form = False
        self.param_widgets = {}

        self.error_label = BodyLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.add_widget(self.error_label)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.file_list = QListWidget()
        self.tree_widget = QTreeWidget()
        self.tree_widget.setHeaderLabels([self.tr("Node"), self.tr("Type"), self.tr("Status")])
        self.tree_widget.hide()
        self.graph_view = BehaviorTreeGraphView(self)
        self.property_scroll = VisualFlowPropertyPanel(
            show_template_insert=True,
            show_template_preview=False,
            show_last_screenshot=True,
            show_task_header=False,
        )
        self.property_scroll.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.property_panel = self.property_scroll.panel
        self.name_edit = self.property_scroll.task_name_edit
        self.description_edit = self.property_scroll.task_description_edit
        self.visible_in_task_list_check = self.property_scroll.visible_in_task_list_check
        self.selected_node_name_edit = self.property_scroll.node_name_edit
        self.selected_node_type_combo = self.property_scroll.node_type_combo
        self.selected_node_enabled_check = self.property_scroll.node_enabled_check
        self.selected_node_comment_edit = self.property_scroll.node_comment_edit
        self.node_json_edit = self.property_scroll.advanced_json_edit
        self.node_json_edit.setPlaceholderText(self.tr("Select a node to edit its JSON."))
        self.node_form = self.property_scroll.node_form
        self.node_form_layout = self.property_scroll.node_form_layout
        self.param_form = self.property_scroll.param_form
        self.param_form_layout = self.property_scroll.param_form_layout
        self.last_screenshot_label = self.property_scroll.last_screenshot_label
        self.screenshot_preview = self.property_scroll.screenshot_preview
        self.init_canvas_node_toolbar()
        self.node_param_editor = VisualNodeParamEditorModel(
            self,
            self.param_choices,
            self.property_scroll.add_param_row,
            self.property_scroll.clear_param_rows,
            self.update_selected_node_from_form,
            self.on_param_choice_changed,
            "behavior_tree_param_name",
            set_params_visible=self.property_scroll.set_params_visible,
        )
        self.template_combo = self.property_scroll.template_combo
        self.insert_template_button = self.property_scroll.insert_template_button

        self.splitter.addWidget(self.file_list)
        self.splitter.addWidget(self.graph_view)
        self.splitter.addWidget(self.property_scroll)
        self.splitter.setSizes([220, 680, 520])
        self.add_widget(self.splitter, 1)
        QTimer.singleShot(0, self.position_canvas_node_toolbar)

        self.add_child_button.clicked.connect(self.add_child_node)
        self.copy_node_button.clicked.connect(self.copy_selected_node)
        self.remove_node_button.clicked.connect(self.remove_selected_node)
        self.move_up_button.clicked.connect(lambda: self.move_selected_node(-1))
        self.move_down_button.clicked.connect(lambda: self.move_selected_node(1))
        self.insert_template_button.clicked.connect(self.insert_template)
        self.file_list.currentItemChanged.connect(self.load_selected_file)
        self.tree_widget.currentItemChanged.connect(self.load_selected_node)
        self.name_edit.textChanged.connect(self.update_tree_header)
        self.description_edit.textChanged.connect(self.update_tree_header)
        self.visible_in_task_list_check.toggled.connect(self.update_tree_header)
        self.selected_node_name_edit.textChanged.connect(self.update_selected_node_from_form)
        self.selected_node_type_combo.currentNodeTypeChanged.connect(self.on_selected_node_type_changed)
        self.selected_node_enabled_check.toggled.connect(self.update_selected_node_from_form)
        self.selected_node_comment_edit.textChanged.connect(self.update_selected_node_from_form)

        communicate.behavior_tree_node_status.connect(self.on_node_status)
        communicate.behavior_tree_screenshot.connect(self.on_screenshot)
        communicate.task_list_updated.connect(self.reload_file_list)

        self.reload_file_list()
        self.reload_templates()

    def init_canvas_node_toolbar(self):
        self.canvas_node_toolbar = QWidget(self.graph_view)
        self.canvas_node_toolbar.setObjectName("behaviorTreeCanvasNodeToolbar")
        self.canvas_node_toolbar.setStyleSheet("""
            QWidget#behaviorTreeCanvasNodeToolbar {
                background: rgba(32, 35, 39, 214);
                border: 1px solid #4a4f57;
                border-radius: 6px;
            }
        """)
        toolbar_layout = QHBoxLayout(self.canvas_node_toolbar)
        toolbar_layout.setContentsMargins(6, 6, 6, 6)
        toolbar_layout.setSpacing(6)
        self.node_type_combo = NodeTypeDropdown(vf_tr)
        self.node_type_combo.setFixedWidth(150)
        self.add_child_button = self.create_canvas_tool_button(FluentIcon.ADD, vf_tr("Add Child"))
        self.copy_node_button = self.create_canvas_tool_button(FluentIcon.COPY, vf_tr("Copy Node"))
        self.remove_node_button = self.create_canvas_tool_button(FluentIcon.REMOVE, vf_tr("Remove Node"))
        self.move_up_button = self.create_canvas_tool_button(FluentIcon.UP, vf_tr("Move Up"))
        self.move_down_button = self.create_canvas_tool_button(FluentIcon.DOWN, vf_tr("Move Down"))
        self.node_buttons = [
            self.add_child_button,
            self.copy_node_button,
            self.remove_node_button,
            self.move_up_button,
            self.move_down_button,
        ]
        for widget in [
            self.node_type_combo,
            *self.node_buttons,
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

    def tree_folder(self):
        loader = self.behavior_tree_loader()
        if loader:
            return loader.tree_folder
        return os.path.join(os.getcwd(), "ok_tasks", "trees")

    def behavior_tree_loader(self):
        task_manager = getattr(og, "task_manager", None)
        return getattr(task_manager, "behavior_tree_loader", None)

    def flow_chart_loader(self):
        task_manager = getattr(og, "task_manager", None)
        return getattr(task_manager, "flow_chart_loader", None)

    def set_node_type_combo_value(self, combo, node_type):
        combo.set_current_node_type(node_type)

    def reload_file_list(self):
        self.update_error_label()
        selected = self.current_path
        self.file_list.blockSignals(True)
        self.file_list.clear()
        os.makedirs(self.tree_folder(), exist_ok=True)
        paths = [
            os.path.join(self.tree_folder(), name)
            for name in sorted(os.listdir(self.tree_folder()))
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

    def reload_templates(self):
        try:
            from ok.gui.tasks.TemplateTab import load_coco
            names = set()
            rule_names = set()
            feature_set = getattr(og.executor, "feature_set", None)
            if feature_set is not None:
                names.update(getattr(feature_set, "feature_dict", {}).keys())
                rule_names.update(getattr(feature_set, "visual_rule_dict", {}).keys())
                if hasattr(feature_set, "template_names"):
                    names.update(feature_set.template_names())
            coco = load_coco()
            coco_names = {
                category.get("name")
                for category in coco.get("categories", [])
                if category.get("name")
            }
            names.update(coco_names)
            rule_names.update(visual_rule_template_names_from_samples(coco_names))
            self.property_scroll.set_template_choices(template_choice_refs_from_names(names, rule_names))
        except Exception as e:
            logger.error(f"Failed to load behavior tree template list: {e}")

    def behavior_tree_choices(self):
        loader = self.behavior_tree_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        current_path = os.path.normcase(os.path.normpath(self.current_path or ""))
        choices = []
        for task in sorted(tasks_by_path.values(), key=lambda item: item.name):
            tree_path = getattr(task, "tree_path", "")
            if os.path.normcase(os.path.normpath(tree_path)) == current_path:
                continue
            choices.append((self.behavior_tree_label(tree_path), self.relative_tree_path(tree_path)))
        return choices

    def behavior_tree_label(self, tree_path):
        loader = self.behavior_tree_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        for task in tasks_by_path.values():
            if os.path.normcase(os.path.normpath(getattr(task, "tree_path", ""))) == os.path.normcase(
                    os.path.normpath(self.absolute_tree_path(tree_path))
            ):
                return task.name
        return tree_path or ""

    def flow_chart_choices(self):
        loader = self.flow_chart_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        return [
            (task.name, self.relative_flow_path(getattr(task, "flow_path", "")))
            for task in sorted(tasks_by_path.values(), key=lambda item: item.name)
        ]

    def flow_chart_label(self, flow_path):
        loader = self.flow_chart_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", {}) or {}
        for task in tasks_by_path.values():
            if os.path.normcase(os.path.normpath(getattr(task, "flow_path", ""))) == os.path.normcase(
                    os.path.normpath(self.absolute_flow_path(flow_path))
            ):
                return task.name
        return flow_path or ""

    def relative_tree_path(self, tree_path):
        try:
            return os.path.relpath(tree_path, self.tree_folder())
        except ValueError:
            return tree_path

    def absolute_tree_path(self, tree_path):
        if not tree_path:
            return ""
        if os.path.isabs(tree_path):
            return tree_path
        return os.path.join(self.tree_folder(), tree_path)

    def flow_folder(self):
        loader = self.flow_chart_loader()
        if loader:
            return loader.flow_folder
        return os.path.abspath(os.path.join(self.tree_folder(), "..", "flows"))

    def relative_flow_path(self, flow_path):
        try:
            return os.path.relpath(flow_path, self.flow_folder())
        except ValueError:
            return flow_path

    def absolute_flow_path(self, flow_path):
        if not flow_path:
            return ""
        if os.path.isabs(flow_path):
            return flow_path
        return os.path.join(self.flow_folder(), flow_path)

    def load_selected_file(self, current, previous=None):
        if current is None:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            if previous is not None:
                self.file_list.blockSignals(True)
                self.file_list.setCurrentItem(previous)
                self.file_list.blockSignals(False)
            return
        path = current.data(Qt.UserRole)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            ensure_tree_uid(data)
            self.set_tree_data(path, data, reset_view=True)
        except Exception as e:
            logger.error(f"Failed to load behavior tree file {path}: {e}")
            self.notify_error(str(e))

    def set_tree_data(self, path, data, reset_view=None):
        previous_path = self.current_path
        self.current_path = path
        self.tree_data = data
        self.node_by_uid = {}
        self.item_by_uid = {}
        self.property_scroll.load_task_header(
            data.get("name", "") if data else "",
            data.get("description", "") if data else "",
            bool(data.get(VISIBLE_IN_TASK_LIST_KEY, True)) if data else True,
            block_signals=True,
        )
        if reset_view is None:
            reset_view = bool(path) and os.path.normcase(os.path.normpath(path)) != os.path.normcase(os.path.normpath(previous_path or ""))
        self.rebuild_tree_widget(reset_view=reset_view)
        self.apply_cached_node_statuses()
        self.update_run_buttons()
        self.clear_visual_flow_history()

    def capture_visual_flow_history_state(self):
        if not self.tree_data:
            return None
        item = self.tree_widget.currentItem()
        selected_uid = item.data(0, Qt.UserRole) if item else None
        return {
            "path": self.current_path,
            "data": copy.deepcopy(self.tree_data),
            "selected_uid": selected_uid,
        }

    def restore_visual_flow_history_state(self, state):
        if not state:
            return
        self.history_restoring = True
        try:
            self.current_path = state.get("path")
            self.tree_data = copy.deepcopy(state.get("data") or {})
            self.node_by_uid = {}
            self.item_by_uid = {}
            self.property_scroll.load_task_header(
                self.tree_data.get("name", "") if self.tree_data else "",
                self.tree_data.get("description", "") if self.tree_data else "",
                bool(self.tree_data.get(VISIBLE_IN_TASK_LIST_KEY, True)) if self.tree_data else True,
                block_signals=True,
            )
            self.rebuild_tree_widget()
            selected_uid = state.get("selected_uid")
            if selected_uid in self.item_by_uid:
                self.select_node(selected_uid)
            elif self.tree_data and isinstance(self.tree_data.get("root"), dict):
                self.select_node(self.tree_data["root"].get("uid"))
            self.apply_cached_node_statuses()
            self.error_label.hide()
        finally:
            self.history_restoring = False

    def commit_visual_flow_pending_edits(self):
        try:
            self.apply_node_json()
            return True
        except Exception as e:
            self.notify_error(str(e))
            return False

    def rebuild_tree_widget(self, reset_view=False):
        self.tree_widget.clear()
        self.node_by_uid = {}
        self.item_by_uid = {}
        self.property_scroll.set_advanced_json("")
        self.clear_node_form()
        self.graph_view.rebuild(None)
        if not self.tree_data:
            return
        root = self.tree_data.get("root")
        if isinstance(root, dict):
            self.tree_widget.addTopLevelItem(self.create_node_item(root))
            self.tree_widget.expandAll()
            self.graph_view.rebuild(root, reset_view=reset_view)
            self.graph_view.clear_statuses()

    def create_node_item(self, node):
        uid = node.get("uid")
        self.node_by_uid[uid] = node
        item = QTreeWidgetItem([node.get("name", uid), node.get("type", ""), ""])
        item.setData(0, Qt.UserRole, uid)
        self.item_by_uid[uid] = item
        for child in node.get("children") or []:
            item.addChild(self.create_node_item(child))
        return item

    def load_selected_node(self, current, previous=None):
        if self.updating_selection or current is None:
            return
        if previous is not None:
            try:
                self.apply_node_json(previous)
            except Exception as e:
                self.notify_error(str(e))
                self.updating_selection = True
                self.tree_widget.setCurrentItem(previous)
                self.updating_selection = False
                return
        uid = current.data(0, Qt.UserRole)
        self.graph_view.select_uid(uid)
        node = self.node_by_uid.get(uid)
        if node:
            self.update_node_json_from_node(node)
            self.load_node_form(node)
            self.scroll_property_to_top()

    def update_tree_header(self):
        if self.is_current_tree_busy():
            return
        if not self.tree_data:
            return
        header = self.property_scroll.read_task_header()
        if (
                self.tree_data.get("name", "") != header["name"]
                or self.tree_data.get("description", "") != header["description"]
                or bool(self.tree_data.get(VISIBLE_IN_TASK_LIST_KEY, True)) != header["visible_in_task_list"]
        ):
            self.record_visual_flow_history()
        self.tree_data["name"] = header["name"]
        self.tree_data["description"] = header["description"]
        self.tree_data[VISIBLE_IN_TASK_LIST_KEY] = header["visible_in_task_list"]

    def show_visual_flow_info(self):
        if self.is_current_tree_busy() or not self.tree_data:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            return
        dialog = VisualFlowInfoDialog(
            vf_tr("Behavior Tree Info"),
            self.tree_data.get("name", ""),
            self.tree_data.get("description", ""),
            bool(self.tree_data.get(VISIBLE_IN_TASK_LIST_KEY, True)),
            self.window(),
        )
        if not dialog.exec():
            return
        header = dialog.read_header()
        if (
                self.tree_data.get("name", "") != header["name"]
                or self.tree_data.get("description", "") != header["description"]
                or bool(self.tree_data.get(VISIBLE_IN_TASK_LIST_KEY, True)) != header["visible_in_task_list"]
        ):
            self.record_visual_flow_history()
        self.property_scroll.load_task_header(
            header["name"],
            header["description"],
            header["visible_in_task_list"],
            block_signals=True,
        )
        self.tree_data["name"] = header["name"]
        self.tree_data["description"] = header["description"]
        self.tree_data[VISIBLE_IN_TASK_LIST_KEY] = header["visible_in_task_list"]

    def current_node(self):
        item = self.tree_widget.currentItem()
        if not item:
            return None
        return self.node_by_uid.get(item.data(0, Qt.UserRole))

    def clear_node_form(self):
        self.updating_node_form = True
        self.property_scroll.clear_selected_node("sequence")
        self.clear_param_form()
        self.updating_node_form = False

    def load_node_form(self, node):
        self.updating_node_form = True
        self.property_scroll.load_selected_node(
            node,
            "sequence",
            json.dumps(self.clean_node_for_json(node), ensure_ascii=False, indent=2),
        )
        self.set_node_type_combo_value(self.selected_node_type_combo, node.get("type", "sequence"))
        self.updating_node_form = False
        self.rebuild_param_form(node)
        self.scroll_property_to_top()

    def rebuild_param_form(self, node):
        loader = self.behavior_tree_loader()
        registry = loader.registry if loader else None
        self.param_widgets = self.node_param_editor.rebuild(node, registry)

    def clear_param_form(self):
        self.node_param_editor.clear()
        self.param_widgets = self.node_param_editor.param_widgets

    def param_choices(self, spec):
        if spec.value_type == "template":
            return self.property_scroll.template_choices()
        if spec.value_type == "screen":
            screens = self.tree_data.get("screens") or {} if self.tree_data else {}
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

    def update_selected_node_from_form(self):
        if self.updating_node_form or self.is_current_tree_busy():
            return
        node = self.current_node()
        if not node:
            return
        if getattr(self, "_skip_next_history_record", False):
            self._skip_next_history_record = False
        else:
            self.record_visual_flow_history()
        header = self.property_scroll.read_selected_node_header()
        node["name"] = header["name"]
        node["type"] = header["type"]
        if header["enabled"]:
            node.pop("enabled", None)
        else:
            node["enabled"] = False
        node["comment"] = header["comment"]
        self.node_param_editor.write_to_node(node, self.notify_error)
        self.refresh_selected_node_after_form_change(node)

    def on_selected_node_type_changed(self, node_type):
        if self.updating_node_form or self.is_current_tree_busy():
            return
        node = self.current_node()
        if not node:
            return
        self.record_visual_flow_history()
        self._skip_next_history_record = True
        node["type"] = node_type
        if node_type in {"selector", "sequence", "repeat_until", "retry", "timeout"}:
            node.setdefault("children", [])
        else:
            node.pop("children", None)
        node.setdefault("params", {})
        self.updating_node_form = True
        self.rebuild_param_form(node)
        self.updating_node_form = False
        self.update_selected_node_from_form()

    def on_param_choice_changed(self):
        if self.updating_node_form or self.is_current_tree_busy():
            return
        node = self.current_node()
        if not node:
            return
        sender = self.sender()
        param_name = self.node_param_editor.param_name_from_sender(sender)
        self.update_selected_node_from_form()
        if node.get("type") in {"action", "condition"} and param_name in {"action", "condition"}:
            uid = node.get("uid")
            QTimer.singleShot(0, lambda: self.rebuild_param_form_for_node(uid))

    def rebuild_param_form_for_node(self, uid):
        node = self.current_node()
        if not node or node.get("uid") != uid:
            return
        self.updating_node_form = True
        self.rebuild_param_form(node)
        self.updating_node_form = False
        self.update_node_json_from_node(node)

    def refresh_selected_node_after_form_change(self, node):
        item = self.tree_widget.currentItem()
        if item:
            item.setText(0, node.get("name", node.get("uid", "")))
            item.setText(1, node.get("type", ""))
        graph_item = self.graph_view.node_items.get(node.get("uid"))
        if graph_item:
            graph_item.title_item.setPlainText(node.get("name", node.get("uid", "")))
            params = node.get("params") or {}
            detail = node.get("type", "")
            if params.get("action"):
                detail = f"{detail}: {params.get('action')}"
            elif params.get("condition"):
                detail = f"{detail}: {params.get('condition')}"
            elif node.get("type") == "subtree" and params.get("tree_path"):
                detail = f"{detail}: {self.behavior_tree_label(params.get('tree_path'))}"
            elif node.get("type") == "run_flow_chart" and params.get("flow_path"):
                detail = f"{detail}: {self.flow_chart_label(params.get('flow_path'))}"
            graph_item.detail_item.setPlainText(detail)
        self.update_node_json_from_node(node)

    def update_node_json_from_node(self, node):
        self.property_scroll.set_advanced_json(
            json.dumps(self.clean_node_for_json(node), ensure_ascii=False, indent=2),
            block_signals=True,
        )

    def clean_node_for_json(self, node):
        if isinstance(node, dict):
            return {
                key: self.clean_node_for_json(value)
                for key, value in node.items()
                if not str(key).startswith("_")
            }
        if isinstance(node, list):
            return [self.clean_node_for_json(item) for item in node]
        return node

    def scroll_property_to_top(self):
        QTimer.singleShot(0, lambda: self.property_scroll.verticalScrollBar().setValue(0))

    def apply_node_json(self, item=None):
        if self.is_current_tree_busy():
            return
        if item is None:
            item = self.tree_widget.currentItem()
        if not item:
            return
        uid = item.data(0, Qt.UserRole)
        old_node = self.node_by_uid.get(uid)
        if not old_node:
            return
        try:
            new_node = json.loads(self.property_scroll.read_advanced_json() or "{}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Selected node JSON is invalid: {e}")
        if not isinstance(new_node, dict):
            raise ValueError("Selected node JSON must be an object")
        new_node["uid"] = uid
        if old_node != new_node:
            self.record_visual_flow_history()
        old_node.clear()
        old_node.update(new_node)
        if item == self.tree_widget.currentItem():
            self.load_node_form(old_node)

    def default_node(self, node_type):
        node_type_spec = behavior_tree_node_type_spec(node_type)
        default_name = self.tr(node_type_spec.label) if node_type_spec else node_type
        node = {
            "uid": str(uuid.uuid4()),
            "type": node_type,
            "name": default_name,
            "comment": "",
        }
        if node_type in {"selector", "sequence"}:
            node["children"] = []
        elif node_type == "condition":
            node["params"] = {"condition": "templates_visible", "templates": []}
        elif node_type == "action":
            node["params"] = {"action": "drag_relative", "from_x": 0.5, "from_y": 0.8, "to_x": 0.5, "to_y": 0.2}
        elif node_type == "repeat_until":
            node["params"] = {"until": "success", "max_times": 3, "interval": 1}
            node["children"] = []
        elif node_type == "retry":
            node["params"] = {"times": 3, "interval": 1}
            node["children"] = []
        elif node_type == "timeout":
            node["params"] = {"seconds": 10, "interval": 0.5}
            node["children"] = []
        elif node_type == "wait":
            node["params"] = {"seconds": 1}
        elif node_type == "screenshot":
            node["params"] = {"name": "behavior_tree_screenshot"}
        elif node_type == "subtree":
            choices = self.behavior_tree_choices()
            node["params"] = {"tree_path": choices[0][1] if choices else ""}
        elif node_type == "run_flow_chart":
            choices = self.flow_chart_choices()
            node["params"] = {"flow_path": choices[0][1] if choices else ""}
        return node

    def add_child_node(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        if not self.tree_data:
            return
        item = self.tree_widget.currentItem()
        if item is None:
            item = self.tree_widget.topLevelItem(0)
        if item is None:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            return
        uid = item.data(0, Qt.UserRole)
        parent_node = self.node_by_uid.get(uid)
        if parent_node is None:
            return
        self.record_visual_flow_history()
        child = self.default_node(self.node_type_combo.current_node_type())
        parent_node.setdefault("children", []).append(child)
        self.history_restoring = True
        try:
            self.rebuild_tree_widget()
            self.select_node(child["uid"])
        finally:
            self.history_restoring = False

    def remove_selected_node(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        item = self.tree_widget.currentItem()
        if item is None or item.parent() is None:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            return
        uid = item.data(0, Qt.UserRole)
        parent_node = self.find_parent_node(uid)
        if not parent_node:
            return
        self.record_visual_flow_history()
        parent_node["children"] = [
            child for child in parent_node.get("children", [])
            if child.get("uid") != uid
        ]
        self.history_restoring = True
        try:
            self.rebuild_tree_widget()
            self.select_node(parent_node.get("uid"))
        finally:
            self.history_restoring = False

    def copy_selected_node(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        item = self.tree_widget.currentItem()
        if item is None:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            return
        uid = item.data(0, Qt.UserRole)
        node = self.node_by_uid.get(uid)
        if node is None:
            return
        self.record_visual_flow_history()
        new_node = copy.deepcopy(node)
        self.regenerate_node_uids(new_node)
        new_node["name"] = f"{new_node.get('name', new_node.get('type', 'node'))} Copy"
        parent_node = self.find_parent_node(uid)
        if parent_node is None:
            self.tree_data["root"] = new_node
        else:
            children = parent_node.setdefault("children", [])
            index = next((i for i, child in enumerate(children) if child.get("uid") == uid), len(children) - 1)
            children.insert(index + 1, new_node)
        self.history_restoring = True
        try:
            self.rebuild_tree_widget()
            self.select_node(new_node["uid"])
        finally:
            self.history_restoring = False

    def move_selected_node(self, direction):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        item = self.tree_widget.currentItem()
        if item is None or item.parent() is None:
            return
        try:
            self.apply_node_json()
        except Exception as e:
            self.notify_error(str(e))
            return
        uid = item.data(0, Qt.UserRole)
        parent_node = self.find_parent_node(uid)
        if not parent_node:
            return
        children = parent_node.get("children", [])
        index = next((i for i, child in enumerate(children) if child.get("uid") == uid), -1)
        new_index = index + direction
        if index < 0 or new_index < 0 or new_index >= len(children):
            return
        self.record_visual_flow_history()
        children[index], children[new_index] = children[new_index], children[index]
        self.history_restoring = True
        try:
            self.rebuild_tree_widget()
            self.select_node(uid)
        finally:
            self.history_restoring = False

    def find_parent_node(self, child_uid):
        def visit(node):
            for child in node.get("children") or []:
                if child.get("uid") == child_uid:
                    return node
                found = visit(child)
                if found:
                    return found
            return None

        if not self.tree_data or not isinstance(self.tree_data.get("root"), dict):
            return None
        return visit(self.tree_data["root"])

    def select_node(self, uid):
        item = self.item_by_uid.get(uid)
        if item:
            self.tree_widget.setCurrentItem(item)
            self.tree_widget.scrollToItem(item)
        self.graph_view.select_uid(uid)

    def open_child_visual_flow(self, uid):
        reference = self.child_visual_flow_reference(self.node_by_uid.get(uid))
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
        if node_type == "subtree" and params.get("tree_path"):
            return FLOW_TYPE_BEHAVIOR_TREE, self.absolute_tree_path(params.get("tree_path"))
        if node_type == "run_flow_chart" and params.get("flow_path"):
            return FLOW_TYPE_FLOW_CHART, self.absolute_flow_path(params.get("flow_path"))
        return None

    def insert_template(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        template = self.property_scroll.current_template()
        if not template:
            return
        try:
            node = json.loads(self.property_scroll.read_advanced_json() or "{}")
            params = node.setdefault("params", {})
            params["template"] = template
            self.property_scroll.set_advanced_json(json.dumps(node, ensure_ascii=False, indent=2))
        except Exception as e:
            self.notify_error(str(e))

    def create_tree(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        os.makedirs(self.tree_folder(), exist_ok=True)
        base_name = "behavior_tree"
        index = 1
        while True:
            path = os.path.join(self.tree_folder(), f"{base_name}_{index}.json")
            if not os.path.exists(path):
                break
            index += 1
        data = create_default_behavior_tree(f"行为树任务 {index}")
        self.write_tree(path, data)
        self.current_path = path
        task_manager = getattr(og, "task_manager", None)
        if task_manager:
            task_manager.refresh_behavior_tree_tasks()
        self.reload_file_list()
        self.select_path(path)

    def create_visual_flow(self):
        self.create_tree()

    def copy_tree(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        if not self.tree_data:
            return
        source_name = os.path.splitext(os.path.basename(self.current_path))[0]
        index = 1
        while True:
            path = os.path.join(self.tree_folder(), f"{source_name}_copy_{index}.json")
            if not os.path.exists(path):
                break
            index += 1
        data = copy.deepcopy(self.tree_data)
        self.regenerate_uids(data)
        data["name"] = f"{data.get('name', source_name)} Copy"
        self.write_tree(path, data)
        self.current_path = path
        task_manager = getattr(og, "task_manager", None)
        if task_manager:
            task_manager.refresh_behavior_tree_tasks()
        self.reload_file_list()
        self.select_path(path)

    def copy_visual_flow(self):
        self.copy_tree()

    def delete_tree(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return
        if not self.current_path:
            return
        w = MessageBox(self.tr("Delete Behavior Tree"), os.path.basename(self.current_path), self.window())
        if not w.exec():
            return
        path = self.current_path
        if os.path.exists(path):
            os.remove(path)
        task_manager = getattr(og, "task_manager", None)
        if task_manager:
            task_manager.refresh_behavior_tree_tasks()
        self.current_path = None
        self.reload_file_list()

    def delete_visual_flow(self):
        self.delete_tree()

    def save_tree(self):
        if self.is_current_tree_busy():
            self.notify_error(self.tr("Stop the task before editing the behavior tree."))
            return False
        if not self.tree_data or not self.current_path:
            return False
        try:
            self.apply_node_json()
            ensure_tree_uid(self.tree_data)
            loader = self.behavior_tree_loader()
            registry = loader.registry if loader else None
            validate_behavior_tree(self.tree_data, registry)
            self.write_tree(self.current_path, self.tree_data)
            task_manager = getattr(og, "task_manager", None)
            if task_manager:
                task_manager.refresh_behavior_tree_tasks()
            self.set_tree_data(self.current_path, self.tree_data)
            return True
        except Exception as e:
            logger.error(f"Failed to save behavior tree {self.current_path}: {e}")
            self.notify_error(str(e))
            return False

    def save_visual_flow(self):
        return self.save_tree()

    def refresh_tasks(self):
        task_manager = getattr(og, "task_manager", None)
        if task_manager:
            task_manager.refresh_behavior_tree_tasks()
        self.reload_file_list()
        self.reload_templates()

    def refresh_visual_flows(self):
        self.refresh_tasks()

    def run_selected_tree(self):
        self.run_selected_task()

    def current_tree_task(self):
        return self.current_visual_flow_task()

    def current_visual_flow_task(self):
        if not self.current_path:
            return None
        loader = self.behavior_tree_loader()
        tasks_by_path = getattr(loader, "tasks_by_path", None)
        if not tasks_by_path:
            return None
        return tasks_by_path.get(os.path.normpath(self.current_path))

    def stop_running_tree(self):
        self.stop_running_task()

    def is_current_tree_busy(self):
        return self.is_current_visual_flow_busy()

    def set_editor_enabled(self, enabled):
        super().set_editor_enabled(enabled)
        self.property_scroll.set_panel_editor_enabled(enabled)
        self.node_param_editor.set_widgets_enabled(enabled)
        for widget in [
            self.canvas_node_toolbar,
            self.node_type_combo,
            self.add_child_button,
            self.copy_node_button,
            self.remove_node_button,
            self.move_up_button,
            self.move_down_button,
        ]:
            widget.setEnabled(enabled)

    def write_tree(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")

    def select_path(self, path):
        norm_path = os.path.normpath(path)
        for index in range(self.file_list.count()):
            item = self.file_list.item(index)
            if os.path.normpath(item.data(Qt.UserRole)) == norm_path:
                self.file_list.setCurrentItem(item)
                return

    def regenerate_uids(self, data):
        data["uid"] = str(uuid.uuid4())

        def visit(node):
            node["uid"] = str(uuid.uuid4())
            for child in node.get("children") or []:
                visit(child)

        if isinstance(data.get("root"), dict):
            visit(data["root"])

    def regenerate_node_uids(self, node):
        node["uid"] = str(uuid.uuid4())
        for child in node.get("children") or []:
            self.regenerate_node_uids(child)

    def on_node_status(self, task, event):
        visual_flow_type = event.get(VISUAL_FLOW_TYPE_KEY)
        if visual_flow_type and visual_flow_type != FLOW_TYPE_BEHAVIOR_TREE:
            return
        if not self.status_store.update(event):
            return
        if not self.tree_data:
            return
        if not self.status_store.matches(event, self.tree_data.get("uid"), self.current_path):
            return
        uid = event_node_uid(event)
        status = event.get("status", "")
        if uid == self.tree_data.get("root", {}).get("uid") and status == "running":
            self.clear_node_statuses()
        self.apply_cached_node_statuses()
        item = self.item_by_uid.get(uid)
        if item:
            self.tree_widget.scrollToItem(item)

    def cache_node_status(self, tree_uid, node_uid, event):
        event = dict(event)
        event.setdefault("tree_uid", tree_uid)
        event.setdefault("node_uid", node_uid)
        self.status_store.update(event)

    def cache_node_status_by_path(self, tree_path, node_uid, event):
        event = dict(event)
        event.setdefault("tree_path", tree_path)
        event.setdefault("node_uid", node_uid)
        self.status_store.update(event)

    def status_path_key(self, path):
        if not path:
            return ""
        loader = self.behavior_tree_loader()
        if loader is not None and hasattr(loader, "tree_path_key"):
            try:
                return loader.tree_path_key(path)
            except Exception:
                logger.debug(f"Failed to normalize behavior tree path with loader: {path}", exc_info=True)
        if not os.path.isabs(path):
            path = os.path.join(self.tree_folder(), path)
        return os.path.normcase(os.path.normpath(path))

    def apply_cached_node_statuses(self):
        if not self.tree_data:
            return
        statuses = self.status_store.statuses_for(self.tree_data.get("uid"), self.current_path)
        self.clear_node_statuses()
        for uid, status in statuses.items():
            self.apply_node_status_to_views(uid, status, scroll=False)

    def apply_node_status_to_views(self, uid, status, scroll=True):
        item = self.item_by_uid.get(uid)
        if item:
            item.setText(2, status)
            color = {
                "running": QColor("#f2c94c"),
                "success": QColor("#27ae60"),
                "failure": QColor("#eb5757"),
                "error": QColor("#eb5757"),
                "skipped": QColor("#8a8a8a"),
            }.get(status, QColor("#ffffff"))
            for column in range(3):
                item.setBackground(column, color)
            if scroll:
                self.tree_widget.scrollToItem(item)
        self.graph_view.set_node_status(uid, status)

    def clear_node_statuses(self):
        for item in self.item_by_uid.values():
            item.setText(2, "")
            for column in range(3):
                item.setData(column, Qt.BackgroundRole, None)
        self.graph_view.clear_statuses()

    def on_screenshot(self, task, name, frame):
        if self.tree_data and getattr(task, "tree_uid", None) == self.tree_data.get("uid"):
            self.property_scroll.set_last_screenshot_name(name)
            self.set_screenshot_preview(frame)

    def set_screenshot_preview(self, frame):
        if frame is None:
            self.property_scroll.set_screenshot_pixmap(None)
            return
        height, width = frame.shape[:2]
        if len(frame.shape) == 2:
            image = QImage(frame.data, width, height, frame.strides[0], QImage.Format_Grayscale8)
        else:
            rgb = frame[:, :, :3][:, :, ::-1].copy()
            image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(image.copy())
        self.property_scroll.set_screenshot_pixmap(
            pixmap.scaled(360, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def notify_error(self, message):
        from ok.gui.util.app import show_info_bar
        show_info_bar(self.window(), message, title=self.tr("Error"), error=True)

    def update_error_label(self):
        loader = self.behavior_tree_loader()
        errors = getattr(loader, "errors", {})
        if not errors:
            self.error_label.hide()
            self.error_label.setText("")
            return
        lines = [self.tr("Behavior tree load errors:")]
        for path, message in sorted(errors.items()):
            lines.append(f"{os.path.basename(path)}: {message}")
        self.error_label.setText("\n".join(lines))
        self.error_label.show()

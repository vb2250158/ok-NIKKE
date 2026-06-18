import json
import json
import os

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import SearchLineEdit

from ok.gui.Communicate import communicate
from ok.gui.tasks.BehaviorTreeTab import BehaviorTreeTab
from ok.gui.visual_flow.flow_chart_tab import FlowChartTab
from ok.gui.widget.Tab import Tab
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART


PATH_ROLE = Qt.UserRole
FLOW_TYPE_ROLE = Qt.UserRole + 1
SEARCH_TEXT_ROLE = Qt.UserRole + 2
GROUP_TITLE_ROLE = Qt.UserRole + 3


class VisualFlowTab(Tab):
    """Unified visual-flow workspace for flow charts and behavior trees."""

    def __init__(self):
        super().__init__()
        self.updating_resource_tree = False
        self.flow_chart_tab = FlowChartTab()
        self.behavior_tree_tab = BehaviorTreeTab()
        self.flow_chart_tab.visual_flow_navigator = self
        self.behavior_tree_tab.visual_flow_navigator = self
        self.editors = {
            FLOW_TYPE_FLOW_CHART: self.flow_chart_tab,
            FLOW_TYPE_BEHAVIOR_TREE: self.behavior_tree_tab,
        }
        self.init_content()
        self.connect_signals()
        self.reload_resource_tree()

    def init_content(self):
        self.splitter = QSplitter(Qt.Horizontal)
        self.resource_panel = QWidget()
        self.resource_layout = QVBoxLayout(self.resource_panel)
        self.resource_layout.setContentsMargins(0, 0, 0, 0)
        self.resource_layout.setSpacing(6)
        self.search_edit = SearchLineEdit()
        self.search_edit.setPlaceholderText(self.tr("Search visual flows..."))
        self.resource_tree = QTreeWidget()
        self.resource_tree.setHeaderHidden(True)
        self.resource_tree.setMinimumWidth(220)
        self.resource_tree.setUniformRowHeights(True)
        self.apply_resource_typography()
        self.resource_layout.addWidget(self.search_edit)
        self.resource_layout.addWidget(self.resource_tree, 1)

        self.editor_stack = QStackedWidget()
        self.editor_stack.addWidget(self.flow_chart_tab)
        self.editor_stack.addWidget(self.behavior_tree_tab)

        for editor in self.editors.values():
            editor.file_list.hide()

        self.splitter.addWidget(self.resource_panel)
        self.splitter.addWidget(self.editor_stack)
        self.splitter.setSizes([260, 980])
        self.add_widget(self.splitter, 1)

    def apply_resource_typography(self):
        tree_font = QFont(self.resource_tree.font())
        tree_font.setPointSize(max(tree_font.pointSize() + 1, 11))
        self.resource_tree.setFont(tree_font)
        search_font = QFont(self.search_edit.font())
        search_font.setPointSize(max(search_font.pointSize() + 1, 11))
        self.search_edit.setFont(search_font)
        self.search_edit.setMinimumHeight(34)
        self.resource_tree.setStyleSheet("""
            QTreeWidget::item {
                padding: 4px 2px;
            }
        """)

    def connect_signals(self):
        self.search_edit.textChanged.connect(self.apply_resource_filter)
        self.resource_tree.currentItemChanged.connect(self.on_resource_selected)
        communicate.task_list_updated.connect(self.reload_resource_tree)
        for editor in self.editors.values():
            for button in [
                editor.new_button,
                editor.copy_button,
                editor.delete_button,
                editor.save_button,
                editor.refresh_button,
            ]:
                button.clicked.connect(self.schedule_resource_tree_reload)

    def schedule_resource_tree_reload(self):
        QTimer.singleShot(0, self.reload_resource_tree)

    def reload_resource_tree(self):
        if self.updating_resource_tree:
            return
        self.updating_resource_tree = True
        selected_type, selected_path = self.current_editor_selection()
        self.resource_tree.blockSignals(True)
        self.resource_tree.clear()

        flow_parent = self.add_group(self.tr("流程图"), FLOW_TYPE_FLOW_CHART, selected_type, selected_path)
        tree_parent = self.add_group(self.tr("行为树"), FLOW_TYPE_BEHAVIOR_TREE, selected_type, selected_path)
        flow_parent.setExpanded(True)
        tree_parent.setExpanded(True)
        self.apply_resource_filter()

        self.resource_tree.blockSignals(False)
        self.updating_resource_tree = False
        if self.resource_tree.currentItem() is None:
            self.select_first_resource()
        else:
            self.on_resource_selected(self.resource_tree.currentItem(), None)

    def add_group(self, title, flow_type, selected_type, selected_path):
        parent = QTreeWidgetItem([title])
        parent.setData(0, FLOW_TYPE_ROLE, flow_type)
        parent.setData(0, GROUP_TITLE_ROLE, title)
        group_font = QFont(self.resource_tree.font())
        group_font.setBold(True)
        parent.setFont(0, group_font)
        self.resource_tree.addTopLevelItem(parent)
        editor = self.editors[flow_type]
        for index in range(editor.file_list.count()):
            source_item = editor.file_list.item(index)
            path = source_item.data(PATH_ROLE)
            name = self.resource_name(path, source_item.text())
            type_label = self.flow_type_label(flow_type)
            file_name = os.path.basename(path or source_item.text())
            item = QTreeWidgetItem([f"{type_label} - {name}"])
            item.setData(0, PATH_ROLE, path)
            item.setData(0, FLOW_TYPE_ROLE, flow_type)
            item.setData(0, SEARCH_TEXT_ROLE, self.resource_search_text(type_label, name, file_name, path))
            item.setToolTip(0, f"{type_label} - {name}\n{file_name}\n{path}")
            parent.addChild(item)
            if self.is_same_resource(flow_type, path, selected_type, selected_path):
                self.resource_tree.setCurrentItem(item)
        return parent

    def apply_resource_filter(self):
        query = self.search_edit.text().strip().lower()
        for index in range(self.resource_tree.topLevelItemCount()):
            parent = self.resource_tree.topLevelItem(index)
            visible_count = 0
            total_count = parent.childCount()
            for child_index in range(total_count):
                child = parent.child(child_index)
                search_text = child.data(0, SEARCH_TEXT_ROLE) or ""
                visible = not query or query in search_text
                child.setHidden(not visible)
                if visible:
                    visible_count += 1
            parent.setHidden(query != "" and visible_count == 0)
            title = parent.data(0, GROUP_TITLE_ROLE) or parent.text(0)
            if query:
                parent.setText(0, f"{title} ({visible_count}/{total_count})")
            else:
                parent.setText(0, f"{title} ({total_count})")
        current = self.resource_tree.currentItem()
        if current is not None and current.isHidden():
            self.select_first_resource()

    def select_first_resource(self):
        for index in range(self.resource_tree.topLevelItemCount()):
            parent = self.resource_tree.topLevelItem(index)
            if parent.isHidden():
                continue
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                if not child.isHidden():
                    self.resource_tree.setCurrentItem(child)
                    return

    def on_resource_selected(self, current, previous):
        if current is None:
            return
        path = current.data(0, PATH_ROLE)
        flow_type = current.data(0, FLOW_TYPE_ROLE)
        if not path:
            editor = self.editors.get(flow_type)
            if editor:
                self.editor_stack.setCurrentWidget(editor)
            current.setExpanded(not current.isExpanded())
            return
        editor = self.editors.get(flow_type)
        if not editor:
            return
        self.editor_stack.setCurrentWidget(editor)
        editor.select_path(path)

    def open_resource(self, flow_type, path):
        editor = self.editors.get(flow_type)
        if not editor or not path:
            return False
        absolute_path = os.path.normpath(path)
        if not os.path.isabs(absolute_path):
            return False
        if not os.path.exists(absolute_path):
            return False
        editor.reload_file_list()
        item = self.find_resource_item(flow_type, absolute_path)
        if item is None:
            self.reload_resource_tree()
            item = self.find_resource_item(flow_type, absolute_path)
        if item is None:
            return False
        self.resource_tree.setCurrentItem(item)
        return True

    def find_resource_item(self, flow_type, path):
        norm_path = os.path.normcase(os.path.normpath(path))
        for index in range(self.resource_tree.topLevelItemCount()):
            parent = self.resource_tree.topLevelItem(index)
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                child_path = child.data(0, PATH_ROLE)
                if child.data(0, FLOW_TYPE_ROLE) == flow_type and child_path:
                    if os.path.normcase(os.path.normpath(child_path)) == norm_path:
                        return child
        return None

    def current_editor_selection(self):
        editor = self.editor_stack.currentWidget() if hasattr(self, "editor_stack") else None
        if editor is self.flow_chart_tab and self.flow_chart_tab.flow_data:
            return FLOW_TYPE_FLOW_CHART, self.flow_chart_tab.flow_data.path
        if editor is self.behavior_tree_tab:
            return FLOW_TYPE_BEHAVIOR_TREE, self.behavior_tree_tab.current_path
        if self.flow_chart_tab.flow_data and self.flow_chart_tab.flow_data.path:
            return FLOW_TYPE_FLOW_CHART, self.flow_chart_tab.flow_data.path
        return FLOW_TYPE_BEHAVIOR_TREE, self.behavior_tree_tab.current_path

    def flow_type_label(self, flow_type):
        if flow_type == FLOW_TYPE_FLOW_CHART:
            return self.tr("流程图")
        if flow_type == FLOW_TYPE_BEHAVIOR_TREE:
            return self.tr("行为树")
        return str(flow_type or "")

    @staticmethod
    def resource_name(path, fallback):
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as file:
                    data = json.load(file)
                name = data.get("name")
                if name:
                    return str(name)
            except Exception:
                pass
        return os.path.splitext(str(fallback or ""))[0]

    @staticmethod
    def resource_search_text(type_label, name, file_name, path):
        return " ".join([
            str(type_label or ""),
            str(name or ""),
            str(file_name or ""),
            str(path or ""),
        ]).lower()

    @staticmethod
    def is_same_resource(flow_type, path, selected_type, selected_path):
        if flow_type != selected_type or not path or not selected_path:
            return False
        return os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(selected_path))

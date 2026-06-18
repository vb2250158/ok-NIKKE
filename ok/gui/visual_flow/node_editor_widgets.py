import json

from PySide6.QtCore import QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from qfluentwidgets import FluentIcon, PushButton

from ok.gui.widget.TemplateChoice import (
    populate_template_combo,
    set_template_combo_current_value,
    template_value_from_combo_choice,
)
from ok.gui.widget.ComboBoxUtil import make_combo_searchable
from ok.task.behavior_tree import BehaviorTreeNodeTypeSpec, behavior_tree_node_type_specs
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART


class TemplateListEditor(QWidget):
    def __init__(self, choices, values, changed_callback, add_text, remove_text):
        super().__init__()
        self.choices = list(choices or [])
        self.changed_callback = changed_callback
        self.remove_text = remove_text
        self.rows = []
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(6)
        self.rows_layout = QVBoxLayout()
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(4)
        self.layout.addLayout(self.rows_layout)
        self.add_button = PushButton(FluentIcon.ADD, add_text)
        self.add_button.clicked.connect(lambda: self.add_row(""))
        self.layout.addWidget(self.add_button)
        values = values if isinstance(values, list) else []
        for value in values:
            self.add_row(value, emit=False)
        if not self.rows:
            self.add_row("", emit=False)

    def add_row(self, value="", emit=True):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)
        combo = QComboBox()
        combo.setProperty("visual_value_type", "template")
        make_combo_searchable(combo)
        populate_template_combo(combo, self.choices, "规则模板：由同名前缀的下划线样本自动合成")
        set_template_combo_current_value(combo, value)
        remove_button = PushButton(FluentIcon.REMOVE, self.remove_text)
        remove_button.clicked.connect(lambda: self.remove_row(row))
        combo.currentTextChanged.connect(self.changed_callback)
        row_layout.addWidget(combo, 1)
        row_layout.addWidget(remove_button)
        self.rows_layout.addWidget(row)
        self.rows.append((row, combo))
        if emit:
            self.changed_callback()

    def remove_row(self, row):
        if len(self.rows) <= 1:
            self.rows[0][1].setCurrentText("")
            self.changed_callback()
            return
        self.rows = [(row_widget, combo) for row_widget, combo in self.rows if row_widget is not row]
        self.rows_layout.removeWidget(row)
        row.deleteLater()
        self.changed_callback()

    def values(self):
        return [
            value
            for _, combo in self.rows
            for value in [template_value_from_combo_choice(combo)]
            if value
        ]


class NodeTypeDropdown(QWidget):
    currentNodeTypeChanged = Signal(str)

    def __init__(self, translate, parent=None, allowed_node_types=None, extra_specs=None):
        super().__init__(parent)
        self.translate = translate
        self.specs = list(behavior_tree_node_type_specs()) + list(extra_specs or [])
        if allowed_node_types:
            allowed_node_types = set(allowed_node_types)
            self.specs = [spec for spec in self.specs if spec.node_type in allowed_node_types]
        self.current_type = self.specs[0].node_type if self.specs else ""
        self.button = QToolButton()
        self.button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.button.setPopupMode(QToolButton.MenuButtonPopup)
        self.button.setArrowType(Qt.DownArrow)
        self.button.setMinimumHeight(32)
        self.button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.button.clicked.connect(self.show_menu)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_current_node_type(self.current_type, emit=False)

    def current_node_type(self):
        return self.current_type

    def set_current_node_type(self, node_type, emit=False):
        if not node_type:
            return
        old_type = self.current_type
        self.current_type = node_type
        spec = self.spec_by_type(node_type)
        if spec:
            self.button.setText(f"{self.translate(spec.category)} / {self.translate(spec.label)}")
        else:
            self.button.setText(node_type)
        if emit and old_type != node_type:
            self.currentNodeTypeChanged.emit(node_type)

    def is_searchable(self):
        return True

    def spec_by_type(self, node_type):
        return next((spec for spec in self.specs if spec.node_type == node_type), None)

    def show_menu(self):
        menu = QMenu(self)
        search = QLineEdit(menu)
        search.setPlaceholderText(self.translate("Search"))
        search_action = QWidgetAction(menu)
        search_action.setDefaultWidget(search)
        menu.addAction(search_action)
        menu.addSeparator()

        category_records = []
        categories = {}
        for spec in self.specs:
            categories.setdefault(spec.category, []).append(spec)
        for category, specs in categories.items():
            sub_menu = menu.addMenu(self.translate(category))
            child_actions = []
            for spec in specs:
                action = sub_menu.addAction(self.translate(spec.label))
                action.setData(spec.node_type)
                action.triggered.connect(lambda checked=False, value=spec.node_type: self.set_current_node_type(value, emit=True))
                child_actions.append(action)
            category_records.append((sub_menu.menuAction(), child_actions))

        def apply_filter(text):
            lowered = text.strip().lower()
            for category_action, child_actions in category_records:
                any_visible = False
                for action in child_actions:
                    haystack = f"{action.text()} {action.data()}".lower()
                    visible = not lowered or lowered in haystack
                    action.setVisible(visible)
                    any_visible = any_visible or visible
                category_action.setVisible(any_visible)

        search.textChanged.connect(apply_filter)
        QTimer.singleShot(0, search.setFocus)
        menu.exec(self.button.mapToGlobal(QPoint(0, self.button.height())))


def flow_chart_node_type_specs():
    allowed_node_types = {
        "start",
        "end",
        "condition",
        "action",
        "wait",
        "screenshot",
        "subtree",
        "run_behavior_tree",
        "run_flow_chart",
        "subflow",
        "flow_choice",
    }
    return {
        "allowed_node_types": allowed_node_types,
        "extra_specs": [
            BehaviorTreeNodeTypeSpec("start", "Flow Chart Node", "Start"),
            BehaviorTreeNodeTypeSpec("end", "Flow Chart Node", "End"),
            BehaviorTreeNodeTypeSpec("flow_choice", "Flow Chart Node", "Flow Choice"),
        ],
    }


def create_visual_node_param_widget(
        owner,
        spec,
        value,
        choices,
        changed_callback,
        choice_changed_callback=None,
        param_property_name="visual_flow_param_name",
):
    value_type = spec.value_type
    if value_type == "bool":
        widget = QCheckBox()
        widget.setChecked(bool(value))
        widget.toggled.connect(changed_callback)
        return widget
    if value_type == "int":
        widget = QLineEdit()
        widget.setProperty("visual_value_type", "int")
        widget.setValidator(QIntValidator(-999999, 999999, widget))
        widget.setText("" if value is None else str(int(value or 0)))
        widget.textChanged.connect(changed_callback)
        return widget
    if value_type == "float":
        widget = QLineEdit()
        widget.setProperty("visual_value_type", "float")
        validator = QDoubleValidator(-999999.0, 999999.0, 6, widget)
        validator.setNotation(QDoubleValidator.StandardNotation)
        widget.setValidator(validator)
        widget.setText("" if value is None else f"{float(value or 0):g}")
        widget.textChanged.connect(changed_callback)
        return widget
    if value_type in {"choice", "template", "screen", FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART}:
        widget = QComboBox()
        widget.setProperty(param_property_name, spec.name)
        widget.setProperty("visual_value_type", value_type)
        make_combo_searchable(widget)
        has_item_data = False
        if value_type == "template":
            populate_template_combo(widget, choices, "规则模板：由同名前缀的下划线样本自动合成")
            set_template_combo_current_value(widget, value)
        else:
            for item in choices:
                if isinstance(item, tuple) and len(item) == 2:
                    widget.addItem(str(item[0]), item[1])
                    has_item_data = True
                else:
                    widget.addItem(str(item))
            index = widget.findData(value) if has_item_data or value_type in {FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART} else widget.findText(str(value))
            if value in (None, ""):
                index = -1
            if value not in (None, "") and index < 0:
                widget.addItem(str(value), value if has_item_data or value_type in {FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART} else None)
                index = widget.count() - 1
            if index >= 0:
                widget.setCurrentIndex(index)
        widget.currentTextChanged.connect(choice_changed_callback or changed_callback)
        return widget
    if value_type == "template_list":
        return TemplateListEditor(
            choices,
            value,
            changed_callback,
            owner.tr("Add Template"),
            owner.tr("Remove"),
        )
    if value_type == "json":
        widget = QPlainTextEdit()
        widget.setMaximumHeight(72)
        widget.setPlainText("" if value is None else json.dumps(value, ensure_ascii=False))
        widget.textChanged.connect(changed_callback)
        return widget
    widget = QLineEdit()
    widget.setText("" if value is None else str(value))
    widget.textChanged.connect(changed_callback)
    return widget


def read_visual_node_param_widget(widget):
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, QComboBox):
        if widget.property("visual_value_type") == "template":
            return template_value_from_combo_choice(widget)
        from ok.gui.widget.ComboBoxUtil import combo_current_data
        return combo_current_data(widget)
    if isinstance(widget, QPlainTextEdit):
        text = widget.toPlainText().strip()
        if not text:
            return None
        return json.loads(text)
    if isinstance(widget, TemplateListEditor):
        return widget.values()
    value_type = widget.property("visual_value_type") if hasattr(widget, "property") else None
    if value_type == "int":
        text = widget.text().strip()
        return int(text) if text else 0
    if value_type == "float":
        text = widget.text().strip()
        return float(text) if text else 0.0
    return widget.text()

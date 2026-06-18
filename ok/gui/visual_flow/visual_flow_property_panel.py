from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, PushButton

from ok.gui.widget.TemplateChoice import (
    populate_template_combo,
    template_value_from_combo_choice,
)
from ok.gui.visual_flow.node_editor_widgets import NodeTypeDropdown
from ok.gui.widget.ComboBoxUtil import make_combo_searchable


VISUAL_FLOW_CONTEXT = "VisualFlowPropertyPanel"


DISPLAY_LABELS = {
    "click_template": "Click Template",
    "relative_click": "Relative Click",
    "swipe": "Swipe",
    "drag_template_to_template": "Drag Template To Template",
    "drag_relative_to_template": "Drag Relative To Template",
    "templates_visible": "Templates Visible",
    "screen_matches": "Screen Matches",
    "success": "Success",
    "failure": "Failure",
    "error": "Error",
    "idle": "Idle",
    "running": "Running",
    "skipped": "Skipped",
}


def vf_tr(text):
    return QCoreApplication.translate(VISUAL_FLOW_CONTEXT, str(text or ""))


def visual_flow_label(value):
    source = DISPLAY_LABELS.get(str(value), value)
    return vf_tr(source)


def visual_flow_choice(value):
    return visual_flow_label(value), value


def localize_choice_items(values):
    return [
        (visual_flow_label(item), item)
        for item in values
    ]


class VisualFlowPropertyPanel(QScrollArea):
    """Shared right-side editor panel for visual flow task editors."""

    def __init__(
            self,
            selected_node_type_kwargs=None,
            show_new_node_controls=False,
            show_template_insert=False,
            show_template_preview=True,
            show_last_screenshot=False,
            show_task_header=True,
            parent=None,
    ):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.panel = QWidget()
        self.layout = QVBoxLayout(self.panel)
        self.layout.setContentsMargins(8, 0, 0, 0)
        self.layout.setSpacing(8)

        self.task_name_edit = QLineEdit()
        self.task_description_edit = QLineEdit()
        self.visible_in_task_list_check = QCheckBox()
        self._template_choices = []
        self.task_form_widget = QWidget()
        task_form = QFormLayout(self.task_form_widget)
        task_form.setContentsMargins(0, 0, 0, 0)
        task_form.addRow(vf_tr("Task Name"), self.task_name_edit)
        task_form.addRow(vf_tr("Task Description"), self.task_description_edit)
        task_form.addRow(vf_tr("Show in task list"), self.visible_in_task_list_check)
        if show_task_header:
            self.layout.addWidget(self.task_form_widget)
        else:
            self.task_form_widget.hide()

        self.new_node_type_combo = None
        self.node_buttons = None
        self.add_child_button = None
        self.copy_node_button = None
        self.remove_node_button = None
        self.move_up_button = None
        self.move_down_button = None
        if show_new_node_controls:
            self.new_node_type_combo = NodeTypeDropdown(vf_tr)
            self.layout.addWidget(QLabel(vf_tr("New Node Type")))
            self.layout.addWidget(self.new_node_type_combo)
            self.node_buttons = QHBoxLayout()
            self.add_child_button = PushButton(FluentIcon.ADD, vf_tr("Add Child"))
            self.copy_node_button = PushButton(FluentIcon.COPY, vf_tr("Copy Node"))
            self.remove_node_button = PushButton(FluentIcon.REMOVE, vf_tr("Remove Node"))
            self.move_up_button = PushButton(FluentIcon.UP, vf_tr("Move Up"))
            self.move_down_button = PushButton(FluentIcon.DOWN, vf_tr("Move Down"))
            for button in [
                self.add_child_button,
                self.copy_node_button,
                self.remove_node_button,
                self.move_up_button,
                self.move_down_button,
            ]:
                self.node_buttons.addWidget(button)
            self.node_buttons.addStretch(1)
            self.layout.addLayout(self.node_buttons)

        self.template_combo = None
        self.insert_template_button = None
        if show_template_insert:
            self.template_combo = QComboBox()
            make_combo_searchable(self.template_combo)
            self.insert_template_button = PushButton(FluentIcon.ADD_TO, vf_tr("Insert Template"))
            self.layout.addWidget(QLabel(vf_tr("Template")))
            self.layout.addWidget(self.template_combo)
            self.layout.addWidget(self.insert_template_button)

        self.layout.addWidget(QLabel(vf_tr("Selected Node")))
        self.node_name_edit = QLineEdit()
        self.node_enabled_check = QCheckBox()
        self.node_type_combo = NodeTypeDropdown(vf_tr, **(selected_node_type_kwargs or {}))
        self.node_comment_edit = QPlainTextEdit()
        self.node_comment_edit.setMaximumHeight(62)
        self.node_form = QWidget()
        self.node_form_layout = QFormLayout(self.node_form)
        self.node_form_layout.setContentsMargins(0, 0, 0, 0)
        self.node_form_layout.setSpacing(8)
        self.node_form_layout.addRow(vf_tr("Node Name"), self.node_name_edit)
        self.node_form_layout.addRow(vf_tr("Enabled"), self.node_enabled_check)
        self.node_form_layout.addRow(vf_tr("Node Type"), self.node_type_combo)
        self.node_form_layout.addRow(vf_tr("Comment"), self.node_comment_edit)
        self.layout.addWidget(self.node_form)

        self.param_label = QLabel(vf_tr("Parameters"))
        self.param_form = QWidget()
        self.param_form_layout = QFormLayout(self.param_form)
        self.param_form_layout.setContentsMargins(0, 0, 0, 0)
        self.param_form_layout.setSpacing(8)
        self.layout.addWidget(self.param_label)
        self.layout.addWidget(self.param_form)

        self.template_preview_title = QLabel(vf_tr("Template"))
        self.template_preview_label = QLabel()
        self.template_preview_label.setAlignment(Qt.AlignCenter)
        self.template_preview_label.setMinimumHeight(120)
        if show_template_preview:
            self.layout.addWidget(self.template_preview_title)
            self.layout.addWidget(self.template_preview_label)
        else:
            self.template_preview_title.hide()
            self.template_preview_label.hide()

        self.advanced_json_title = QLabel(vf_tr("Advanced JSON"))
        self.advanced_json_edit = QPlainTextEdit()
        self.advanced_json_edit.setMinimumHeight(180)
        self.layout.addWidget(self.advanced_json_title)
        self.layout.addWidget(self.advanced_json_edit)

        self.last_screenshot_title = QLabel(vf_tr("Last Screenshot"))
        self.last_screenshot_label = QLabel()
        self.screenshot_preview = QLabel()
        self.screenshot_preview.setMinimumHeight(120)
        self.screenshot_preview.setAlignment(Qt.AlignCenter)
        if show_last_screenshot:
            self.layout.addWidget(self.last_screenshot_title)
            self.layout.addWidget(self.last_screenshot_label)
            self.layout.addWidget(self.screenshot_preview)
        else:
            self.last_screenshot_title.hide()
            self.last_screenshot_label.hide()
            self.screenshot_preview.hide()

        self.layout.addStretch(1)
        self.setWidget(self.panel)

    def load_task_header(self, name="", description="", visible=True, block_signals=False):
        self._set_line_text(self.task_name_edit, name, block_signals)
        self._set_line_text(self.task_description_edit, description, block_signals)
        self._set_checked(self.visible_in_task_list_check, bool(visible), block_signals)

    def read_task_header(self):
        return {
            "name": self.task_name_edit.text(),
            "description": self.task_description_edit.text(),
            "visible_in_task_list": self.visible_in_task_list_check.isChecked(),
        }

    def load_selected_node(
            self,
            node,
            default_node_type="action",
            advanced_json="",
            block_signals=False,
    ):
        if not node:
            self.clear_selected_node(default_node_type, block_signals=block_signals)
            self.set_advanced_json(advanced_json, block_signals=block_signals)
            return
        self.set_node_editor_enabled(True)
        self._set_line_text(self.node_name_edit, node.get("name", ""), block_signals)
        self._set_checked(self.node_enabled_check, bool(node.get("enabled", True)), block_signals)
        self.node_type_combo.set_current_node_type(node.get("type", default_node_type), emit=False)
        self._set_plain_text(self.node_comment_edit, node.get("comment", ""), block_signals)
        self.set_advanced_json(advanced_json, block_signals=block_signals)

    def clear_selected_node(self, default_node_type="action", block_signals=False):
        self.set_node_editor_enabled(False)
        self._set_line_text(self.node_name_edit, "", block_signals)
        self._set_checked(self.node_enabled_check, False, block_signals)
        self.node_type_combo.set_current_node_type(default_node_type, emit=False)
        self._set_plain_text(self.node_comment_edit, "", block_signals)
        self.clear_param_rows()
        self.set_template_preview(None)
        self.set_advanced_json("", block_signals=block_signals)

    def read_selected_node_header(self):
        return {
            "name": self.node_name_edit.text(),
            "type": self.node_type_combo.current_node_type(),
            "enabled": self.node_enabled_check.isChecked(),
            "comment": self.node_comment_edit.toPlainText(),
        }

    def set_node_editor_enabled(self, enabled):
        for widget in [
            self.node_name_edit,
            self.node_enabled_check,
            self.node_type_combo,
            self.node_comment_edit,
        ]:
            widget.setEnabled(enabled)

    def set_panel_editor_enabled(self, enabled):
        for widget in self.editor_widgets():
            if widget is not None:
                widget.setEnabled(enabled)

    def editor_widgets(self):
        widgets = [
            self.task_name_edit,
            self.task_description_edit,
            self.visible_in_task_list_check,
            self.new_node_type_combo,
            self.add_child_button,
            self.copy_node_button,
            self.remove_node_button,
            self.move_up_button,
            self.move_down_button,
            self.template_combo,
            self.insert_template_button,
            self.node_name_edit,
            self.node_enabled_check,
            self.node_type_combo,
            self.node_comment_edit,
            self.param_label,
            self.param_form,
            self.template_preview_title,
            self.template_preview_label,
            self.advanced_json_edit,
        ]
        return [widget for widget in widgets if widget is not None]

    def set_template_choices(self, choices):
        self._template_choices = list(choices or [])
        if self.template_combo is None:
            return
        populate_template_combo(
            self.template_combo,
            self._template_choices,
            vf_tr("规则模板：由同名前缀的下划线样本自动合成"),
        )

    def template_choices(self):
        return list(self._template_choices)

    def current_template(self):
        return template_value_from_combo_choice(self.template_combo) if self.template_combo is not None else ""

    def set_template_preview(self, pixmap, template_names=None):
        visible = pixmap is not None and not pixmap.isNull()
        self.template_preview_title.setVisible(visible)
        self.template_preview_label.setVisible(visible)
        if visible:
            self.template_preview_label.setPixmap(pixmap)
            self.template_preview_label.setToolTip("\n".join(template_names or []))
        else:
            self.template_preview_label.clear()
            self.template_preview_label.setToolTip("")

    def set_advanced_json(self, text, block_signals=False):
        self._set_plain_text(self.advanced_json_edit, text, block_signals)

    def read_advanced_json(self):
        return self.advanced_json_edit.toPlainText()

    def set_last_screenshot_name(self, name):
        self.last_screenshot_label.setText(name or "")

    def set_screenshot_pixmap(self, pixmap):
        if pixmap is None or pixmap.isNull():
            self.screenshot_preview.clear()
            return
        self.screenshot_preview.setPixmap(pixmap)

    def add_param_row(self, label, widget):
        self.param_form_layout.addRow(visual_flow_label(label), widget)

    def add_param_rows(self, rows):
        for label, widget in rows:
            self.add_param_row(label, widget)

    def clear_param_rows(self):
        while self.param_form_layout.rowCount():
            self.param_form_layout.removeRow(0)

    def set_params_visible(self, visible):
        self.param_label.setVisible(visible)
        self.param_form.setVisible(visible)

    def set_param_widgets_enabled(self, enabled):
        for index in range(self.param_form_layout.rowCount()):
            item = self.param_form_layout.itemAt(index, QFormLayout.FieldRole)
            if item and item.widget():
                item.widget().setEnabled(enabled)

    def _set_line_text(self, widget, text, block_signals):
        old = widget.blockSignals(block_signals)
        widget.setText("" if text is None else str(text))
        widget.blockSignals(old)

    def _set_plain_text(self, widget, text, block_signals):
        old = widget.blockSignals(block_signals)
        widget.setPlainText("" if text is None else str(text))
        widget.blockSignals(old)

    def _set_checked(self, widget, checked, block_signals):
        old = widget.blockSignals(block_signals)
        widget.setChecked(bool(checked))
        widget.blockSignals(old)


class VisualFlowInfoDialog(QDialog):
    """Modal editor for task-level visual flow metadata."""

    def __init__(self, title, name="", description="", visible=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or vf_tr("Visual Flow Info"))
        self.setMinimumWidth(480)

        self.name_edit = QLineEdit()
        self.description_edit = QPlainTextEdit()
        self.description_edit.setMinimumHeight(110)
        self.visible_in_task_list_check = QCheckBox()

        form = QFormLayout()
        form.addRow(vf_tr("Task Name"), self.name_edit)
        form.addRow(vf_tr("Task Description"), self.description_edit)
        form.addRow(vf_tr("Show in task list"), self.visible_in_task_list_check)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.set_header(name, description, visible)

    def set_header(self, name="", description="", visible=True):
        self.name_edit.setText("" if name is None else str(name))
        self.description_edit.setPlainText("" if description is None else str(description))
        self.visible_in_task_list_check.setChecked(bool(visible))

    def read_header(self):
        return {
            "name": self.name_edit.text(),
            "description": self.description_edit.toPlainText(),
            "visible_in_task_list": self.visible_in_task_list_check.isChecked(),
        }

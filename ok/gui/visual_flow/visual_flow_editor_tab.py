import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from qfluentwidgets import FluentIcon

from ok import og
from ok.gui.Communicate import communicate
from ok.gui.common.OKIcon import OKIcon
from ok.gui.widget.ActionToolbar import create_action_button, create_action_toolbar
from ok.gui.widget.Tab import Tab
from ok.gui.visual_flow.visual_flow_property_panel import vf_tr


class VisualFlowEditorTab(Tab):
    """Base editor tab for visual-flow-backed runnable tasks."""

    def __init__(self):
        super().__init__()
        self.undo_stack = []
        self.redo_stack = []
        self.history_restoring = False
        self.history_committing = False
        self.init_visual_flow_toolbar()
        self.init_visual_flow_history_shortcuts()

    def init_visual_flow_toolbar(self):
        self.new_button = create_action_button(FluentIcon.ADD, vf_tr("New"))
        self.copy_button = create_action_button(FluentIcon.COPY, vf_tr("Copy"))
        self.delete_button = create_action_button(FluentIcon.DELETE, vf_tr("Delete"))
        self.save_button = create_action_button(FluentIcon.SAVE, vf_tr("Save"))
        self.refresh_button = create_action_button(FluentIcon.SYNC, vf_tr("Refresh"))
        self.run_button = create_action_button(FluentIcon.PLAY, vf_tr("Run Selected Task"))
        self.stop_button = create_action_button(OKIcon.STOP, vf_tr("Stop Task"), enabled=False)
        self.info_button = create_action_button(FluentIcon.INFO, vf_tr("Info"))
        self.toolbar = create_action_toolbar([
            self.new_button,
            self.copy_button,
            self.delete_button,
            self.save_button,
            self.refresh_button,
            self.run_button,
            self.stop_button,
        ])
        self.toolbar.takeAt(self.toolbar.count() - 1)
        self.toolbar.addStretch(1)
        self.toolbar.addWidget(self.info_button)
        self.addLayout(self.toolbar)

        self.new_button.clicked.connect(self.create_visual_flow)
        self.copy_button.clicked.connect(self.copy_visual_flow)
        self.delete_button.clicked.connect(self.delete_visual_flow)
        self.save_button.clicked.connect(self.save_visual_flow)
        self.refresh_button.clicked.connect(self.refresh_visual_flows)
        self.run_button.clicked.connect(self.run_selected_task)
        self.stop_button.clicked.connect(self.stop_running_task)
        self.info_button.clicked.connect(self.show_visual_flow_info)
        communicate.task.connect(self.on_task_changed)
        communicate.task_done.connect(self.on_task_changed)

    def init_visual_flow_history_shortcuts(self):
        self.undo_shortcut = QShortcut(QKeySequence.Undo, self)
        self.undo_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.undo_shortcut.activated.connect(self.undo_visual_flow_edit)
        self.redo_shortcut = QShortcut(QKeySequence("Ctrl+Y"), self)
        self.redo_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.redo_shortcut.activated.connect(self.redo_visual_flow_edit)
        self.ctrl_shift_z_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        self.ctrl_shift_z_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.ctrl_shift_z_shortcut.activated.connect(self.redo_visual_flow_edit)

    def create_visual_flow(self):
        raise NotImplementedError

    def copy_visual_flow(self):
        raise NotImplementedError

    def delete_visual_flow(self):
        raise NotImplementedError

    def save_visual_flow(self):
        raise NotImplementedError

    def refresh_visual_flows(self):
        raise NotImplementedError

    def current_visual_flow_task(self):
        return None

    def show_visual_flow_info(self):
        raise NotImplementedError

    def clear_visual_flow_history(self):
        self.undo_stack.clear()
        self.redo_stack.clear()

    def record_visual_flow_history(self):
        if self.history_restoring or self.history_committing or self.is_current_visual_flow_busy():
            return
        state = self.capture_visual_flow_history_state()
        if state is None:
            return
        if self.undo_stack and self.history_state_key(self.undo_stack[-1]) == self.history_state_key(state):
            return
        self.undo_stack.append(state)
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo_visual_flow_edit(self):
        if self.history_restoring or self.is_current_visual_flow_busy() or not self.undo_stack:
            return
        self.history_committing = True
        try:
            if not self.commit_visual_flow_pending_edits():
                return
        finally:
            self.history_committing = False
        current = self.capture_visual_flow_history_state()
        state = self.undo_stack.pop()
        if current is not None and self.history_state_key(current) != self.history_state_key(state):
            self.redo_stack.append(current)
        self.restore_visual_flow_history_state(state)

    def redo_visual_flow_edit(self):
        if self.history_restoring or self.is_current_visual_flow_busy() or not self.redo_stack:
            return
        self.history_committing = True
        try:
            if not self.commit_visual_flow_pending_edits():
                return
        finally:
            self.history_committing = False
        current = self.capture_visual_flow_history_state()
        state = self.redo_stack.pop()
        if current is not None and self.history_state_key(current) != self.history_state_key(state):
            self.undo_stack.append(current)
        self.restore_visual_flow_history_state(state)

    def capture_visual_flow_history_state(self):
        return None

    def restore_visual_flow_history_state(self, state):
        raise NotImplementedError

    def commit_visual_flow_pending_edits(self):
        return True

    def history_state_key(self, state):
        return json.dumps(state, ensure_ascii=False, sort_keys=True, default=str)

    def run_selected_task(self):
        task = self.current_visual_flow_task()
        if not task:
            return
        if not self.save_visual_flow():
            return
        task = self.current_visual_flow_task()
        if task:
            og.app.start_controller.start(task)
            self.update_run_buttons(task)

    def stop_running_task(self):
        task = self.current_visual_flow_task()
        current_task = getattr(og.executor, "current_task", None)
        if task and hasattr(og.executor, "cancel_onetime_task"):
            og.executor.cancel_onetime_task(task)
        elif current_task is task and hasattr(og.executor, "stop_current_task"):
            og.executor.stop_current_task()
        elif task and hasattr(task, "disable"):
            task.disable()
        self.update_run_buttons(task)

    def on_task_changed(self, task):
        current = self.current_visual_flow_task()
        if task is None or task is current:
            self.update_run_buttons(current)

    def update_run_buttons(self, task=None):
        task = task or self.current_visual_flow_task()
        running = bool(task and task.running)
        queued = bool(task and task.enabled and not task.running)
        self.stop_button.setEnabled(running or queued)
        self.run_button.setEnabled(not running)
        self.set_editor_enabled(not (running or queued))

    def is_current_visual_flow_busy(self):
        task = self.current_visual_flow_task()
        return bool(task and (task.running or task.enabled))

    def set_editor_enabled(self, enabled):
        for widget in [
            self.new_button,
            self.copy_button,
            self.delete_button,
            self.save_button,
            self.info_button,
            self.undo_shortcut,
            self.redo_shortcut,
            self.ctrl_shift_z_shortcut,
        ]:
            widget.setEnabled(enabled)

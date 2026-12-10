from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from memory_system.manager import MemoryManager
from tools.task_tools import run_routine


class RoutinesPage(QWidget):
    data_changed = Signal()

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self._routines_by_id = {}
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        title = QLabel("AUTOMATION ROUTINES")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        form = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Routine name (e.g., Deep Coding)")
        self.trigger_input = QLineEdit()
        self.trigger_input.setPlaceholderText("Trigger phrase (e.g., start coding)")
        self.app_input = QLineEdit()
        self.app_input.setPlaceholderText("Optional app to launch (vscode, terminal...)")
        add_btn = QPushButton("Create Routine")
        add_btn.setObjectName("primaryButton")
        add_btn.clicked.connect(self.create_routine)

        form.addWidget(self.name_input, 2)
        form.addWidget(self.trigger_input, 2)
        form.addWidget(self.app_input, 2)
        form.addWidget(add_btn)
        root.addLayout(form)

        self.routines_list = QListWidget()
        self.routines_list.setWordWrap(True)
        self.routines_list.setUniformItemSizes(False)
        root.addWidget(self.routines_list, 1)

        actions = QHBoxLayout()
        run_btn = QPushButton("Run Selected Routine")
        run_btn.setObjectName("primaryButton")
        run_btn.clicked.connect(self.run_selected)

        toggle_btn = QPushButton("Toggle Enable/Disable")
        toggle_btn.setObjectName("secondaryButton")
        toggle_btn.clicked.connect(self.toggle_selected)

        del_btn = QPushButton("Delete")
        del_btn.setObjectName("dangerButton")
        del_btn.clicked.connect(self.delete_selected)

        actions.addWidget(run_btn)
        actions.addWidget(toggle_btn)
        actions.addWidget(del_btn)
        actions.addStretch()
        root.addLayout(actions)

        self.output_box = QTextEdit()
        self.output_box.setObjectName("conversation")
        self.output_box.setReadOnly(True)
        self.output_box.setFixedHeight(120)
        self.output_box.setPlaceholderText("Routine execution output appears here...")
        root.addWidget(self.output_box)

    def refresh(self):
        current_id = (
            self.routines_list.currentItem().data(Qt.ItemDataRole.UserRole)
            if self.routines_list.currentItem()
            else None
        )
        self.routines_list.clear()
        self._routines_by_id.clear()
        for r in self.memory.get_routines():
            self._routines_by_id[r["id"]] = r
            state = "ENABLED" if r["enabled"] else "DISABLED"
            last = r.get("last_run") or "Never"
            text = (
                f"[{state}] {r['name']}  |  Trigger: \"{r['trigger_phrase']}\"  |  Last run: {last}\n"
                f"    {r.get('description', '')}"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.routines_list.addItem(item)
            if current_id is not None and r["id"] == current_id:
                self.routines_list.setCurrentItem(item)

    def create_routine(self):
        name = self.name_input.text().strip()
        trigger = self.trigger_input.text().strip()
        if not name or not trigger:
            return
        steps = [{"action": "create_task", "title": f"{name} Session", "steps": ["Initialize", "Execute", "Wrap up"]}]
        app = self.app_input.text().strip().lower()
        if app:
            steps.append({"action": "launch_app", "app": app})

        self.memory.add_routine(name, f"Custom routine triggered by '{trigger}'", trigger, steps)
        self.name_input.clear()
        self.trigger_input.clear()
        self.app_input.clear()
        self.refresh()
        self.data_changed.emit()

    def run_selected(self):
        current = self.routines_list.currentItem()
        if not current:
            return
        routine = self._routines_by_id.get(current.data(Qt.ItemDataRole.UserRole))
        if not routine:
            return
        summary = run_routine(routine, self.memory)
        self.output_box.append(summary)
        self.refresh()
        self.data_changed.emit()

    def toggle_selected(self):
        current = self.routines_list.currentItem()
        if not current:
            return
        routine = self._routines_by_id.get(current.data(Qt.ItemDataRole.UserRole))
        if not routine:
            return
        self.memory.toggle_routine(routine["id"], not bool(routine["enabled"]))
        self.refresh()
        self.data_changed.emit()

    def delete_selected(self):
        current = self.routines_list.currentItem()
        if not current:
            return
        self.memory.delete_routine(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

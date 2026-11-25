from pathlib import Path
from typing import Dict, List

from PySide6.QtCore import Qt, QThread, Signal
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

from config import AI_MODEL
from core.graph import zenith_graph
from memory_system.manager import MemoryManager
from tools.task_tools import parse_reminder_time
from tools.workspace_tools import open_generated_file


class TaskRunnerWorker(QThread):
    step_completed = Signal(dict)
    finished_run = Signal(dict)
    error_occurred = Signal(str)

    def __init__(self, task_id: int, run_all: bool = False, db_path=None):
        super().__init__()
        self.task_id = task_id
        self.run_all = run_all
        self.db_path = db_path

    def run(self):
        try:
            mem = MemoryManager(db_path=self.db_path)
            mem.initialize()

            tasks = mem.get_tasks()
            task = next((t for t in tasks if t["id"] == self.task_id), None)
            if not task:
                self.error_occurred.emit(f"Task #{self.task_id} not found.")
                return

            steps: List[Dict] = task.get("steps", [])
            if self.run_all and task["status"] == "completed":
                reset_steps = [{"title": s.get("title", "Step"), "done": False} for s in steps]
                mem.set_task_status(self.task_id, "active", steps=reset_steps, current_step=1)
                tasks = mem.get_tasks()
                task = next((t for t in tasks if t["id"] == self.task_id), task)
                steps = task.get("steps", [])

            active_model = mem.get_setting("ai_model", AI_MODEL)
            all_artifacts: List[Dict] = []

            if self.run_all:
                step_descriptions = "\n".join(
                    f"{idx + 1}. {s.get('title', 'Step')}" for idx, s in enumerate(steps)
                )
                prompt = (
                    f"Execute this complete task and fulfill every requirement:\n"
                    f"Task: {task['title']}\n"
                    f"Steps:\n{step_descriptions}\n\n"
                    f"If this task creates a webpage, app, script, or documents, use `write_project_file` "
                    f"to write complete working files into `generated_projects` (using a clean project folder name) "
                    f"and call `open_generated_file` on the main HTML file when done."
                )
                result = zenith_graph.invoke({
                    "messages": [{"role": "user", "content": prompt}],
                    "memories": [],
                    "user_input": prompt,
                    "intent": "",
                    "response": "",
                    "model": active_model,
                    "ui_mode": True,
                })
                done_steps = [{"title": s.get("title", "Step"), "done": True} for s in steps]
                mem.set_task_status(
                    self.task_id,
                    "completed",
                    steps=done_steps,
                    current_step=max(1, len(done_steps)),
                )
                all_artifacts.extend(result.get("artifacts", []))
                mem.log_activity("task_execute", f"AI executed full task: {task['title']}")
                self.finished_run.emit({
                    "response": result.get("response", ""),
                    "tools": [t.get("tool") for t in result.get("tool_calls_log", []) if t.get("tool")],
                    "artifacts": all_artifacts,
                })
                return

            # Single-step execution
            idx = max(0, min(len(steps) - 1, task["current_step"] - 1))
            step_title = steps[idx].get("title", "Execute step") if steps else task["title"]
            all_steps_text = ", ".join(s.get("title", "") for s in steps)
            prompt = (
                f"Execute Step {task['current_step']} of {task['total_steps']} for task '{task['title']}'.\n"
                f"Current step to complete now: {step_title}\n"
                f"All task steps: {all_steps_text}\n\n"
                f"Use `write_project_file` if this builds code/webpages/files, and `open_generated_file` if ready to preview."
            )
            result = zenith_graph.invoke({
                "messages": [{"role": "user", "content": prompt}],
                "memories": [],
                "user_input": prompt,
                "intent": "",
                "response": "",
                "model": active_model,
                "ui_mode": True,
            })
            updated = mem.advance_task(self.task_id)
            all_artifacts.extend(result.get("artifacts", []))
            mem.log_activity("task_execute", f"AI ran step '{step_title}' on '{task['title']}'")
            self.finished_run.emit({
                "response": result.get("response", ""),
                "tools": [t.get("tool") for t in result.get("tool_calls_log", []) if t.get("tool")],
                "artifacts": all_artifacts,
                "task": updated,
            })
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class TasksPage(QWidget):
    data_changed = Signal()

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self._last_generated_path: str | None = None
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(20)

        # LEFT: MULTI-STEP TASKS + AI TASK RUNNER
        tasks_col = QVBoxLayout()
        tasks_col.setSpacing(12)

        t_title = QLabel("TASKS & AI STEP RUNNER")
        t_title.setObjectName("pageTitle")
        tasks_col.addWidget(t_title)

        t_form = QHBoxLayout()
        self.task_title_input = QLineEdit()
        self.task_title_input.setPlaceholderText("Task title (e.g., Build a daily to-do list webpage)")
        self.task_steps_input = QLineEdit()
        self.task_steps_input.setPlaceholderText("Steps comma-separated (optional)")
        add_task_btn = QPushButton("Add Task")
        add_task_btn.setObjectName("primaryButton")
        add_task_btn.clicked.connect(self.add_task)
        t_form.addWidget(self.task_title_input, 2)
        t_form.addWidget(self.task_steps_input, 2)
        t_form.addWidget(add_task_btn)
        tasks_col.addLayout(t_form)

        self.tasks_list = QListWidget()
        self.tasks_list.setWordWrap(True)
        self.tasks_list.setUniformItemSizes(False)
        tasks_col.addWidget(self.tasks_list, 2)

        t_actions = QHBoxLayout()
        self.run_task_btn = QPushButton("Run Full Task (AI)")
        self.run_task_btn.setObjectName("primaryButton")
        self.run_task_btn.clicked.connect(lambda: self.execute_selected_task(run_all=True))

        self.run_step_btn = QPushButton("Execute Next Step (AI)")
        self.run_step_btn.setObjectName("secondaryButton")
        self.run_step_btn.clicked.connect(lambda: self.execute_selected_task(run_all=False))

        advance_btn = QPushButton("Check Off Step")
        advance_btn.setObjectName("secondaryButton")
        advance_btn.clicked.connect(self.advance_selected_task)

        delete_task_btn = QPushButton("Delete")
        delete_task_btn.setObjectName("dangerButton")
        delete_task_btn.clicked.connect(self.delete_selected_task)

        t_actions.addWidget(self.run_task_btn)
        t_actions.addWidget(self.run_step_btn)
        t_actions.addWidget(advance_btn)
        t_actions.addWidget(delete_task_btn)
        t_actions.addStretch()
        tasks_col.addLayout(t_actions)

        output_header = QHBoxLayout()
        out_lbl = QLabel("AI EXECUTION OUTPUT")
        out_lbl.setObjectName("sectionLabel")
        self.open_output_btn = QPushButton("Open Generated File")
        self.open_output_btn.setObjectName("secondaryButton")
        self.open_output_btn.setVisible(False)
        self.open_output_btn.clicked.connect(self.open_last_generated_file)
        output_header.addWidget(out_lbl)
        output_header.addStretch()
        output_header.addWidget(self.open_output_btn)
        tasks_col.addLayout(output_header)

        self.execution_output = QTextEdit()
        self.execution_output.setObjectName("conversation")
        self.execution_output.setReadOnly(True)
        self.execution_output.setMinimumHeight(140)
        self.execution_output.setPlaceholderText(
            "Select a task and click 'Run Full Task (AI)' or 'Execute Next Step (AI)' to have Z.E.N.I.T.H actually build it..."
        )
        tasks_col.addWidget(self.execution_output, 1)

        # RIGHT: REMINDERS
        rem_col = QVBoxLayout()
        rem_col.setSpacing(12)

        r_title = QLabel("REMINDERS")
        r_title.setObjectName("pageTitle")
        rem_col.addWidget(r_title)

        r_form = QHBoxLayout()
        self.rem_title_input = QLineEdit()
        self.rem_title_input.setPlaceholderText("Reminder note...")
        self.rem_when_input = QLineEdit()
        self.rem_when_input.setPlaceholderText("in 10 min / 19:30")
        add_rem_btn = QPushButton("Set")
        add_rem_btn.setObjectName("primaryButton")
        add_rem_btn.clicked.connect(self.add_reminder)
        r_form.addWidget(self.rem_title_input, 2)
        r_form.addWidget(self.rem_when_input, 1)
        r_form.addWidget(add_rem_btn)
        rem_col.addLayout(r_form)

        self.reminders_list = QListWidget()
        self.reminders_list.setWordWrap(True)
        self.reminders_list.setUniformItemSizes(False)
        rem_col.addWidget(self.reminders_list, 1)

        r_actions = QHBoxLayout()
        dismiss_btn = QPushButton("Mark Dismissed")
        dismiss_btn.setObjectName("secondaryButton")
        dismiss_btn.clicked.connect(self.dismiss_selected_reminder)

        delete_rem_btn = QPushButton("Delete Reminder")
        delete_rem_btn.setObjectName("dangerButton")
        delete_rem_btn.clicked.connect(self.delete_selected_reminder)

        r_actions.addWidget(dismiss_btn)
        r_actions.addWidget(delete_rem_btn)
        r_actions.addStretch()
        rem_col.addLayout(r_actions)

        root.addLayout(tasks_col, 3)
        root.addLayout(rem_col, 2)

    def refresh(self):
        current_id = self.tasks_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.tasks_list.currentItem() else None
        self.tasks_list.clear()
        for task in self.memory.get_tasks():
            steps_preview = " → ".join(
                f"{'✓' if s.get('done') else '○'} {s.get('title')}"
                for s in task.get("steps", [])
            )
            label = (
                f"[{task['status'].upper()}] {task['title']} "
                f"(Step {task['current_step']}/{task['total_steps']})\n"
                f"    {steps_preview}"
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, task["id"])
            self.tasks_list.addItem(item)
            if current_id is not None and task["id"] == current_id:
                self.tasks_list.setCurrentItem(item)

        if self.tasks_list.currentRow() < 0 and self.tasks_list.count() > 0:
            self.tasks_list.setCurrentRow(0)

        self.reminders_list.clear()
        for rem in self.memory.get_reminders():
            label = f"[{rem['status'].upper()}] {rem['remind_at']} — {rem['title']}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, rem["id"])
            self.reminders_list.addItem(item)

    def add_task(self):
        title = self.task_title_input.text().strip()
        if not title:
            return
        raw_steps = self.task_steps_input.text().strip()
        steps = [s.strip() for s in raw_steps.split(",") if s.strip()] if raw_steps else ["Plan", "Execute", "Review"]
        self.memory.add_task(title, steps=steps)
        self.memory.log_activity("task_create", f"Created task: {title}")
        self.task_title_input.clear()
        self.task_steps_input.clear()
        self.refresh()
        self.data_changed.emit()

    def execute_selected_task(self, run_all: bool = True):
        current = self.tasks_list.currentItem()
        if not current:
            self.execution_output.append("Z.E.N.I.T.H: Please select a task first.")
            return

        task_id = current.data(Qt.ItemDataRole.UserRole)
        self.run_task_btn.setEnabled(False)
        self.run_step_btn.setEnabled(False)
        self.execution_output.append(
            f"\n>>> Running {'full task' if run_all else 'next step'} with Z.E.N.I.T.H..."
        )

        self.runner = TaskRunnerWorker(task_id=task_id, run_all=run_all, db_path=self.memory.db_path)
        self.runner.finished_run.connect(self._on_task_run_finished)
        self.runner.error_occurred.connect(self._on_task_run_error)
        self.runner.start()

    def _on_task_run_finished(self, payload: dict):
        self.run_task_btn.setEnabled(True)
        self.run_step_btn.setEnabled(True)

        tools = payload.get("tools", [])
        if tools:
            self.execution_output.append(f"[Tools used: {', '.join(tools)}]")
        self.execution_output.append(f"Z.E.N.I.T.H: {payload.get('response', '')}")

        file_artifacts = [a for a in payload.get("artifacts", []) if a.get("type") == "file" and a.get("path")]
        if file_artifacts:
            html_art = next(
                (a for a in file_artifacts if Path(a["path"]).suffix.lower() in {".html", ".htm"}),
                file_artifacts[0],
            )
            self._last_generated_path = html_art["path"]
            self.open_output_btn.setVisible(True)
        self.refresh()
        self.data_changed.emit()

    def _on_task_run_error(self, error: str):
        self.run_task_btn.setEnabled(True)
        self.run_step_btn.setEnabled(True)
        self.execution_output.append(f"ERROR: {error}")

    def open_last_generated_file(self):
        if not self._last_generated_path:
            return
        msg = open_generated_file(self._last_generated_path)
        self.execution_output.append(msg)

    def advance_selected_task(self):
        current = self.tasks_list.currentItem()
        if not current:
            return
        task_id = current.data(Qt.ItemDataRole.UserRole)
        self.memory.advance_task(task_id)
        self.refresh()
        self.data_changed.emit()

    def delete_selected_task(self):
        current = self.tasks_list.currentItem()
        if not current:
            return
        self.memory.delete_task(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

    def add_reminder(self):
        title = self.rem_title_input.text().strip()
        if not title:
            return
        when_iso = parse_reminder_time(self.rem_when_input.text().strip() or "in 10 min")
        self.memory.add_reminder(title, when_iso)
        self.memory.log_activity("reminder_create", f"Set reminder '{title}' at {when_iso}")
        self.rem_title_input.clear()
        self.rem_when_input.clear()
        self.refresh()
        self.data_changed.emit()

    def dismiss_selected_reminder(self):
        current = self.reminders_list.currentItem()
        if not current:
            return
        self.memory.set_reminder_status(current.data(Qt.ItemDataRole.UserRole), "dismissed")
        self.refresh()
        self.data_changed.emit()

    def delete_selected_reminder(self):
        current = self.reminders_list.currentItem()
        if not current:
            return
        self.memory.delete_reminder(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

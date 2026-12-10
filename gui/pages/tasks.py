import html
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Dict, List, Optional

from markdown_it import MarkdownIt
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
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
from gui.styles import ThemePalette, get_theme_palette
from memory_system.manager import MemoryManager
from tools.task_tools import parse_reminder_time
from tools.workspace_tools import open_generated_file

_MD = MarkdownIt("commonmark", {"html": False, "breaks": True})


def _render_markdown_html(text: str, palette: ThemePalette | None = None) -> str:
    p = palette or get_theme_palette()
    rendered = _MD.render(text or "")
    rendered = rendered.replace(
        "<code>",
        f"<code style='background-color:{p.bg_elevated}; color:{p.accent_bright}; padding:1px 5px; border-radius:4px; font-family:Consolas, monospace;'>",
    )
    rendered = rendered.replace(
        "<pre>",
        f"<pre style='background-color:{p.bg_app}; color:{p.accent_bright}; padding:10px; border:1px solid {p.border}; border-radius:8px; font-family:Consolas, monospace;'>",
    )
    return rendered


def _format_tool_preview(tool_name: str, raw_args: str) -> str:
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
    except Exception:
        args = {}
    if not isinstance(args, dict):
        return tool_name
    if tool_name == "write_project_file":
        return f"{args.get('project_name', 'project')}/{args.get('relative_path', '')}".strip("/")
    for key in ("query", "app_name", "url", "file_path", "folder_path", "title", "name"):
        if args.get(key):
            return str(args[key])[:80]
    return ""


def launch_target_artifact(file_path: str) -> str:
    """Open or execute the generated artifact cleanly."""
    target = Path(file_path)
    if target.suffix.lower() == ".py" and target.exists():
        if os.name == "nt":
            subprocess.Popen(
                ["cmd", "/c", "start", "Z.E.N.I.T.H Task", "cmd", "/k", sys.executable, str(target)],
                close_fds=True,
            )
            return f"Running {target.name} in terminal ({target})."
        subprocess.Popen([sys.executable, str(target)], close_fds=True)
        return f"Running {target.name} ({target})."
    return open_generated_file(file_path)


class TaskRunnerWorker(QThread):
    progress_event = Signal(dict)
    finished_run = Signal(dict)
    cancelled_run = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, task_id: int, run_all: bool = True, db_path=None):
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

            if self.isInterruptionRequested():
                self.cancelled_run.emit(f"Cancelled '{task['title']}'.")
                return

            active_model = mem.get_setting("ai_model", AI_MODEL)
            self.progress_event.emit({
                "type": "binding",
                "task_title": task["title"],
                "model": active_model,
            })

            prompt = (
                f"Create an app/script or run tools to complete this task: {task['title']}\n\n"
                f"If this task creates a webpage, app, script, or project, use `write_project_file` "
                f"to write complete working files into `generated_projects` (using a clean project folder name). "
                f"Do NOT call `open_generated_file` yet — just create the files and reply with a short "
                f"2-3 sentence description of what you built."
            )

            def _on_event(evt: dict):
                if not self.isInterruptionRequested():
                    self.progress_event.emit(evt)

            result = zenith_graph.invoke({
                "messages": [{"role": "user", "content": prompt}],
                "memories": [],
                "user_input": prompt,
                "intent": "",
                "response": "",
                "model": active_model,
                "ui_mode": True,
                "event_callback": _on_event,
            })

            if self.isInterruptionRequested():
                self.cancelled_run.emit(f"Cancelled '{task['title']}'; task left unchanged.")
                return

            steps = [{"title": task["title"], "done": True}]
            mem.set_task_status(self.task_id, status="completed", steps=steps, current_step=1)
            all_artifacts = list(result.get("artifacts", []))
            mem.log_activity("task_execute", f"Executed task: {task['title']}")

            self.finished_run.emit({
                "task_id": self.task_id,
                "task_title": task["title"],
                "response": result.get("response", ""),
                "tools": [t.get("tool") for t in result.get("tool_calls_log", []) if t.get("tool")],
                "artifacts": all_artifacts,
            })
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class TaskLaunchDialog(QDialog):
    """Non-blocking countdown dialog (10 -> 9 -> ... -> 1) before opening/running a finished task."""

    def __init__(
        self,
        task_title: str,
        target_path: str,
        summary: str = "",
        seconds: int = 10,
        interval_ms: int = 1000,
        parent: Optional[QWidget] = None,
        palette: Optional[ThemePalette] = None,
    ):
        super().__init__(parent)
        p = palette or get_theme_palette()
        self.task_title = task_title
        self.target_path = target_path
        self.remaining = max(1, int(seconds))
        self.setWindowTitle("Opening Task")
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.heading_lbl = QLabel(f"Opening task '{task_title}' in {self.remaining} seconds...")
        self.heading_lbl.setWordWrap(True)
        self.heading_lbl.setStyleSheet(f"color: {p.accent}; font-size: 14px; font-weight: bold;")
        layout.addWidget(self.heading_lbl)

        self.countdown_lbl = QLabel(str(self.remaining))
        self.countdown_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.countdown_lbl.setStyleSheet(
            f"color: {p.text_primary}; font-size: 40px; font-weight: bold; "
            f"background-color: {p.bg_card}; border: 1px solid {p.border}; border-radius: 12px; padding: 10px;"
        )
        layout.addWidget(self.countdown_lbl)

        target_name = Path(target_path).name if target_path else task_title
        info_text = f"Target: {target_name}"
        if summary:
            short_sum = " ".join(summary.split())[:150]
            info_text += f"\n{short_sum}"
        self.detail_lbl = QLabel(info_text)
        self.detail_lbl.setWordWrap(True)
        self.detail_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 12px;")
        layout.addWidget(self.detail_lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("secondaryButton")
        self.cancel_btn.clicked.connect(self.reject)

        self.open_now_btn = QPushButton("Open Now")
        self.open_now_btn.setObjectName("primaryButton")
        self.open_now_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.open_now_btn)
        layout.addLayout(btn_row)

        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._tick)
        self.finished.connect(lambda _res: self._timer.stop())

    def start_countdown(self):
        self.show()
        self._timer.start()

    def _tick(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self._timer.stop()
            self.accept()
            return
        self.heading_lbl.setText(f"Opening task '{self.task_title}' in {self.remaining} seconds...")
        self.countdown_lbl.setText(str(self.remaining))


class TasksPage(QWidget):
    data_changed = Signal()

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self._palette: ThemePalette = get_theme_palette(self.memory.get_setting("ui_theme"))
        self._last_generated_path: str | None = None
        self.runner: Optional[TaskRunnerWorker] = None
        self._launch_dialog: Optional[TaskLaunchDialog] = None
        self.countdown_seconds: int = 10
        self.countdown_interval_ms: int = 1000
        self.build_ui()
        self.refresh()

    def apply_theme(self, theme_name: str | None = None):
        self._palette = get_theme_palette(theme_name)

    def build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(16)

        # LEFT: SIMPLE CLAUDE-CODE STYLE TASK RUNNER
        tasks_col = QVBoxLayout()
        tasks_col.setSpacing(12)

        header_row = QHBoxLayout()
        t_title = QLabel("TASKS")
        t_title.setObjectName("pageTitle")
        header_row.addWidget(t_title)
        header_row.addStretch()

        self.open_output_btn = QPushButton("Open Output")
        self.open_output_btn.setObjectName("secondaryButton")
        self.open_output_btn.setVisible(False)
        self.open_output_btn.clicked.connect(self.open_last_generated_file)

        self.clear_output_btn = QPushButton("Clear Chat")
        self.clear_output_btn.setObjectName("secondaryButton")
        self.clear_output_btn.clicked.connect(self.clear_output)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("dangerButton")
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self.cancel_running_task)

        header_row.addWidget(self.open_output_btn)
        header_row.addWidget(self.clear_output_btn)
        header_row.addWidget(self.stop_btn)
        tasks_col.addLayout(header_row)

        # Live terminal-style work & summary feed (main focus)
        self.execution_output = QTextEdit()
        self.execution_output.setObjectName("conversation")
        self.execution_output.setReadOnly(True)
        self.execution_output.setPlaceholderText(
            "Type a task below (e.g. 'Build a Pomodoro timer webpage') — Z.E.N.I.T.H will show live work, summarize what it made, and open it after a 10s countdown."
        )
        tasks_col.addWidget(self.execution_output, 3)

        # Small chat-like input box for tasks (no steps box!)
        dock = QFrame()
        dock.setObjectName("commandDock")
        t_form = QHBoxLayout(dock)
        t_form.setContentsMargins(10, 8, 10, 8)
        t_form.setSpacing(8)

        self.task_title_input = QLineEdit()
        self.task_title_input.setObjectName("dockInput")
        self.task_title_input.setPlaceholderText("Write a task for Z.E.N.I.T.H to run...")
        self.task_title_input.returnPressed.connect(self.add_and_run_task)

        self.run_task_btn = QPushButton("Add & Run")
        self.run_task_btn.setObjectName("primaryButton")
        self.run_task_btn.clicked.connect(self.add_and_run_task)

        t_form.addWidget(self.task_title_input, 1)
        t_form.addWidget(self.run_task_btn)
        tasks_col.addWidget(dock)

        # Compact saved tasks list
        saved_row = QHBoxLayout()
        saved_lbl = QLabel("TASK QUEUE")
        saved_lbl.setObjectName("sectionLabel")
        self.run_selected_btn = QPushButton("Run Selected")
        self.run_selected_btn.setObjectName("secondaryButton")
        self.run_selected_btn.clicked.connect(lambda: self.execute_selected_task(run_all=True))

        self.clear_completed_btn = QPushButton("Clear Completed")
        self.clear_completed_btn.setObjectName("secondaryButton")
        self.clear_completed_btn.clicked.connect(self.clear_completed_tasks)

        self.delete_task_btn = QPushButton("Delete")
        self.delete_task_btn.setObjectName("dangerButton")
        self.delete_task_btn.clicked.connect(self.delete_selected_task)

        saved_row.addWidget(saved_lbl)
        saved_row.addStretch()
        saved_row.addWidget(self.run_selected_btn)
        saved_row.addWidget(self.clear_completed_btn)
        saved_row.addWidget(self.delete_task_btn)
        tasks_col.addLayout(saved_row)

        self.tasks_list = QListWidget()
        self.tasks_list.setWordWrap(True)
        self.tasks_list.setUniformItemSizes(False)
        self.tasks_list.setMaximumHeight(165)
        tasks_col.addWidget(self.tasks_list, 1)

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

    def _append_chat_line(self, tag: str, text: str, color: str = "#94A3B8", markdown: bool = False):
        p = self._palette
        safe_tag = html.escape(tag)
        body = _render_markdown_html(text, palette=p) if markdown else html.escape(text)
        block = (
            f"<div style='margin: 4px 0; padding: 6px 10px; background-color: {p.bg_card}; "
            f"border-left: 3px solid {color}; border-radius: 6px;'>"
            f"<span style='color:{color}; font-weight:bold; font-size:11px;'>{safe_tag}</span> "
            f"<span style='color:{p.text_primary}; font-size:13px;'>{body}</span></div>"
        )
        self.execution_output.append(block)

    def refresh(self):
        current_id = (
            self.tasks_list.currentItem().data(Qt.ItemDataRole.UserRole)
            if self.tasks_list.currentItem()
            else None
        )
        self.tasks_list.clear()
        for task in self.memory.get_tasks():
            badge = "DONE" if task["status"] == "completed" else "ACTIVE"
            item = QListWidgetItem(f"[{badge}] {task['title']}")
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

    def add_task(self) -> Optional[int]:
        title = self.task_title_input.text().strip()
        if not title:
            return None
        task_id = self.memory.add_task(title, steps=[title])
        self.memory.log_activity("task_create", f"Created task: {title}")
        self.task_title_input.clear()
        self.refresh()
        for row in range(self.tasks_list.count()):
            if self.tasks_list.item(row).data(Qt.ItemDataRole.UserRole) == task_id:
                self.tasks_list.setCurrentRow(row)
                break
        self.data_changed.emit()
        return task_id

    def add_and_run_task(self):
        if self.runner is not None and self.runner.isRunning():
            return
        task_id = self.add_task()
        if task_id is not None:
            self._start_task_worker(task_id)

    def execute_selected_task(self, run_all: bool = True):
        if self.runner is not None and self.runner.isRunning():
            return
        current = self.tasks_list.currentItem()
        if not current:
            self._append_chat_line("Z.E.N.I.T.H", "Add or select a task first.", color="#F59E0B")
            return
        self._start_task_worker(current.data(Qt.ItemDataRole.UserRole))

    def _set_running_ui(self, running: bool):
        self.run_task_btn.setEnabled(not running)
        self.run_selected_btn.setEnabled(not running)
        self.clear_completed_btn.setEnabled(not running)
        self.delete_task_btn.setEnabled(not running)
        self.task_title_input.setEnabled(not running)
        self.stop_btn.setVisible(running)

    def _start_task_worker(self, task_id: int):
        tasks = self.memory.get_tasks()
        task = next((t for t in tasks if t["id"] == task_id), None)
        title = task["title"] if task else f"Task #{task_id}"

        self._set_running_ui(True)
        self._append_chat_line("YOU", title, color="#64748B")

        self.runner = TaskRunnerWorker(task_id=task_id, run_all=True, db_path=self.memory.db_path)
        self.runner.progress_event.connect(self._on_progress_event)
        self.runner.finished_run.connect(self._on_task_run_finished)
        self.runner.cancelled_run.connect(self._on_task_run_cancelled)
        self.runner.error_occurred.connect(self._on_task_run_error)
        self.runner.start()

    def _on_progress_event(self, evt: dict):
        kind = evt.get("type", "")
        if kind == "binding":
            self._append_chat_line(
                "● BINDING",
                f"Loaded task context, tools & workspace ({evt.get('model', AI_MODEL)})",
                color="#7DD3FC",
            )
        elif kind == "thinking":
            self._append_chat_line(
                "● WORKING",
                f"Planning step {evt.get('step', 1)}...",
                color="#38BDF8",
            )
        elif kind == "tool_start":
            tool = evt.get("tool", "tool")
            preview = _format_tool_preview(tool, evt.get("arguments", ""))
            detail = f"{tool}({preview})" if preview else tool
            self._append_chat_line("⚙ TOOL", detail, color="#A78BFA")
        elif kind == "tool_done":
            tool = evt.get("tool", "tool")
            prefix = "✓" if evt.get("ok", True) else "!"
            color = "#34D399" if evt.get("ok", True) else "#FB7185"
            out = (evt.get("output") or "").splitlines()[0][:140]
            self._append_chat_line(f"{prefix} {tool}", out or "done", color=color)

    def cancel_running_task(self):
        if self.runner is not None and self.runner.isRunning():
            self.runner.requestInterruption()
            self._append_chat_line("STOPPING", "Waiting for current step to stop...", color="#F59E0B")

    def _on_task_run_finished(self, payload: dict):
        self._set_running_ui(False)
        title = payload.get("task_title", "Task")
        summary = (payload.get("response") or "").strip() or f"Finished '{title}'."

        file_artifacts = [a for a in payload.get("artifacts", []) if a.get("type") == "file" and a.get("path")]
        summary_body = summary
        chosen_path: Optional[str] = None
        if file_artifacts:
            chosen = next(
                (a for a in file_artifacts if Path(a["path"]).suffix.lower() in {".html", ".htm"}),
                next(
                    (a for a in file_artifacts if Path(a["path"]).suffix.lower() == ".py"),
                    file_artifacts[0],
                ),
            )
            chosen_path = chosen["path"]
            self._last_generated_path = chosen_path
            self.open_output_btn.setVisible(True)
            files_list = ", ".join(Path(a["path"]).name for a in file_artifacts[:4])
            summary_body = f"{summary}\n\n**Made:** `{files_list}`"

        self._append_chat_line("✓ WHAT WAS MADE", summary_body, color="#34D399", markdown=True)
        self.refresh()
        self.data_changed.emit()

        if chosen_path:
            self._show_launch_countdown(title, chosen_path, summary)

    def _show_launch_countdown(self, task_title: str, target_path: str, summary: str):
        if self._launch_dialog is not None:
            self._launch_dialog.close()
        dlg = TaskLaunchDialog(
            task_title=task_title,
            target_path=target_path,
            summary=summary,
            seconds=self.countdown_seconds,
            interval_ms=self.countdown_interval_ms,
            parent=self,
            palette=self._palette,
        )
        dlg.accepted.connect(lambda p=target_path: self._launch_built_target(p))
        self._launch_dialog = dlg
        dlg.start_countdown()

    def _launch_built_target(self, target_path: str):
        msg = launch_target_artifact(target_path)
        self._append_chat_line("▶ OPENED", msg, color="#38BDF8")

    def _on_task_run_cancelled(self, message: str):
        self._set_running_ui(False)
        self._append_chat_line("CANCELLED", message, color="#F59E0B")

    def _on_task_run_error(self, error: str):
        self._set_running_ui(False)
        self._append_chat_line("ERROR", error, color="#F43F5E")

    def open_last_generated_file(self):
        if not self._last_generated_path:
            return
        self._launch_built_target(self._last_generated_path)

    def advance_selected_task(self):
        current = self.tasks_list.currentItem()
        if not current:
            return
        self.memory.advance_task(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

    def delete_selected_task(self):
        current = self.tasks_list.currentItem()
        if not current:
            return
        self.memory.delete_task(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

    def clear_completed_tasks(self):
        completed = [t for t in self.memory.get_tasks() if t.get("status") == "completed"]
        if not completed:
            return
        for task in completed:
            self.memory.delete_task(task["id"])
        self.memory.log_activity("task_clear", f"Cleared {len(completed)} completed task(s)")
        self.refresh()
        self.data_changed.emit()

    def clear_output(self):
        self.execution_output.clear()

    def add_reminder(self):
        title = self.rem_title_input.text().strip()
        if not title:
            return
        raw_when = self.rem_when_input.text().strip()
        try:
            when_iso = parse_reminder_time(raw_when or "in 10 min", strict=bool(raw_when))
        except ValueError as exc:
            self._append_chat_line("INVALID REMINDER", f"{exc} (examples: in 10 min, 19:30)", color="#F59E0B")
            return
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

    def shutdown(self):
        if self._launch_dialog is not None:
            self._launch_dialog.close()
        if self.runner is not None and self.runner.isRunning():
            self.runner.requestInterruption()
            self.runner.wait(1500)

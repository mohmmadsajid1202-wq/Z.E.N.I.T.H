import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_NAME
from gui.pages.brain import BrainPage
from gui.pages.core import CorePage
from gui.pages.files import FilesPage
from gui.pages.memory import MemoryPage
from gui.pages.routines import RoutinesPage
from gui.pages.tasks import TasksPage
from gui.styles import ZENITH_STYLE
from memory_system.manager import MemoryManager


class ZenithWindow(QMainWindow):
    def __init__(self, memory: MemoryManager | None = None):
        super().__init__()
        self.memory = memory or MemoryManager()
        self.memory.initialize()

        self.setWindowTitle(APP_NAME)
        self.resize(1360, 840)
        self.setMinimumSize(960, 620)

        root_widget = QWidget()
        root_layout = QHBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # LEFT NAVIGATION SIDEBAR
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(155)

        nav_layout = QVBoxLayout(sidebar)
        nav_layout.setContentsMargins(0, 20, 0, 16)
        nav_layout.setSpacing(6)

        brand_box = QVBoxLayout()
        brand_box.setContentsMargins(18, 0, 12, 16)
        brand_box.setSpacing(2)
        brand_title = QLabel("Z.E.N.I.T.H")
        brand_title.setObjectName("brandTitle")
        brand_sub = QLabel("NEURAL OS")
        brand_sub.setObjectName("brandSub")
        brand_box.addWidget(brand_title)
        brand_box.addWidget(brand_sub)
        nav_layout.addLayout(brand_box)

        self.stack = QStackedWidget()
        self.core_page = CorePage(self.memory)
        self.core_page.voice_action_requested.connect(self.handle_voice_app_action)
        self.pages = [
            ("CORE", "◉  CORE", self.core_page),
            ("TASKS", "✓  TASKS", TasksPage(self.memory)),
            ("ROUTINES","⚡ ROUTINES", RoutinesPage(self.memory)),
            ("MEMORY", "◈  MEMORY", MemoryPage(self.memory)),
            ("FILES", "▤  FILES", FilesPage(self.memory)),
            ("BRAIN", "⚙  BRAIN", BrainPage(self.memory)),
        ]

        self.nav_buttons = []
        for idx, (_name, label, page) in enumerate(self.pages):
            self.stack.addWidget(page)
            if hasattr(page, "data_changed"):
                page.data_changed.connect(self.refresh_all_pages)

            button = QPushButton(label)
            button.setObjectName("navButton")
            button.setFixedHeight(48)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("active", idx == 0)
            button.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            nav_layout.addWidget(button)
            self.nav_buttons.append(button)

            QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self).activated.connect(
                lambda i=idx: self.switch_page(i)
            )

        QShortcut(QKeySequence("Ctrl+L"), self).activated.connect(self._focus_core_input)

        nav_layout.addStretch()

        shortcut_hint = QLabel("Ctrl+1..6 Tabs\nCtrl+L Focus")
        shortcut_hint.setObjectName("brandSub")
        shortcut_hint.setContentsMargins(18, 0, 8, 0)
        nav_layout.addWidget(shortcut_hint)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root_widget)

        # Background reminder watcher
        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self.check_due_reminders)
        self.reminder_timer.start(5000)

    def _focus_core_input(self):
        self.switch_page(0)
        self.core_page.command_input.setFocus()

    def switch_page(self, index: int):
        self.stack.setCurrentIndex(index)
        for idx, button in enumerate(self.nav_buttons):
            button.setProperty("active", idx == index)
            button.style().unpolish(button)
            button.style().polish(button)
        self.refresh_all_pages()

    def refresh_all_pages(self):
        for _name, _label, page in self.pages:
            if hasattr(page, "refresh_dashboard"):
                page.refresh_dashboard()
            elif hasattr(page, "refresh"):
                page.refresh()

    def handle_voice_app_action(self, action: str, payload: str = ""):
        """Execute cross-tab navigation or page-level actions triggered from voice or command input."""
        if action == "navigate" and payload:
            target = payload.upper()
            for idx, (name, _label, _page) in enumerate(self.pages):
                if name == target:
                    self.switch_page(idx)
                    break
            return
        if action == "clear_completed_tasks":
            tasks_pg = next((pg for name, _lbl, pg in self.pages if name == "TASKS"), None)
            if tasks_pg is not None and hasattr(tasks_pg, "clear_completed_tasks"):
                tasks_pg.clear_completed_tasks()
            return
        if action == "clear_file_index":
            files_pg = next((pg for name, _lbl, pg in self.pages if name == "FILES"), None)
            if files_pg is not None and hasattr(files_pg, "clear_index"):
                files_pg.clear_index()
            return
        if action in {"enable_tts", "disable_tts"}:
            val = "1" if action == "enable_tts" else "0"
            self.memory.set_setting("tts_enabled", val)
            brain_pg = next((pg for name, _lbl, pg in self.pages if name == "BRAIN"), None)
            if brain_pg is not None and hasattr(brain_pg, "tts_cb"):
                brain_pg.tts_cb.setChecked(val == "1")
            self.refresh_all_pages()

    def check_due_reminders(self):
        due = self.memory.get_due_reminders()
        if not due:
            return
        for rem in due:
            self.memory.set_reminder_status(rem["id"], "triggered")
            self.memory.log_activity("reminder_due", f"Triggered reminder: {rem['title']}")
            QMessageBox.information(
                self,
                "Z.E.N.I.T.H Reminder",
                f"Reminder due ({rem['remind_at']}):\n\n{rem['title']}",
            )
        self.refresh_all_pages()

    def closeEvent(self, event):
        self.reminder_timer.stop()
        for _name, _label, page in self.pages:
            if hasattr(page, "shutdown"):
                page.shutdown()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(ZENITH_STYLE)

    window = ZenithWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

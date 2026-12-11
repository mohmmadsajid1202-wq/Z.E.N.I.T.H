import faulthandler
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
from gui import hud
from gui.pages.brain import BrainPage
from gui.pages.core import CorePage
from gui.pages.files import FilesPage
from gui.pages.memory import MemoryPage
from gui.pages.routines import RoutinesPage
from gui.pages.tasks import TasksPage
from gui.styles import AVAILABLE_THEMES, DEFAULT_THEME, build_zenith_style, get_theme_palette, resolve_theme_name
from memory_system.manager import MemoryManager


class ZenithWindow(QMainWindow):
    def __init__(self, memory: MemoryManager | None = None):
        super().__init__()
        self.memory = memory or MemoryManager()
        self.memory.initialize()

        self.setWindowTitle(APP_NAME)
        self.resize(1360, 840)
        self.setMinimumSize(880, 580)

        root_widget = hud.HudBackground()
        root_layout = QHBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # LEFT NAVIGATION SIDEBAR
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(148)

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
        self.brain_page = BrainPage(self.memory)
        self.brain_page.theme_changed.connect(self.apply_theme)
        self.pages = [
            ("CORE", "◉  CORE", self.core_page),
            ("TASKS", "✓  TASKS", TasksPage(self.memory)),
            ("ROUTINES","⚡ ROUTINES", RoutinesPage(self.memory)),
            ("MEMORY", "◈  MEMORY", MemoryPage(self.memory)),
            ("FILES", "▤  FILES", FilesPage(self.memory)),
            ("BRAIN", "⚙  BRAIN", self.brain_page),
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

        self._panel_skin = hud.PanelSkin(self)
        # per-widget filters only: an app-wide Python filter can crash Qt silently
        for frame in self.findChildren(QFrame):
            if type(frame) is QFrame and frame.objectName() in hud.PANELS:
                frame.installEventFilter(self._panel_skin)

        # switch to the new look once; later theme choices are respected
        if self.memory.get_setting("hud_applied", "0") != "1":
            self.memory.set_setting("ui_theme", hud.HUD_THEME)
            self.memory.set_setting("hud_applied", "1")
        saved_theme = self.memory.get_setting("ui_theme", DEFAULT_THEME)
        self.apply_theme(saved_theme, persist=False)

    def apply_theme(self, theme_name: str, persist: bool = True):
        resolved = resolve_theme_name(theme_name)
        if persist:
            self.memory.set_setting("ui_theme", resolved)
        hud.set_theme(resolved, get_theme_palette(resolved).accent)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_zenith_style(resolved))
        for _name, _label, page in self.pages:
            if hasattr(page, "apply_theme"):
                page.apply_theme(resolved)
        if hasattr(self, "brain_page") and hasattr(self.brain_page, "theme_combo"):
            idx = self.brain_page.theme_combo.findText(resolved)
            if idx >= 0 and self.brain_page.theme_combo.currentIndex() != idx:
                self.brain_page.theme_combo.blockSignals(True)
                self.brain_page.theme_combo.setCurrentIndex(idx)
                self.brain_page.theme_combo.blockSignals(False)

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
            if hasattr(self.brain_page, "tts_cb"):
                self.brain_page.tts_cb.setChecked(val == "1")
            self.refresh_all_pages()
            return
        if action == "set_theme":
            if payload:
                target = resolve_theme_name(payload)
            else:
                cur = resolve_theme_name(self.memory.get_setting("ui_theme", DEFAULT_THEME))
                idx = AVAILABLE_THEMES.index(cur) if cur in AVAILABLE_THEMES else 0
                target = AVAILABLE_THEMES[(idx + 1) % len(AVAILABLE_THEMES)]
            self.apply_theme(target, persist=True)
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
    faulthandler.enable()  # print a traceback if Qt crashes natively
    app = QApplication(sys.argv)
    app.setStyleSheet(build_zenith_style(DEFAULT_THEME))

    window = ZenithWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

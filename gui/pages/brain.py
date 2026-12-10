from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import AI_MODEL, AVAILABLE_MODELS
from gui.styles import AVAILABLE_THEMES, DEFAULT_THEME, resolve_theme_name
from memory_system.manager import MemoryManager
from tools.builtin import build_default_registry


class BrainPage(QWidget):
    data_changed = Signal()
    theme_changed = Signal(str)

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self.registry = build_default_registry(memory)
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        title = QLabel("BRAIN, MODELS, THEMES & TELEMETRY")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        settings_card = QFrame()
        settings_card.setObjectName("infoCard")
        settings_box = QVBoxLayout(settings_card)
        settings_box.setContentsMargins(14, 12, 14, 12)
        settings_box.setSpacing(10)

        row_top = QHBoxLayout()
        row_top.setSpacing(10)

        row_top.addWidget(QLabel("Active Model:"))
        self.model_combo = QComboBox()
        self.model_combo.addItems(AVAILABLE_MODELS)
        self.model_combo.currentTextChanged.connect(self._save_model_setting)
        row_top.addWidget(self.model_combo, 1)

        row_top.addWidget(QLabel("Theme Palette:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(AVAILABLE_THEMES)
        self.theme_combo.currentTextChanged.connect(self._save_theme_setting)
        row_top.addWidget(self.theme_combo, 1)

        row_top.addWidget(QLabel("User Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Your name")
        self.name_input.setMinimumWidth(140)
        self.name_input.setMaximumWidth(190)
        row_top.addWidget(self.name_input)
        settings_box.addLayout(row_top)

        row_bot = QHBoxLayout()
        row_bot.setSpacing(14)

        self.auto_mem_cb = QCheckBox("Auto Memory Extraction")
        self.tts_cb = QCheckBox("Voice TTS Reply")

        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self._save_settings)

        row_bot.addWidget(self.auto_mem_cb)
        row_bot.addWidget(self.tts_cb)
        row_bot.addStretch()
        row_bot.addWidget(save_btn)
        settings_box.addLayout(row_bot)

        root.addWidget(settings_card)

        panels = QHBoxLayout()
        panels.setSpacing(14)

        # Left: Tool Registry Inspector
        tools_col = QVBoxLayout()
        t_lbl = QLabel("REGISTERED AGENT TOOLS")
        t_lbl.setObjectName("sectionLabel")
        tools_col.addWidget(t_lbl)
        self.tools_list = QListWidget()
        self.tools_list.setWordWrap(True)
        self.tools_list.setUniformItemSizes(False)
        tools_col.addWidget(self.tools_list, 1)

        # Right: Telemetry & Activity Log
        logs_col = QVBoxLayout()
        l_lbl = QLabel("LIVE ACTIVITY & LATENCY TELEMETRY")
        l_lbl.setObjectName("sectionLabel")
        logs_col.addWidget(l_lbl)
        self.activity_table = QTableWidget(0, 3)
        self.activity_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.activity_table.setHorizontalHeaderLabels(["EVENT", "SUMMARY", "TIMESTAMP"])
        self.activity_table.horizontalHeader().setStretchLastSection(True)
        self.activity_table.setColumnWidth(0, 120)
        self.activity_table.setColumnWidth(1, 340)
        logs_col.addWidget(self.activity_table, 1)

        panels.addLayout(tools_col, 2)
        panels.addLayout(logs_col, 3)
        root.addLayout(panels, 1)

    def refresh(self):
        current_model = self.memory.get_setting("ai_model", AI_MODEL)
        idx = self.model_combo.findText(current_model)
        self.model_combo.blockSignals(True)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)

        current_theme = resolve_theme_name(self.memory.get_setting("ui_theme", DEFAULT_THEME))
        t_idx = self.theme_combo.findText(current_theme)
        self.theme_combo.blockSignals(True)
        if t_idx >= 0:
            self.theme_combo.setCurrentIndex(t_idx)
        self.theme_combo.blockSignals(False)

        if not self.name_input.isModified():
            self.name_input.setText(self.memory.get_setting("user_name", "Commander"))
        self.auto_mem_cb.setChecked(self.memory.get_setting("auto_extract_memory", "1") == "1")
        self.tts_cb.setChecked(self.memory.get_setting("tts_enabled", "0") == "1")

        self.tools_list.clear()
        for spec in self.registry.list_specs():
            self.tools_list.addItem(f"[{spec.category.upper()}] {spec.name}\n    {spec.description}")

        logs = self.memory.get_recent_activity(limit=30)
        self.activity_table.setRowCount(len(logs))
        for row_idx, entry in enumerate(logs):
            self.activity_table.setItem(row_idx, 0, QTableWidgetItem(entry["event_type"]))
            self.activity_table.setItem(row_idx, 1, QTableWidgetItem(entry["summary"]))
            self.activity_table.setItem(row_idx, 2, QTableWidgetItem(str(entry["created_at"])))

    def _save_model_setting(self, model_name: str):
        self.memory.set_setting("ai_model", model_name)
        self.memory.log_activity("settings", f"Switched AI model to {model_name}")
        self.data_changed.emit()

    def _save_theme_setting(self, theme_name: str):
        resolved = resolve_theme_name(theme_name)
        self.memory.set_setting("ui_theme", resolved)
        self.memory.log_activity("settings", f"Switched UI theme to {resolved}")
        self.theme_changed.emit(resolved)
        self.data_changed.emit()

    def _save_settings(self):
        self.memory.set_setting("ai_model", self.model_combo.currentText())
        self.memory.set_setting("ui_theme", resolve_theme_name(self.theme_combo.currentText()))
        if self.name_input.text().strip():
            self.memory.set_setting("user_name", self.name_input.text().strip())
        self.name_input.setModified(False)
        self.memory.set_setting("auto_extract_memory", "1" if self.auto_mem_cb.isChecked() else "0")
        self.memory.set_setting("tts_enabled", "1" if self.tts_cb.isChecked() else "0")
        self.memory.log_activity(
            "settings",
            f"Updated Brain settings (model={self.model_combo.currentText()}, theme={self.theme_combo.currentText()})",
        )
        self.theme_changed.emit(resolve_theme_name(self.theme_combo.currentText()))
        self.data_changed.emit()

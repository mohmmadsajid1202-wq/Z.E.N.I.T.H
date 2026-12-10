from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from memory_system.manager import MemoryManager


class MemoryPage(QWidget):
    data_changed = Signal()

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self._memories_by_id = {}
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        title = QLabel("LONG-TERM MEMORY ENGINE")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        filter_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search memories semantically/by keyword...")
        self.search_input.textChanged.connect(self.refresh)

        self.category_filter = QComboBox()
        self.category_filter.addItems(["all", "personal", "preference", "goal", "project", "knowledge", "general"])
        self.category_filter.currentTextChanged.connect(self.refresh)

        filter_row.addWidget(self.search_input, 1)
        filter_row.addWidget(self.category_filter)
        root.addLayout(filter_row)

        add_row = QHBoxLayout()
        self.new_cat = QComboBox()
        self.new_cat.addItems(["general", "personal", "preference", "goal", "project", "knowledge"])
        self.new_info = QLineEdit()
        self.new_info.setPlaceholderText("Add a new memory fact...")
        self.new_importance = QSpinBox()
        self.new_importance.setRange(1, 5)
        self.new_importance.setValue(3)
        self.new_importance.setPrefix("Imp: ")
        add_btn = QPushButton("Save Memory")
        add_btn.setObjectName("primaryButton")
        add_btn.clicked.connect(self.add_memory)

        add_row.addWidget(self.new_cat)
        add_row.addWidget(self.new_info, 1)
        add_row.addWidget(self.new_importance)
        add_row.addWidget(add_btn)
        root.addLayout(add_row)

        self.memories_list = QListWidget()
        self.memories_list.setWordWrap(True)
        self.memories_list.setUniformItemSizes(False)
        root.addWidget(self.memories_list, 1)

        actions = QHBoxLayout()
        edit_btn = QPushButton("Edit Selected")
        edit_btn.setObjectName("secondaryButton")
        edit_btn.clicked.connect(self.edit_selected)

        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("dangerButton")
        del_btn.clicked.connect(self.delete_selected)

        actions.addWidget(edit_btn)
        actions.addWidget(del_btn)
        actions.addStretch()
        root.addLayout(actions)

    def refresh(self):
        self.memories_list.clear()
        self._memories_by_id.clear()

        query = self.search_input.text().strip()
        category = self.category_filter.currentText()

        if query:
            items = self.memory.get_all() if category == "all" else self.memory.get_by_category(category)
            q_lower = query.lower()
            q_words = [w for w in q_lower.split() if w]
            items = [
                m for m in items
                if q_lower in f"{m['category']} {m['information']}".lower()
                or (len(q_words) > 1 and all(w in m["information"].lower() for w in q_words))
            ]
        else:
            items = self.memory.get_all() if category == "all" else self.memory.get_by_category(category)

        for mem in items:
            self._memories_by_id[mem["id"]] = mem
            imp = mem.get("importance", 3)
            hits = mem.get("access_count", 0)
            text = f"[{mem['category'].upper()} | Imp {imp}/5 | Hits {hits}]  {mem['information']}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, mem["id"])
            self.memories_list.addItem(item)

    def add_memory(self):
        info = self.new_info.text().strip()
        if not info:
            return
        self.memory.save(self.new_cat.currentText(), info, importance=self.new_importance.value())
        self.new_info.clear()
        self.refresh()
        self.data_changed.emit()

    def edit_selected(self):
        current = self.memories_list.currentItem()
        if not current:
            return
        mem = self._memories_by_id.get(current.data(Qt.ItemDataRole.UserRole))
        if not mem:
            return
        updated, ok = QInputDialog.getText(self, "Edit Memory", "Information:", text=mem["information"])
        if ok and updated.strip():
            self.memory.update(mem["id"], updated.strip())
            self.refresh()
            self.data_changed.emit()

    def delete_selected(self):
        current = self.memories_list.currentItem()
        if not current:
            return
        self.memory.delete(current.data(Qt.ItemDataRole.UserRole))
        self.refresh()
        self.data_changed.emit()

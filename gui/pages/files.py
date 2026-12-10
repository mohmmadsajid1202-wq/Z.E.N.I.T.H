from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import BASE_DIR
from memory_system.manager import MemoryManager
from tools.file_indexer import index_directory


class IndexWorker(QThread):
    finished_stats = Signal(dict)

    def __init__(self, folder_path: str, db_path=None):
        super().__init__()
        self.folder_path = folder_path
        self.db_path = db_path

    def run(self):
        mem = MemoryManager(db_path=self.db_path)
        mem.initialize()
        stats = index_directory(self.folder_path, mem)
        self.finished_stats.emit(stats)


class FilesPage(QWidget):
    data_changed = Signal()

    def __init__(self, memory: MemoryManager):
        super().__init__()
        self.memory = memory
        self.build_ui()
        self.refresh()

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        title = QLabel("LOCAL FILE INDEX & DOCUMENT SEARCH")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        index_row = QHBoxLayout()
        self.folder_input = QLineEdit(str(BASE_DIR))
        browse_btn = QPushButton("Browse")
        browse_btn.setObjectName("secondaryButton")
        browse_btn.clicked.connect(self.browse_folder)

        self.index_btn = QPushButton("Index Folder")
        self.index_btn.setObjectName("primaryButton")
        self.index_btn.clicked.connect(self.start_indexing)

        index_row.addWidget(self.folder_input, 1)
        index_row.addWidget(browse_btn)
        index_row.addWidget(self.index_btn)
        root.addLayout(index_row)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("cardDetail")
        root.addWidget(self.stats_label)

        search_row = QHBoxLayout()
        self.query_input = QLineEdit()
        self.query_input.setPlaceholderText("Search indexed filenames and document contents...")
        self.query_input.textChanged.connect(self.search_files)
        search_row.addWidget(self.query_input, 1)
        root.addLayout(search_row)

        self.results_list = QListWidget()
        self.results_list.setWordWrap(True)
        self.results_list.setUniformItemSizes(False)
        self.results_list.itemDoubleClicked.connect(self.open_selected_file)
        root.addWidget(self.results_list, 1)

        actions = QHBoxLayout()
        open_file_btn = QPushButton("Open File")
        open_file_btn.setObjectName("primaryButton")
        open_file_btn.clicked.connect(self.open_selected_file)

        open_dir_btn = QPushButton("Open Containing Folder")
        open_dir_btn.setObjectName("secondaryButton")
        open_dir_btn.clicked.connect(self.open_selected_folder)

        clear_btn = QPushButton("Clear Index")
        clear_btn.setObjectName("dangerButton")
        clear_btn.clicked.connect(self.clear_index)

        actions.addWidget(open_file_btn)
        actions.addWidget(open_dir_btn)
        actions.addWidget(clear_btn)
        actions.addStretch()
        root.addLayout(actions)

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Index", self.folder_input.text())
        if folder:
            self.folder_input.setText(folder)

    def start_indexing(self):
        target = self.folder_input.text().strip()
        if not target:
            return
        if not Path(target).is_dir():
            self.stats_label.setText(f"FOLDER NOT FOUND: {target}")
            return
        self.index_btn.setEnabled(False)
        self.index_btn.setText("Indexing...")
        self.worker = IndexWorker(target, db_path=self.memory.db_path)
        self.worker.finished_stats.connect(self._on_index_done)
        self.worker.start()

    def _on_index_done(self, stats: dict):
        self.index_btn.setEnabled(True)
        self.index_btn.setText("Index Folder")
        self.refresh()
        self.data_changed.emit()

    def refresh(self):
        stats = self.memory.get_file_stats()
        kb = round((stats.get("total_bytes") or 0) / 1024, 1)
        self.stats_label.setText(
            f"INDEXED FILES: {stats.get('count', 0)}  |  TOTAL SIZE: {kb} KB  |  LAST INDEXED: {stats.get('last_indexed') or 'Never'}"
        )
        self.search_files()

    def search_files(self):
        self.results_list.clear()
        query = self.query_input.text().strip()
        matches = self.memory.search_files(query, limit=30)
        for item_data in matches:
            preview = (item_data.get("content_preview") or "").replace("\n", " ")[:120]
            label = f"{item_data['filename']}  —  {item_data['path']}"
            if preview:
                label += f"\n    {preview}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, item_data["path"])
            self.results_list.addItem(item)

    def open_selected_file(self):
        current = self.results_list.currentItem()
        if not current:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(current.data(Qt.ItemDataRole.UserRole)))

    def open_selected_folder(self):
        current = self.results_list.currentItem()
        if not current:
            return
        folder = str(Path(current.data(Qt.ItemDataRole.UserRole)).parent)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def clear_index(self):
        self.memory.clear_files()
        self.refresh()
        self.data_changed.emit()

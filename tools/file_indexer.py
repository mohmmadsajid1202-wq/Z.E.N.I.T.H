from pathlib import Path
from typing import Dict, List

from config import BASE_DIR
from memory_system.manager import MemoryManager

EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "downloaded_images",
    ".vscode",
}

TEXT_EXTENSIONS = {
    ".py", ".md", ".txt", ".json", ".yaml", ".yml",
    ".csv", ".log", ".ini", ".toml", ".html", ".css", ".js",
}


def _extract_text_preview(file_path: Path, max_chars: int = 2000) -> str:
    ext = file_path.suffix.lower()
    if ext in TEXT_EXTENSIONS:
        try:
            return file_path.read_text(encoding="utf-8", errors="ignore")[:max_chars]
        except OSError:
            return ""
    if ext == ".pdf":
        try:
            from PySide6.QtPdf import QPdfDocument
            doc = QPdfDocument()
            status = doc.load(str(file_path))
            if status == QPdfDocument.Status.Ready and doc.pageCount() > 0:
                chunks = []
                for page in range(min(3, doc.pageCount())):
                    chunks.append(doc.getAllText(page).text())
                return "\n".join(chunks)[:max_chars]
        except Exception:
            return ""
    return ""


def index_directory(root_dir: Path | str, memory: MemoryManager, max_files: int = 1000) -> Dict[str, int]:
    """Walk root_dir safely and upsert file metadata + content previews into SQLite."""
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        return {"indexed": 0, "skipped": 0}

    indexed = 0
    skipped = 0

    for path in root.rglob("*"):
        if indexed >= max_files:
            break
        if any(part in EXCLUDED_DIRS for part in path.parts):
            continue
        if not path.is_file():
            continue

        try:
            stat = path.stat()
        except OSError:
            skipped += 1
            continue

        if stat.st_size > 2 * 1024 * 1024:
            preview = ""
        else:
            preview = _extract_text_preview(path)

        tokens_text = f"{path.name} {path.parent.name} {preview}".lower()
        memory.upsert_file(
            path=str(path),
            filename=path.name,
            extension=path.suffix.lower(),
            size=stat.st_size,
            mtime=stat.st_mtime,
            content_preview=preview[:600],
            tokens_text=tokens_text[:2500],
        )
        indexed += 1

    memory.log_activity(
        "file_index",
        f"Indexed {indexed} files in {root.name}",
        {"root": str(root), "indexed": indexed, "skipped": skipped},
    )
    return {"indexed": indexed, "skipped": skipped}


def search_local_files(query: str, memory: MemoryManager, limit: int = 10) -> List[Dict]:
    stats = memory.get_file_stats()
    if stats.get("count", 0) == 0:
        index_directory(BASE_DIR, memory)
    return memory.search_files(query, limit=limit)

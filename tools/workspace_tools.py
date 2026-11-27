import os
from pathlib import Path
import re
from typing import List
import webbrowser

from config import BASE_DIR, GENERATED_PROJECTS_DIR


def _slugify(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (name or "").strip()).strip("_").lower()
    return slug[:60] or "project"


def resolve_safe_project_path(project_name: str, relative_path: str, base_dir: Path | None = None) -> Path:
    """Resolve a path strictly inside generated_projects/<project_slug>/, blocking traversal."""
    root = (base_dir or GENERATED_PROJECTS_DIR).resolve()
    project_root = (root / _slugify(project_name)).resolve()

    clean_rel = (relative_path or "").strip().replace("\\", "/")
    if not clean_rel or clean_rel.startswith("/") or ":" in clean_rel:
        raise ValueError(f"Invalid relative file path: '{relative_path}'")

    target = (project_root / clean_rel).resolve()
    try:
        target.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"Path traversal blocked: '{relative_path}'") from exc

    return target


def write_project_file(
    project_name: str,
    relative_path: str,
    content: str,
    base_dir: Path | None = None,
) -> Path:
    target = resolve_safe_project_path(project_name, relative_path, base_dir=base_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content or "", encoding="utf-8")
    return target


def read_project_file(
    project_name: str,
    relative_path: str,
    base_dir: Path | None = None,
) -> str:
    target = resolve_safe_project_path(project_name, relative_path, base_dir=base_dir)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"File not found: {project_name}/{relative_path}")
    return target.read_text(encoding="utf-8", errors="ignore")


def list_project_files(project_name: str, base_dir: Path | None = None) -> List[str]:
    root = (base_dir or GENERATED_PROJECTS_DIR).resolve()
    project_root = (root / _slugify(project_name)).resolve()
    if not project_root.exists():
        return []
    return sorted(
        str(p.relative_to(project_root)).replace("\\", "/")
        for p in project_root.rglob("*")
        if p.is_file()
    )


def open_generated_file(file_path: str, base_dir: Path | None = None) -> str:
    allowed_root = (base_dir or BASE_DIR).resolve()
    target = Path(file_path).resolve()
    try:
        target.relative_to(allowed_root)
    except ValueError:
        return f"Refused to open file outside workspace: {file_path}"

    if not target.exists():
        return f"File does not exist: {target}"

    if target.suffix.lower() in {".html", ".htm"}:
        webbrowser.open(target.as_uri())
        return f"Opened {target.name} in your default browser ({target})."

    if os.name == "nt":
        os.startfile(str(target))
        return f"Opened {target.name} ({target})."

    webbrowser.open(target.as_uri())
    return f"Opened {target.name} ({target})."

from typing import List, Optional
from pydantic import BaseModel, Field

from config import BASE_DIR
from memory_system.manager import MemoryManager
from tools.file_indexer import index_directory, search_local_files
from tools.image_search import fetch_images
from tools.registry import ToolRegistry, ToolResult, ToolSpec
from tools.system_actions import (
    get_desktop_context,
    get_system_status,
    launch_application,
    open_web_url,
    read_clipboard,
    write_clipboard,
)
from tools.task_tools import parse_reminder_time, run_routine
from tools.video_search import fetch_videos, open_video
from tools.web_search import web_search
from tools.workspace_tools import (
    list_project_files,
    open_generated_file,
    read_project_file,
    write_project_file,
)


class MemorySaveArgs(BaseModel):
    category: str = Field(description="One of: personal, preference, goal, project, knowledge, general")
    information: str = Field(description="Concise fact to remember about the user")
    importance: int = Field(default=3, ge=1, le=5, description="Importance score 1-5")


class MemorySearchArgs(BaseModel):
    query: str = Field(description="Topic or keywords to search in saved memories")
    limit: int = Field(default=6, ge=1, le=20)


class DeleteMemoryArgs(BaseModel):
    memory_id: Optional[int] = Field(default=None, description="Specific memory ID to delete")
    query: Optional[str] = Field(default=None, description="Keyword/topic to find and delete matching memory if memory_id is unknown")


class CreateTaskArgs(BaseModel):
    title: str = Field(description="Short title of the task")
    steps: List[str] = Field(default_factory=lambda: ["Plan", "Execute", "Verify"], description="Ordered steps for the task")
    priority: str = Field(default="normal", description="low, normal, or high")


class AdvanceTaskArgs(BaseModel):
    task_id: Optional[int] = Field(default=None, description="Task ID to advance; defaults to most recent active task")


class EmptyArgs(BaseModel):
    pass


class CreateReminderArgs(BaseModel):
    title: str = Field(description="What to remind the user about")
    when: str = Field(description="Time expression like 'in 10 min', 'at 19:30', or ISO datetime")


class FileSearchArgs(BaseModel):
    query: str = Field(description="Filename or content keywords to search locally")
    limit: int = Field(default=8, ge=1, le=25)


class IndexFolderArgs(BaseModel):
    folder_path: str = Field(default=str(BASE_DIR), description="Directory path to index locally")


class LaunchAppArgs(BaseModel):
    app_name: str = Field(description="Application name such as notepad, calculator, chrome, edge, explorer, vscode, terminal")


class OpenUrlArgs(BaseModel):
    url: str = Field(description="http:// or https:// URL to open")


class WriteClipboardArgs(BaseModel):
    text: str = Field(description="Text to copy to clipboard")


class WebSearchArgs(BaseModel):
    query: str = Field(description="Search query for web lookup")
    max_results: int = Field(default=5, ge=1, le=10)


class ImageSearchArgs(BaseModel):
    query: str = Field(description="Image search query")
    max_results: int = Field(default=4, ge=1, le=8)
    size: Optional[str] = Field(default=None, description="Optional size filter: Small, Medium, Large, Wallpaper")
    layout: Optional[str] = Field(default=None, description="Optional layout filter: Square, Tall, Wide")
    type_image: Optional[str] = Field(default=None, description="Optional type: photo, clipart, gif, transparent")


class VideoSearchArgs(BaseModel):
    query: str = Field(description="Video search query")
    max_results: int = Field(default=4, ge=1, le=8)
    resolution: Optional[str] = Field(default=None, description="Optional resolution: high or standard")
    duration: Optional[str] = Field(default=None, description="Optional duration: short, medium, or long")


class PlayVideoArgs(BaseModel):
    index: int = Field(default=1, ge=1, le=10, description="1-based video number from the last video search")


class RunRoutineArgs(BaseModel):
    name: str = Field(description="Routine name or trigger phrase, e.g. 'Study Mode'")


class WriteProjectFileArgs(BaseModel):
    project_name: str = Field(description="Short folder/project name, e.g. 'daily_todo_list'")
    relative_path: str = Field(description="Relative file path inside the project, e.g. 'index.html', 'css/style.css', 'app.js'")
    content: str = Field(description="Full source code or text content to write into the file")


class ReadProjectFileArgs(BaseModel):
    project_name: str = Field(description="Folder/project name inside generated_projects")
    relative_path: str = Field(description="Relative file path inside the project, e.g. 'index.html'")


class ListProjectFilesArgs(BaseModel):
    project_name: str = Field(description="Folder/project name inside generated_projects")


class OpenGeneratedFileArgs(BaseModel):
    file_path: str = Field(description="Absolute path to a generated file inside the workspace, e.g. index.html")


def build_default_registry(memory: MemoryManager) -> ToolRegistry:
    registry = ToolRegistry()

    def _save_memory(args: MemorySaveArgs) -> ToolResult:
        mem_id = memory.save(args.category, args.information, importance=args.importance)
        memory.log_activity("memory_save", f"Saved [{args.category}] memory", {"id": mem_id})
        return ToolResult(ok=True, output=f"Saved memory #{mem_id}: [{args.category}] {args.information}")

    def _search_memory(args: MemorySearchArgs) -> ToolResult:
        items = memory.search(args.query, limit=args.limit)
        if not items:
            return ToolResult(ok=True, output="No matching memories found.", data=[])
        formatted = "\n".join(f"- #{m['id']} [{m['category']}] {m['information']}" for m in items)
        return ToolResult(ok=True, output=formatted, data=items)

    def _delete_memory(args: DeleteMemoryArgs) -> ToolResult:
        if args.memory_id is not None:
            memory.delete(args.memory_id)
            memory.log_activity("memory_delete", f"Deleted memory #{args.memory_id}")
            return ToolResult(ok=True, output=f"Deleted memory #{args.memory_id}.")
        if args.query:
            matches = memory.search(args.query, limit=1)
            if not matches:
                return ToolResult(ok=False, output=f"No memory matched '{args.query}'.")
            target = matches[0]
            memory.delete(target["id"])
            memory.log_activity("memory_delete", f"Deleted memory #{target['id']}: {target['information']}")
            return ToolResult(ok=True, output=f"Deleted memory #{target['id']}: {target['information']}")
        return ToolResult(ok=False, output="Provide either memory_id or query to delete a memory.")

    def _create_task(args: CreateTaskArgs) -> ToolResult:
        task_id = memory.add_task(args.title, steps=args.steps, priority=args.priority)
        memory.log_activity("task_create", f"Created task: {args.title}", {"task_id": task_id})
        return ToolResult(
            ok=True,
            output=f"Created task #{task_id}: '{args.title}' with {len(args.steps)} step(s).",
            data={"task_id": task_id},
        )

    def _list_tasks(_: EmptyArgs) -> ToolResult:
        tasks = memory.get_tasks()
        if not tasks:
            return ToolResult(ok=True, output="No tasks found.", data=[])
        lines = [
            f"- #{t['id']} [{t['status'].upper()}] {t['title']} (Step {t['current_step']}/{t['total_steps']})"
            for t in tasks[:12]
        ]
        return ToolResult(ok=True, output="\n".join(lines), data=tasks)

    def _advance_task(args: AdvanceTaskArgs) -> ToolResult:
        task_id = args.task_id
        if task_id is None:
            active = memory.get_active_task()
            if not active:
                return ToolResult(ok=False, output="No active task to advance.")
            task_id = active["id"]
        updated = memory.advance_task(task_id)
        if not updated:
            return ToolResult(ok=False, output=f"Task #{task_id} not found.")
        memory.log_activity("task_advance", f"Advanced task #{task_id} -> {updated['status']}")
        return ToolResult(
            ok=True,
            output=f"Task #{task_id} '{updated['title']}' is now {updated['status']} (Step {updated['current_step']}/{updated['total_steps']}).",
            data=updated,
        )

    def _create_reminder(args: CreateReminderArgs) -> ToolResult:
        try:
            iso_time = parse_reminder_time(args.when)
        except ValueError as exc:
            return ToolResult(ok=False, output=str(exc))
        rem_id = memory.add_reminder(args.title, iso_time)
        memory.log_activity("reminder_create", f"Reminder '{args.title}' at {iso_time}", {"id": rem_id})
        return ToolResult(ok=True, output=f"Reminder #{rem_id} set for {iso_time}: {args.title}", data={"id": rem_id, "remind_at": iso_time})

    def _list_reminders(_: EmptyArgs) -> ToolResult:
        rems = memory.get_reminders()
        if not rems:
            return ToolResult(ok=True, output="No reminders found.", data=[])
        lines = [f"- #{r['id']} [{r['status']}] {r['remind_at']} — {r['title']}" for r in rems[:12]]
        return ToolResult(ok=True, output="\n".join(lines), data=rems)

    def _search_files(args: FileSearchArgs) -> ToolResult:
        matches = search_local_files(args.query, memory, limit=args.limit)
        if not matches:
            return ToolResult(ok=True, output=f"No indexed files matched '{args.query}'.", data=[])
        lines = [f"- {m['filename']} ({m['path']})" for m in matches]
        return ToolResult(ok=True, output="\n".join(lines), data=matches)

    def _index_folder(args: IndexFolderArgs) -> ToolResult:
        stats = index_directory(args.folder_path, memory)
        return ToolResult(ok=True, output=f"Indexed {stats['indexed']} file(s), skipped {stats['skipped']}.", data=stats)

    def _launch_app(args: LaunchAppArgs) -> ToolResult:
        msg = launch_application(args.app_name)
        ok = msg.startswith("Launched")
        memory.log_activity("app_launch", msg)
        return ToolResult(ok=ok, output=msg)

    def _open_url(args: OpenUrlArgs) -> ToolResult:
        msg = open_web_url(args.url)
        ok = msg.startswith("Opened")
        memory.log_activity("open_url", msg)
        return ToolResult(ok=ok, output=msg)

    def _system_status(_: EmptyArgs) -> ToolResult:
        status = get_system_status()
        return ToolResult(ok=True, output=str(status), data=status)

    def _desktop_context(_: EmptyArgs) -> ToolResult:
        ctx = get_desktop_context()
        return ToolResult(ok=True, output=str(ctx), data=ctx)

    def _read_clip(_: EmptyArgs) -> ToolResult:
        return ToolResult(ok=True, output=read_clipboard())

    def _write_clip(args: WriteClipboardArgs) -> ToolResult:
        return ToolResult(ok=True, output=write_clipboard(args.text))

    def _web_search(args: WebSearchArgs) -> ToolResult:
        results = web_search(args.query, max_results=args.max_results)
        memory.log_activity("web_search", f"Web search: {args.query}", {"count": len(results)})
        if not results:
            return ToolResult(ok=True, output="No web results found.", data=[])
        lines = [f"- {r['title']}\n  {r['href']}\n  {r['body']}" for r in results]
        return ToolResult(ok=True, output="\n".join(lines), data=results)

    def _image_search(args: ImageSearchArgs) -> ToolResult:
        items = fetch_images(
            args.query,
            max_results=args.max_results,
            save_to_disk=True,
            size=args.size,
            layout=args.layout,
            type_image=args.type_image,
        )
        memory.log_activity("image_search", f"Image search: {args.query}", {"count": len(items)})
        if not items:
            return ToolResult(ok=True, output="No accessible images found.", data=[])
        artifacts = [
            {
                "type": "image",
                "path": item["path"],
                "url": item["url"],
                "title": item["title"],
                "is_gif": bool(item.get("is_gif", False)),
            }
            for item in items if item.get("path")
        ]
        summary = "\n".join(f"- {a['title'] or 'Image'}: {a['path']}" for a in artifacts)
        return ToolResult(ok=True, output=f"Downloaded {len(artifacts)} image(s):\n{summary}", data=artifacts, artifacts=artifacts)

    def _video_search(args: VideoSearchArgs) -> ToolResult:
        items = fetch_videos(
            args.query,
            max_results=args.max_results,
            save_to_disk=True,
            resolution=args.resolution,
            duration=args.duration,
        )
        memory.log_activity("video_search", f"Video search: {args.query}", {"count": len(items)})
        if not items:
            return ToolResult(ok=True, output="No videos found.", data=[])
        artifacts = [
            {
                "type": "video",
                "path": item["path"],
                "url": item["url"],
                "title": item["title"],
                "duration": item["duration"],
            }
            for item in items
        ]
        summary = "\n".join(
            f"{i['index']}. {i['title']} ({i['duration'] or 'video'}) — {i['url']}"
            for i in items
        )
        return ToolResult(ok=True, output=summary, data=artifacts, artifacts=artifacts)

    def _play_video(args: PlayVideoArgs) -> ToolResult:
        msg = open_video(args.index)
        ok = msg.startswith("Playing Video")
        memory.log_activity("play_video", msg)
        return ToolResult(ok=ok, output=msg)

    def _run_routine(args: RunRoutineArgs) -> ToolResult:
        routine = memory.match_routine(args.name) or memory.match_routine(f"run {args.name}")
        if not routine:
            return ToolResult(ok=False, output=f"No enabled routine matched '{args.name}'.")
        summary = run_routine(routine, memory)
        return ToolResult(ok=True, output=summary, data=routine)

    def _write_project_file(args: WriteProjectFileArgs) -> ToolResult:
        path = write_project_file(args.project_name, args.relative_path, args.content)
        memory.log_activity("project_write", f"Wrote {args.project_name}/{args.relative_path}", {"path": str(path)})
        return ToolResult(
            ok=True,
            output=f"Created file: {path}",
            data={"path": str(path), "project": args.project_name},
            artifacts=[{"type": "file", "path": str(path), "name": args.relative_path, "project": args.project_name}],
        )

    def _read_project_file(args: ReadProjectFileArgs) -> ToolResult:
        try:
            content = read_project_file(args.project_name, args.relative_path)
            return ToolResult(ok=True, output=content[:12000], data={"project": args.project_name})
        except Exception as exc:
            return ToolResult(ok=False, output=str(exc))

    def _list_project_files(args: ListProjectFilesArgs) -> ToolResult:
        files = list_project_files(args.project_name)
        if not files:
            return ToolResult(ok=True, output=f"No files found in project '{args.project_name}'.", data=[])
        return ToolResult(ok=True, output="\n".join(f"- {f}" for f in files), data=files)

    def _open_generated_file(args: OpenGeneratedFileArgs) -> ToolResult:
        msg = open_generated_file(args.file_path)
        ok = msg.startswith("Opened")
        memory.log_activity("open_file", msg)
        return ToolResult(ok=ok, output=msg)

    specs = [
        ToolSpec("save_memory", "Save an important long-term fact about the user.", MemorySaveArgs, _save_memory, "memory"),
        ToolSpec("search_memory", "Search saved long-term memories relevant to a topic.", MemorySearchArgs, _search_memory, "memory"),
        ToolSpec("delete_memory", "Delete an outdated, duplicate, or unwanted saved memory by ID or query.", DeleteMemoryArgs, _delete_memory, "memory"),
        ToolSpec("create_task", "Create a new tracked multi-step task.", CreateTaskArgs, _create_task, "tasks"),
        ToolSpec("list_tasks", "List tracked tasks and their progress.", EmptyArgs, _list_tasks, "tasks"),
        ToolSpec("advance_task", "Mark the current step of a task complete and move to the next step.", AdvanceTaskArgs, _advance_task, "tasks"),
        ToolSpec("create_reminder", "Schedule a reminder at a specific or relative time.", CreateReminderArgs, _create_reminder, "reminders"),
        ToolSpec("list_reminders", "List scheduled and triggered reminders.", EmptyArgs, _list_reminders, "reminders"),
        ToolSpec("search_local_files", "Search locally indexed files by filename or document content.", FileSearchArgs, _search_files, "files"),
        ToolSpec("index_folder", "Index a local directory so its files can be searched.", IndexFolderArgs, _index_folder, "files"),
        ToolSpec("launch_application", "Launch a safe allowlisted Windows application (notepad, calculator, chrome, edge, explorer, vscode, terminal).", LaunchAppArgs, _launch_app, "system"),
        ToolSpec("open_url", "Open an http/https URL in the default browser.", OpenUrlArgs, _open_url, "system"),
        ToolSpec("get_system_status", "Inspect CPU cores, RAM usage, and disk space on this computer.", EmptyArgs, _system_status, "system"),
        ToolSpec("get_desktop_context", "Inspect the active/background window titles and current clipboard content.", EmptyArgs, _desktop_context, "system"),
        ToolSpec("read_clipboard", "Read current text from the system clipboard.", EmptyArgs, _read_clip, "system"),
        ToolSpec("write_clipboard", "Copy text to the system clipboard.", WriteClipboardArgs, _write_clip, "system"),
        ToolSpec("web_search", "Search the web using DuckDuckGo for current information.", WebSearchArgs, _web_search, "web"),
        ToolSpec("image_search", "Search and download image/GIF thumbnails with optional size, layout, and type filters.", ImageSearchArgs, _image_search, "web"),
        ToolSpec("video_search", "Search videos and return thumbnails, durations, and playable URLs.", VideoSearchArgs, _video_search, "web"),
        ToolSpec("play_video", "Open/play a numbered video from the last video search in the browser.", PlayVideoArgs, _play_video, "web"),
        ToolSpec("run_routine", "Activate a saved automation routine such as Study Mode or Morning Briefing.", RunRoutineArgs, _run_routine, "routines"),
        ToolSpec("write_project_file", "Create or update a real code/webpage/text file inside generated_projects/<project_name>/.", WriteProjectFileArgs, _write_project_file, "workspace"),
        ToolSpec("read_project_file", "Read an existing file inside generated_projects/<project_name>/ before editing it.", ReadProjectFileArgs, _read_project_file, "workspace"),
        ToolSpec("list_project_files", "List files created inside a generated project folder.", ListProjectFilesArgs, _list_project_files, "workspace"),
        ToolSpec("open_generated_file", "Open a generated HTML webpage or file in the user's browser or default app.", OpenGeneratedFileArgs, _open_generated_file, "workspace"),
    ]

    for spec in specs:
        registry.register(spec)

    return registry

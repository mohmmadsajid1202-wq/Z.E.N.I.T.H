import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["ZENITH_TEST_MODE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.brain import ZenithBrain
from core.graph import build_zenith_graph
from core.router import RequestRouter
from memory_extractor import extract_memories, should_extract_memories
from memory_system.manager import MemoryManager
from tools.builtin import build_default_registry
from tools.file_indexer import index_directory, search_local_files
from tools.task_tools import parse_reminder_time, run_routine
from tools.workspace_tools import (
    list_project_files,
    open_generated_file,
    write_project_file,
)


class _FakeCompletions:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


class _FakeGroqClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=_FakeCompletions(responses))


def _make_text_response(text: str):
    msg = SimpleNamespace(content=text, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _make_tool_response(tool_name: str, arguments_json: str, call_id: str = "call_1"):
    tc = SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=tool_name, arguments=arguments_json),
    )
    msg = SimpleNamespace(content="", tool_calls=[tc])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class ZenithSuiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_zenith.db"
        self.memory = MemoryManager(db_path=self.db_path)
        self.memory.initialize()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_memory_ranking_and_supersede(self):
        id1 = self.memory.save("personal", "User lives in Surat", importance=4)
        self.memory.save("project", "Building Z.E.N.I.T.H with LangGraph and PySide6", importance=5)
        self.memory.save("preference", "Prefers dark warm themes", importance=2)

        ranked = self.memory.search("LangGraph assistant project", limit=2)
        self.assertEqual(len(ranked), 2)
        self.assertIn("LangGraph", ranked[0]["information"])

        id2 = self.memory.supersede(id1, "personal", "User lives in Ahmedabad", importance=5)
        self.assertNotEqual(id1, id2)
        active = self.memory.get_all()
        infos = [m["information"] for m in active]
        self.assertIn("User lives in Ahmedabad", infos)
        self.assertNotIn("User lives in Surat", infos)

    def test_tasks_reminders_and_routines(self):
        task_id = self.memory.add_task("Ship v0.2", steps=["Core", "GUI", "Tests"])
        active = self.memory.get_active_task()
        self.assertEqual(active["id"], task_id)
        self.assertEqual(active["current_step"], 1)
        self.assertEqual(active["total_steps"], 3)

        updated = self.memory.advance_task(task_id)
        self.assertEqual(updated["current_step"], 2)
        self.memory.advance_task(task_id)
        done = self.memory.advance_task(task_id)
        self.assertEqual(done["status"], "completed")

        ref = datetime(2026, 11, 25, 13, 0, 0)
        in_15 = parse_reminder_time("in 15 min", now=ref)
        self.assertEqual(in_15, (ref + timedelta(minutes=15)).isoformat(timespec="seconds"))

        at_time = parse_reminder_time("at 19:30", now=ref)
        self.assertEqual(at_time, "2026-11-25T19:30:00")

        rem_id = self.memory.add_reminder("Evening sync", "2026-11-25T12:00:00")
        due = self.memory.get_due_reminders(now_iso="2026-11-25T13:00:00")
        self.assertEqual([r["id"] for r in due], [rem_id])

        study = self.memory.match_routine("please start study mode now")
        self.assertIsNotNone(study)
        summary = run_routine(study, self.memory)
        self.assertIn("Study Mode", summary)
        self.assertIsNotNone(self.memory.get_active_task())

    def test_router_fixes_and_classifications(self):
        router = RequestRouter(memory=self.memory)
        self.assertEqual(router.classify("display photo of mountains"), "image_search")
        self.assertEqual(router.classify("show image of sunset"), "image_search")
        self.assertEqual(router.classify("more images"), "more_images")
        self.assertEqual(router.classify("show my memories"), "memory")
        self.assertEqual(router.classify("start study mode"), "routine")
        self.assertEqual(router.classify("remind me in 10 min to stretch"), "agent_tools")
        self.assertEqual(router.classify("make me a webpage of to do list"), "agent_tools")
        self.assertEqual(router.classify("hello zenith"), "conversation")

    def test_file_indexer_and_tool_registry(self):
        sample_dir = Path(self.tmp_dir.name) / "docs"
        sample_dir.mkdir()
        (sample_dir / "roadmap.md").write_text("LangGraph tool calling upgrade plan", encoding="utf-8")
        (sample_dir / "notes.txt").write_text("Groq Whisper voice pipeline notes", encoding="utf-8")

        stats = index_directory(sample_dir, self.memory)
        self.assertEqual(stats["indexed"], 2)

        matches = search_local_files("Whisper", self.memory)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["filename"], "notes.txt")

        registry = build_default_registry(self.memory)
        bad_launch = registry.execute("launch_application", {"app_name": "rm -rf /"})
        self.assertFalse(bad_launch.ok)
        self.assertIn("allowlist", bad_launch.output)

        bad_url = registry.execute("open_url", {"url": "file:///C:/Windows/System32"})
        self.assertFalse(bad_url.ok)

    def test_workspace_project_builder_and_safety(self):
        projects_root = Path(self.tmp_dir.name) / "generated_projects"
        created = write_project_file(
            "Daily Todo",
            "index.html",
            "<html><body><h1>Todo</h1></body></html>",
            base_dir=projects_root,
        )
        self.assertTrue(created.exists())
        self.assertEqual(list_project_files("Daily Todo", base_dir=projects_root), ["index.html"])

        with self.assertRaises(ValueError):
            write_project_file("Daily Todo", "../escape.txt", "nope", base_dir=projects_root)

        refused = open_generated_file("C:/Windows/System32/notepad.exe", base_dir=projects_root)
        self.assertIn("Refused", refused)

    def test_agentic_graph_tool_calling_loop(self):
        fake_client = _FakeGroqClient([
            _make_tool_response("create_task", '{"title": "Demo Task", "steps": ["Step A", "Step B"]}'),
            _make_text_response("I created Demo Task with 2 steps for you."),
        ])
        brain = ZenithBrain(client=fake_client, model="openai/gpt-oss-20b")
        registry = build_default_registry(self.memory)
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=registry)

        result = graph.invoke({
            "messages": [{"role": "user", "content": "create task Demo Task"}],
            "user_input": "create task Demo Task",
            "ui_mode": True,
        })

        self.assertIn("Demo Task", result["response"])
        self.assertEqual(len(result["tool_calls_log"]), 1)
        self.assertEqual(result["tool_calls_log"][0]["tool"], "create_task")
        self.assertTrue(result["tool_calls_log"][0]["ok"])

        tasks = self.memory.get_tasks()
        self.assertEqual(tasks[0]["title"], "Demo Task")

    def test_memory_extractor_with_mock(self):
        fake_client = _FakeGroqClient([
            _make_text_response(
                '{"memories": [{"category": "goal", "information": "Become an AI developer", "importance": 5, "replaces_id": null}]}'
            )
        ])
        extracted = extract_memories(fake_client, "My goal is to become an AI developer.")
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0]["category"], "goal")
        self.assertEqual(extracted[0]["importance"], 5)

    def test_brain_model_not_found_fallback(self):
        class _FallbackCompletions:
            def __init__(self):
                self.models_tried = []

            def create(self, **kwargs):
                model = kwargs["model"]
                self.models_tried.append(model)
                if model == "missing/model-404":
                    raise RuntimeError("Error code: 404 - {'error': {'code': 'model_not_found'}}")
                return _make_text_response("Recovered with default model")

        fake = SimpleNamespace(chat=SimpleNamespace(completions=_FallbackCompletions()))
        brain = ZenithBrain(client=fake, model="missing/model-404")
        reply = brain.generate_response([{"role": "user", "content": "hello"}])
        self.assertEqual(reply, "Recovered with default model")
        self.assertEqual(fake.chat.completions.models_tried, ["missing/model-404", "openai/gpt-oss-20b"])

    def test_streaming_conversation_and_memory_filter(self):
        self.assertFalse(should_extract_memories("hello"))
        self.assertFalse(should_extract_memories("what is LangGraph?"))
        self.assertTrue(should_extract_memories("I am learning LangGraph and PySide6"))
        self.assertTrue(should_extract_memories("What is my favorite language?"))

        chunks = [
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello "))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Sajid!"))]),
        ]
        fake_client = _FakeGroqClient([iter(chunks)])
        brain = ZenithBrain(client=fake_client, model="openai/gpt-oss-20b")
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=build_default_registry(self.memory))

        seen_tokens = []
        result = graph.invoke({
            "messages": [{"role": "user", "content": "hello"}],
            "user_input": "hello",
            "stream_callback": seen_tokens.append,
        })
        self.assertEqual("".join(seen_tokens), "Hello Sajid!")
        self.assertEqual(result["response"], "Hello Sajid!")
        self.assertTrue(result["streamed"])
        # Conversation fast-path should NOT attach 17 tool schemas
        self.assertNotIn("tools", fake_client.chat.completions.calls[0])

    def test_gui_offscreen_instantiation(self):
        from PySide6.QtWidgets import QApplication
        from gui.main_window import ZenithWindow

        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)
        window = ZenithWindow(memory=self.memory)
        self.assertEqual(len(window.pages), 6)
        window.core_page._append_chat_html("YOU", "Hello Z.E.N.I.T.H")
        window.core_page._append_chat_html("Z.E.N.I.T.H", "Ready.", tools=["get_system_status"])
        pixmap = window.core_page.grab()
        self.assertFalse(pixmap.isNull())
        for idx in range(6):
            window.switch_page(idx)
        window.close()


if __name__ == "__main__":
    unittest.main()

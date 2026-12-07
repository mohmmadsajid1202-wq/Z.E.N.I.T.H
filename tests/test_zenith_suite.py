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
from core.router import RequestRouter, is_meta_question, is_private_request, needs_desktop_context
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
        self.assertEqual(router.classify("what do you remember?"), "memory")
        self.assertEqual(router.classify("what can you remember?"), "conversation")
        self.assertEqual(router.classify("start study mode"), "routine")
        self.assertEqual(router.classify("remind me in 10 min to stretch"), "agent_tools")
        self.assertEqual(router.classify("set a timer for 5 min"), "agent_tools")
        self.assertEqual(router.classify("get me wallpapers of taj mahal"), "image_search")
        self.assertEqual(router.classify("make me a webpage of to do list"), "agent_tools")
        self.assertEqual(router.classify("hello zenith"), "conversation")

        # Negation & meta-question intelligence
        self.assertEqual(router.classify("don't open chrome"), "conversation")
        self.assertEqual(router.classify("do not start study mode"), "conversation")
        self.assertEqual(router.classify("never show my memories"), "conversation")
        self.assertEqual(router.classify("don't show image of cats"), "conversation")
        self.assertEqual(router.classify("why did you show my memories?"), "conversation")
        self.assertEqual(router.classify("i asked what can you not what do you"), "conversation")
        self.assertEqual(router.classify("forget my old project memory"), "agent_tools")
        self.assertTrue(is_meta_question("i asked what can you not what do you"))
        self.assertTrue(is_private_request("keep this private, my pin is 1234"))
        self.assertTrue(is_private_request("off the record please"))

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
        self.assertEqual(fake_client.chat.completions.calls[0].get("reasoning_effort"), "low")
        sys_prompt = brain._build_system_prompt()
        self.assertIn("what you *can* remember", sys_prompt)

    def test_meta_question_skips_memory_injection_and_delete_tool(self):
        self.memory.save("personal", "User prefers to be called S", importance=5)
        fake_client = _FakeGroqClient([_make_text_response("I can remember preferences, goals, and projects.")])
        brain = ZenithBrain(client=fake_client, model="openai/gpt-oss-20b")
        registry = build_default_registry(self.memory)
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=registry)

        result = graph.invoke({
            "messages": [
                {"role": "user", "content": "what do you remember?"},
                {"role": "assistant", "content": "Here is what I remember:\n- [personal] User prefers to be called S"},
                {"role": "user", "content": "what can you remember?"},
            ],
            "user_input": "what can you remember?",
        })
        self.assertEqual(result["memories"], [])
        sent_messages = fake_client.chat.completions.calls[0]["messages"]
        combined = " ".join(m["content"] for m in sent_messages)
        self.assertNotIn("User prefers to be called S", combined)

        del_res = registry.execute("delete_memory", {"query": "called S"})
        self.assertTrue(del_res.ok)
        self.assertEqual(self.memory.get_all(), [])

    def test_image_search_parallel_hd_thumbnails(self):
        from io import BytesIO
        from unittest.mock import patch
        from PIL import Image
        import tools.image_search as img_mod

        buf = BytesIO()
        Image.new("RGB", (1200, 900), color=(40, 120, 200)).save(buf, format="JPEG")
        sample_jpeg = buf.getvalue()

        fake_results = [
            {"image": f"https://example.com/img{i}.jpg", "thumbnail": f"https://example.com/t{i}.jpg", "title": f"Img {i}"}
            for i in range(4)
        ]

        class _Resp:
            content = sample_jpeg
            def raise_for_status(self):
                return None

        with patch.object(img_mod, "search_images", return_value=fake_results), \
             patch.object(img_mod.requests, "get", return_value=_Resp()):
            items = img_mod.fetch_images("show me an image of mountain", max_results=3, save_to_disk=False)

        self.assertEqual(len(items), 3)
        decoded = Image.open(BytesIO(items[0]["bytes"]))
        self.assertGreater(decoded.width, 320)
        self.assertGreater(decoded.height, 220)
        self.assertLessEqual(decoded.width, img_mod.IMAGE_MAX_WIDTH)
        self.assertLessEqual(decoded.height, img_mod.IMAGE_MAX_HEIGHT)

    def test_contextual_followup_intelligence_across_turns(self):
        from unittest.mock import patch
        import tools.workspace_tools as ws_mod

        fake_client = _FakeGroqClient([
            _make_text_response("You're welcome!"),
            _make_text_response("Quantum computing uses qubits."),
            _make_tool_response("write_project_file", '{"project_name": "demo_todo", "relative_path": "index.html", "content": "<h1>Todo</h1>"}'),
            _make_text_response("Built demo_todo."),
            _make_text_response("Added dark mode to demo_todo."),
        ])
        brain = ZenithBrain(client=fake_client, model="openai/gpt-oss-20b")
        registry = build_default_registry(self.memory)
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=registry)

        seen_queries = []

        def _fake_fetch(query, max_results=4, save_to_disk=True):
            seen_queries.append(query)
            return [{"url": "https://example.com/a.jpg", "title": query, "bytes": b"123", "path": None}]

        with patch("core.graph.fetch_images", side_effect=_fake_fetch), \
             patch("core.graph.fetch_more_images", return_value=[{"url": "https://example.com/b.jpg", "title": "more", "bytes": b"123", "path": None}]), \
             patch.object(ws_mod, "GENERATED_PROJECTS_DIR", Path(self.tmp_dir.name) / "gen"):
            # Turn 1: initial image request
            r1 = graph.invoke({"messages": [{"role": "user", "content": "show me image of kriti sanon"}], "user_input": "show me image of kriti sanon", "ui_mode": True})
            self.assertEqual(r1["intent"], "image_search")

            # Turn 2: elliptical follow-up "with red dress"
            r2 = graph.invoke({"messages": [{"role": "user", "content": "with red dress"}], "user_input": "with red dress", "ui_mode": True})
            self.assertEqual(r2["intent"], "image_search")
            self.assertEqual(seen_queries[-1], "kriti sanon with red dress")

            # Turn 3: modifier swap "in blue saree"
            r3 = graph.invoke({"messages": [{"role": "user", "content": "in blue saree"}], "user_input": "in blue saree", "ui_mode": True})
            self.assertEqual(r3["intent"], "image_search")
            self.assertEqual(seen_queries[-1], "kriti sanon in blue saree")

            # Turn 4: "more"
            r4 = graph.invoke({"messages": [{"role": "user", "content": "more"}], "user_input": "more", "ui_mode": True})
            self.assertEqual(r4["intent"], "more_images")

            # Turn 4b: casual ack "nice" preserves context, then trailing refinement "white colour show image" -> "kriti sanon white colour"
            r_ack = graph.invoke({"messages": [{"role": "user", "content": "nice"}], "user_input": "nice", "ui_mode": True})
            self.assertEqual(r_ack["intent"], "conversation")

            r4b = graph.invoke({"messages": [{"role": "user", "content": "white colour show image"}], "user_input": "white colour show image", "ui_mode": True})
            self.assertEqual(r4b["intent"], "image_search")
            self.assertEqual(seen_queries[-1], "kriti sanon white colour")

            r4c = graph.invoke({"messages": [{"role": "user", "content": "black colour show image"}], "user_input": "black colour show image", "ui_mode": True})
            self.assertEqual(r4c["intent"], "image_search")
            self.assertEqual(seen_queries[-1], "kriti sanon black colour")

            r4d = graph.invoke({"messages": [{"role": "user", "content": "show me gif"}], "user_input": "show me gif", "ui_mode": True})
            self.assertEqual(r4d["intent"], "image_search")
            self.assertEqual(seen_queries[-1], "kriti sanon as gif")

            # Turn 5: unrelated question does not stay stuck in images
            r5 = graph.invoke({"messages": [{"role": "user", "content": "what is quantum computing?"}], "user_input": "what is quantum computing?", "ui_mode": True})
            self.assertEqual(r5["intent"], "conversation")

            # Turn 6 & 7: project creation followed by short follow-up "add dark mode"
            r6 = graph.invoke({"messages": [{"role": "user", "content": "make me a webpage of todo list"}], "user_input": "make me a webpage of todo list", "ui_mode": True})
            self.assertEqual(r6["intent"], "agent_tools")

            r7 = graph.invoke({"messages": [{"role": "user", "content": "add dark mode"}], "user_input": "add dark mode", "ui_mode": True})
            self.assertEqual(r7["intent"], "agent_tools")
            sys_msg = fake_client.chat.completions.calls[-1]["messages"][0]["content"]
            self.assertIn("demo_todo", sys_msg)

    def test_image_filters_gif_and_video_preview_flow(self):
        from io import BytesIO
        from unittest.mock import patch
        from PIL import Image
        import tools.image_search as img_mod
        import tools.video_search as vid_mod

        cleaned, filters = img_mod.parse_image_filters("iron man portrait wallpaper as gif")
        self.assertEqual(filters["size"], "Wallpaper")
        self.assertEqual(filters["layout"], "Tall")
        self.assertEqual(filters["type_image"], "gif")
        self.assertIn("gif", cleaned.lower())
        self.assertEqual(img_mod.clean_query("white colour show image"), "white colour")
        self.assertEqual(img_mod.clean_query("show image white colour"), "white colour")
        self.assertEqual(vid_mod.clean_video_query("langgraph show video"), "langgraph")

        gif_buf = BytesIO()
        frames = [Image.new("RGB", (60, 60), c) for c in ((255, 0, 0), (0, 255, 0))]
        frames[0].save(gif_buf, format="GIF", save_all=True, append_images=frames[1:], loop=0, duration=100)
        gif_bytes = gif_buf.getvalue()

        class _GifResp:
            content = gif_bytes
            def raise_for_status(self):
                return None

        with patch.object(img_mod.requests, "get", return_value=_GifResp()):
            kept = img_mod.download_thumbnail("https://example.com/anim.gif", keep_gif=True)
        self.assertEqual(kept, gif_bytes)

        # Regression: "show me a gif of iron man" must preserve type_image="gif" after clean_query
        with patch.object(img_mod, "search_images", return_value=[{"image": "https://example.com/im.gif", "title": "IM"}]) as mock_si, \
             patch.object(img_mod.requests, "get", return_value=_GifResp()):
            gif_items = img_mod.fetch_images("show me a gif of iron man", max_results=1, save_to_disk=False)
        self.assertEqual(mock_si.call_args[1]["type_image"], "gif")
        self.assertEqual(mock_si.call_args[0][0], "iron man gif")
        self.assertTrue(gif_items[0]["is_gif"])

        fake_videos = [{
            "title": "LangGraph Crash Course",
            "content": "https://www.youtube.com/watch?v=demo123",
            "duration": "12:30",
            "publisher": "YouTube",
            "images": {"large": "https://example.com/thumb.jpg"},
        }]
        jpg_buf = BytesIO()
        Image.new("RGB", (320, 180), (20, 80, 160)).save(jpg_buf, format="JPEG")

        class _ThumbResp:
            content = jpg_buf.getvalue()
            def raise_for_status(self):
                return None

        brain = ZenithBrain(client=_FakeGroqClient([]), model="openai/gpt-oss-20b")
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=build_default_registry(self.memory))

        with patch.object(vid_mod, "search_videos", return_value=fake_videos) as mock_sv, \
             patch.object(img_mod.requests, "get", return_value=_ThumbResp()), \
             patch.object(vid_mod.webbrowser, "open") as mock_open:
            v1 = graph.invoke({
                "messages": [{"role": "user", "content": "show me a video of LangGraph"}],
                "user_input": "show me a video of LangGraph",
                "ui_mode": False,
            })
            self.assertEqual(v1["intent"], "video_search")
            self.assertIn("1 video", v1["response"])

            v2 = graph.invoke({
                "messages": [{"role": "user", "content": "short show video"}],
                "user_input": "short show video",
                "ui_mode": False,
            })
            self.assertEqual(v2["intent"], "video_search")
            self.assertEqual(mock_sv.call_args[1]["duration"], "short")

            v3 = graph.invoke({
                "messages": [{"role": "user", "content": "play 1"}],
                "user_input": "play 1",
                "ui_mode": False,
            })
            self.assertEqual(v3["intent"], "play_video")
            mock_open.assert_called_once_with("https://www.youtube.com/watch?v=demo123")

    def test_desktop_window_and_clipboard_copilot(self):
        from unittest.mock import patch
        import tools.system_actions as sys_mod

        self.assertTrue(needs_desktop_context("fix this error"))
        self.assertTrue(needs_desktop_context("explain what i copied"))
        self.assertFalse(needs_desktop_context("hello"))
        self.assertFalse(needs_desktop_context("don't save this, explain this"))
        self.assertFalse(needs_desktop_context("fix it", last_context={"intent": "image_search"}))

        fake_win = SimpleNamespace(title="main.py - Visual Studio Code")
        fake_gw = SimpleNamespace(
            getActiveWindow=lambda: fake_win,
            getAllTitles=lambda: ["Z.E.N.I.T.H", "main.py - Visual Studio Code", "WezTerm", ""],
        )

        traceback_text = "Traceback (most recent call last):\n  File 'app.py', line 4\nZeroDivisionError: division by zero"

        with patch.dict(sys.modules, {"pygetwindow": fake_gw}), \
             patch.object(sys_mod.pyperclip, "paste", return_value=traceback_text):
            ctx = sys_mod.get_desktop_context()
            self.assertEqual(ctx["active_window"], "main.py - Visual Studio Code")
            self.assertEqual(ctx["recent_windows"], ["main.py - Visual Studio Code", "WezTerm"])
            self.assertEqual(ctx["clipboard_kind"], "error_or_traceback")

            fake_client = _FakeGroqClient([
                _make_text_response("Hello!"),
                _make_text_response("You divided by zero on line 4 of app.py."),
            ])
            brain = ZenithBrain(client=fake_client, model="openai/gpt-oss-20b")
            registry = build_default_registry(self.memory)
            graph = build_zenith_graph(memory=self.memory, brain=brain, registry=registry)

            # Normal greeting must NOT pull clipboard
            r_hello = graph.invoke({"messages": [{"role": "user", "content": "hello"}], "user_input": "hello"})
            self.assertEqual(r_hello.get("desktop_context"), {})
            self.assertNotIn("ZeroDivisionError", fake_client.chat.completions.calls[0]["messages"][0]["content"])

            # Deictic prompt automatically pulls active window + clipboard
            r_fix = graph.invoke({"messages": [{"role": "user", "content": "fix this error"}], "user_input": "fix this error"})
            self.assertEqual(r_fix["desktop_context"]["clipboard_kind"], "error_or_traceback")
            sys_prompt = fake_client.chat.completions.calls[1]["messages"][0]["content"]
            self.assertIn("ZeroDivisionError", sys_prompt)
            self.assertIn("Visual Studio Code", sys_prompt)

            tool_res = registry.execute("get_desktop_context", {})
            self.assertTrue(tool_res.ok)
            self.assertEqual(tool_res.data["active_window"], "main.py - Visual Studio Code")

    def test_gui_offscreen_instantiation(self):
        from PySide6.QtWidgets import QApplication
        from gui.main_window import ZenithWindow

        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)
        window = ZenithWindow(memory=self.memory)
        self.assertEqual(len(window.pages), 6)
        window.core_page._append_chat_html("YOU", "Hello Z.E.N.I.T.H")
        window.core_page._append_chat_html("Z.E.N.I.T.H", "Ready.", tools=["get_system_status"])

        # Verify animated GIF rendering uses AnimatedGifLabel in CorePage
        from PIL import Image
        gif_path = Path(self.tmp_dir.name) / "anim.gif"
        frames = [Image.new("RGB", (60, 60), c) for c in ((255, 0, 0), (0, 255, 0))]
        frames[0].save(gif_path, format="GIF", save_all=True, append_images=frames[1:], loop=0, duration=100)
        window.core_page._render_artifacts([{"type": "image", "path": str(gif_path), "title": "Anim", "is_gif": True}])
        self.assertEqual(len(window.core_page._active_movies), 1)
        anim = window.core_page._active_movies[0]
        self.assertEqual(anim.current_frame_index(), 0)
        anim._next_frame()
        self.assertEqual(anim.current_frame_index(), 1)

        pixmap = window.core_page.grab()
        self.assertFalse(pixmap.isNull())
        for idx in range(6):
            window.switch_page(idx)
        window.close()

    def test_qa_bugfix_regressions(self):
        import subprocess
        from tools.system_actions import open_web_url
        from PySide6.QtWidgets import QAbstractItemView, QApplication
        from gui.main_window import ZenithWindow

        # 1. Malformed IPv6 URL must return refusal string instead of raising ValueError
        res_url = open_web_url("http://[invalid")
        self.assertIn("Refused", res_url)

        # 2. Invalid reminder times must raise ValueError instead of clamping to 23:59
        ref = datetime(2026, 12, 2, 12, 0, 0)
        with self.assertRaises(ValueError):
            parse_reminder_time("25:99", now=ref)
        with self.assertRaises(ValueError):
            parse_reminder_time("in 0 min", now=ref)
        with self.assertRaises(ValueError):
            parse_reminder_time("not a time", now=ref, strict=True)

        # 3. Media command skipped by memory extractor; short negated/error phrases not hijacked as media follow-ups
        self.assertFalse(should_extract_memories("show me gif of iron man"))
        router = RequestRouter(memory=self.memory)
        media_ctx = {"intent": "image_search", "base_subject": "iron man", "subject": "iron man as gif"}
        self.assertEqual(router.classify("don't open notepad", last_context=media_ctx), "conversation")
        self.assertEqual(router.classify("trigger_api_error", last_context=media_ctx), "conversation")
        self.assertEqual(router.resolve("with red dress", last_context=media_ctx)[0], "image_search")

        # 4. CLI EOF exits cleanly instead of infinite loop
        proc = subprocess.run(
            [sys.executable, "-B", "main.py"],
            cwd=str(Path(__file__).resolve().parent.parent),
            input="",
            text=True,
            capture_output=True,
            timeout=10,
            env={**os.environ, "ZENITH_TEST_MODE": "1"},
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Goodbye!", proc.stdout)

        # 5. GUI regressions across Core, Routines, Memory, Files, Brain, Tasks
        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)
        win = ZenithWindow(memory=self.memory)
        pages = {name: page for name, _lbl, page in win.pages}

        # Clear conversation resets last_turn_context
        self.memory.set_setting("last_turn_context", '{"intent": "image_search", "subject": "mars"}')
        win.core_page.clear_conversation()
        self.assertEqual(self.memory.get_setting("last_turn_context", ""), "")

        # Routines Toggle preserves selection
        rp = pages["ROUTINES"]
        rp.refresh()
        rp.routines_list.setCurrentRow(0)
        rp.toggle_selected()
        self.assertEqual(rp.routines_list.currentRow(), 0)
        self.assertTrue(rp.routines_list.wordWrap())

        # MemoryPage wildcard '%' filter returns only exact substring matches
        mp = pages["MEMORY"]
        self.memory.save("work", "Testing 100% coverage", importance=3)
        self.memory.save("work", "Unrelated note", importance=3)
        mp.search_input.setText("%")
        mp.refresh()
        self.assertEqual(mp.memories_list.count(), 1)
        self.assertTrue(mp.memories_list.wordWrap())

        # BrainPage read-only telemetry, wordWrap, and model switch preserving unsaved name_input
        bp = pages["BRAIN"]
        bp.refresh()
        self.assertEqual(bp.activity_table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        self.assertTrue(bp.tools_list.wordWrap())
        bp.name_input.setText("Unsaved Name")
        bp.name_input.setModified(True)
        other_idx = 1 if bp.model_combo.count() > 1 and bp.model_combo.currentIndex() == 0 else 0
        bp.model_combo.setCurrentIndex(other_idx)
        self.assertNotEqual(self.memory.get_setting("user_name"), "Unsaved Name")

        # FilesPage nonexistent directory message + wordWrap
        fp = pages["FILES"]
        self.assertTrue(fp.results_list.wordWrap())
        fp.folder_input.setText(str(Path(self.tmp_dir.name) / "missing_folder_xyz"))
        fp.start_indexing()
        self.assertIn("FOLDER NOT FOUND", fp.stats_label.text())

        # TasksPage invalid time rejected cleanly
        tp = pages["TASKS"]
        tp.rem_title_input.setText("Bad time")
        tp.rem_when_input.setText("25:99")
        tp.add_reminder()
        self.assertEqual(self.memory.get_reminders(), [])

        win.close()

    def test_tasks_page_upgrades(self):
        from unittest.mock import patch
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        import gui.pages.tasks as tasks_mod
        from gui.main_window import ZenithWindow

        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)
        win = ZenithWindow(memory=self.memory)
        tp = next(pg for name, _lbl, pg in win.pages if name == "TASKS")

        # 1. Simple chat-box task creation (no steps field or checklist UI)
        self.assertFalse(hasattr(tp, "task_steps_input"))
        self.assertFalse(hasattr(tp, "steps_list"))
        tp.countdown_interval_ms = 40  # Fast ticks for unit test while verifying full 10 -> 1 countdown

        demo_html = Path(self.tmp_dir.name) / "pomodoro.html"
        demo_html.write_text("<h1>Pomodoro</h1>", encoding="utf-8")

        def _fake_graph_invoke(state):
            cb = state.get("event_callback")
            if cb:
                cb({"type": "thinking", "step": 1, "model": "openai/gpt-oss-20b"})
                cb({"type": "tool_start", "tool": "write_project_file", "arguments": '{"project_name": "pomo", "relative_path": "pomodoro.html"}'})
                cb({"type": "tool_done", "tool": "write_project_file", "ok": True, "output": f"Created file: {demo_html}"})
            return {
                "response": "Built a clean dark-themed Pomodoro timer webpage.",
                "tool_calls_log": [{"tool": "write_project_file"}],
                "artifacts": [{"type": "file", "path": str(demo_html), "name": "pomodoro.html", "project": "pomo"}],
            }

        fake_graph = SimpleNamespace(invoke=_fake_graph_invoke)
        launched = []

        tp.task_title_input.setText("Build a Pomodoro timer webpage")
        with patch.object(tasks_mod, "zenith_graph", fake_graph), \
             patch.object(tasks_mod, "launch_target_artifact", side_effect=lambda p: launched.append(p) or f"Opened {p}"):
            tp.add_and_run_task()
            ticks = 0
            while (tp.runner is not None and tp.runner.isRunning() or tp._launch_dialog is None) and ticks < 200:
                QTest.qWait(10)
                ticks += 1

            # Live Claude-Code events + summary must be visible in chat
            chat_txt = tp.execution_output.toPlainText()
            self.assertIn("BINDING", chat_txt)
            self.assertIn("WORKING", chat_txt)
            self.assertIn("write_project_file", chat_txt)
            self.assertIn("WHAT WAS MADE", chat_txt)
            self.assertIn("Pomodoro timer webpage", chat_txt)

            # Countdown dialog starts at 10 and ticks 9..1 before auto-launching
            dlg = tp._launch_dialog
            self.assertIsNotNone(dlg)
            self.assertGreaterEqual(dlg.remaining, 9)
            seen_counts = [dlg.countdown_lbl.text()]
            while dlg.isVisible() and len(seen_counts) < 25:
                QTest.qWait(15)
                txt = dlg.countdown_lbl.text()
                if txt != seen_counts[-1]:
                    seen_counts.append(txt)
            QTest.qWait(30)

            for expected in ("9", "8", "7", "6", "5", "4", "3", "2", "1"):
                self.assertIn(expected, seen_counts)
            self.assertEqual(launched, [str(demo_html)])

        # 2. Clear completed keeps active tasks, deletes DONE ones, and clear_output clears chat feed
        self.assertEqual(self.memory.get_tasks()[0]["status"], "completed")
        tp.task_title_input.setText("Active Followup Task")
        tp.add_task()
        self.assertEqual(len(self.memory.get_tasks()), 2)
        tp.clear_completed_tasks()
        remaining_tasks = self.memory.get_tasks()
        self.assertEqual(len(remaining_tasks), 1)
        self.assertEqual(remaining_tasks[0]["title"], "Active Followup Task")

        tp.clear_output()
        self.assertEqual(tp.execution_output.toPlainText().strip(), "")

        tp.tasks_list.setCurrentRow(0)
        tp.delete_selected_task()
        self.assertEqual(self.memory.get_tasks(), [])

        win.close()

    def test_in_chat_video_playback(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication, QPushButton
        from gui.main_window import ZenithWindow
        from gui.pages.core import build_video_embed_url
        import tools.video_search as vid_mod

        # 1. URL normalization checks (YouTube normalized to /watch for QtWebEngine playback)
        self.assertEqual(
            build_video_embed_url("https://www.youtube.com/watch?v=k0A5cMcNHs0"),
            "https://www.youtube.com/watch?v=k0A5cMcNHs0",
        )
        self.assertEqual(
            build_video_embed_url("https://youtu.be/zQn4rhDt0lo"),
            "https://www.youtube.com/watch?v=zQn4rhDt0lo",
        )
        self.assertEqual(
            build_video_embed_url("", embed_url="https://www.youtube.com/embed/Wb8Tq_HD4E8"),
            "https://www.youtube.com/watch?v=Wb8Tq_HD4E8",
        )
        self.assertEqual(build_video_embed_url("javascript:alert(1)"), "")

        # 2. Graph play_video_handler returns in-chat video_play artifact in ui_mode=True
        vid_mod.last_video_results = [{
            "index": 1,
            "title": "Thor Scene",
            "url": "https://www.youtube.com/watch?v=k0A5cMcNHs0",
            "embed_url": "",
            "duration": "2:36",
            "publisher": "YouTube",
            "bytes": None,
            "path": None,
        }]
        brain = ZenithBrain(client=_FakeGroqClient([]), model="openai/gpt-oss-20b")
        graph = build_zenith_graph(memory=self.memory, brain=brain, registry=build_default_registry(self.memory))

        with patch.object(vid_mod.webbrowser, "open") as mock_open:
            res = graph.invoke({
                "messages": [{"role": "user", "content": "play 1"}],
                "user_input": "play 1",
                "ui_mode": True,
            })
            mock_open.assert_not_called()
        self.assertEqual(res["intent"], "play_video")
        self.assertEqual(len(res["artifacts"]), 1)
        self.assertEqual(res["artifacts"][0]["type"], "video_play")
        self.assertIn("Playing Video #1 in chat", res["response"])

        # 3. CorePage plays inside InlineVideoPlayer on thumbnail click & "play 1" without clearing thumbnails
        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)
        win = ZenithWindow(memory=self.memory)
        self.addCleanup(win.close)
        core = win.core_page

        loaded_calls = []
        fake_view = SimpleNamespace(
            setVisible=lambda _v: None,
            setHtml=lambda html_txt, base_url=None: loaded_calls.append(("html", html_txt, base_url.toString() if base_url else "")),
            setUrl=lambda u: loaded_calls.append(("url", u.toString())),
        )
        core.video_player._web_view = fake_view
        core._render_artifacts([{
            "type": "video",
            "url": "https://www.youtube.com/watch?v=k0A5cMcNHs0",
            "embed_url": "",
            "title": "Thor Scene",
            "duration": "2:36",
            "path": None,
        }])
        thumb_btns = core.artifacts_container.findChildren(QPushButton)
        self.assertEqual(len(thumb_btns), 1)
        thumb_btns[0].click()
        self.assertEqual(len(loaded_calls), 1)
        self.assertEqual(loaded_calls[0], ("url", "https://www.youtube.com/watch?v=k0A5cMcNHs0"))

        # Playing via video_play artifact preserves existing thumbnails
        core._render_artifacts(res["artifacts"])
        self.assertEqual(len(loaded_calls), 2)
        self.assertEqual(len(core.artifacts_container.findChildren(QPushButton)), 1)

        core.clear_conversation()
        self.assertEqual(loaded_calls[-1], ("url", "about:blank"))
        self.assertFalse(core.video_player.isVisible())

        # Ordered list in assistant reply must NOT number the next YOU bubble as "3. YOU"
        core._append_chat_html("Z.E.N.I.T.H", "1. First video\n2. Second video")
        core._append_chat_html("YOU", "next query")
        self.assertIsNone(core.response_area.textCursor().currentList())

    def test_video_search_youtube_fallback(self):
        from unittest.mock import patch
        import tools.video_search as vid_mod

        class _FailDDGS:
            def __init__(self, **_kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def videos(self, *_args, **_kwargs):
                raise RuntimeError("No results found.")

        fake_yt_payload = {
            "contents": {
                "videoRenderer": {
                    "videoId": "abc123XYZ00",
                    "title": {"runs": [{"text": "Avengers Demo Trailer"}]},
                    "lengthText": {"simpleText": "2:30"},
                    "ownerText": {"runs": [{"text": "Marvel"}]},
                }
            }
        }
        import json
        fake_html = f"<script>var ytInitialData = {json.dumps(fake_yt_payload)};</script>"
        fake_resp = SimpleNamespace(text=fake_html, raise_for_status=lambda: None)

        with patch.object(vid_mod, "DDGS", _FailDDGS), \
             patch.object(vid_mod.requests, "get", return_value=fake_resp):
            items = vid_mod.search_videos("avengers", max_results=4)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["content"], "https://www.youtube.com/watch?v=abc123XYZ00")
        self.assertEqual(items[0]["embed_url"], "https://www.youtube.com/embed/abc123XYZ00")
        self.assertEqual(items[0]["duration"], "2:30")

    def test_image_search_tool_artifact_preserves_is_gif(self):
        from unittest.mock import patch

        registry = build_default_registry(self.memory)
        fake_items = [{
            "path": str(Path(self.tmp_dir.name) / "anim.gif"),
            "url": "https://example.com/anim.gif",
            "title": "Animated Clip",
            "is_gif": True,
        }]
        with patch("tools.builtin.fetch_images", return_value=fake_items):
            res = registry.execute("image_search", {"query": "iron man gif", "type_image": "gif"})

        self.assertTrue(res.ok)
        self.assertEqual(len(res.artifacts), 1)
        self.assertTrue(res.artifacts[0]["is_gif"])


if __name__ == "__main__":
    unittest.main()

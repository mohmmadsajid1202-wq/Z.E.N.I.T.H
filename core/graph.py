import json
import time
from typing import Optional

from langgraph.graph import END, START, StateGraph

from config import AI_MODEL, AVAILABLE_MODELS
from core.brain import ZenithBrain
from core.router import (
    RequestRouter,
    is_casual_ack,
    is_meta_question,
    is_private_request,
    needs_desktop_context,
)
from core.state import ZenithState
from memory_system.manager import MemoryManager
from tools.builtin import build_default_registry
from tools.image_search import (
    clean_query,
    fetch_images,
    fetch_more_images,
    show_images,
    show_more_images,
)
from tools.system_actions import get_desktop_context
from tools.task_tools import run_routine
from tools.video_search import (
    clean_video_query,
    fetch_videos,
    get_video_selection,
    open_video,
    parse_video_selection,
    show_videos,
)

_MEMORY_DUMP_MARKERS = (
    "here is what i remember:",
    "here is what i have stored",
    "concise recap of the facts",
    "concise list of what i remember",
    "| # | category |",
)


def sanitize_messages_for_llm(messages, meta_question: bool = False):
    """Strip prior memory-dump messages so they cannot leak into unrelated or meta turns."""
    cleaned = []
    for msg in messages or []:
        role = msg.get("role")
        content_lower = (msg.get("content") or "").lower()
        if role == "assistant" and any(marker in content_lower for marker in _MEMORY_DUMP_MARKERS):
            continue
        cleaned.append(msg)
    if meta_question and cleaned:
        return [cleaned[-1]]
    return cleaned


def build_zenith_graph(
    memory: Optional[MemoryManager] = None,
    brain: Optional[ZenithBrain] = None,
    registry=None,
):
    mem = memory or MemoryManager()
    mem.initialize()

    ai_brain = brain or ZenithBrain()
    tool_registry = registry or build_default_registry(mem)
    router = RequestRouter(memory=mem)

    def _load_last_context():
        raw = mem.get_setting("last_turn_context", "")
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def understand_request(state: ZenithState):
        user_input = state.get("user_input", "")
        last_ctx = _load_last_context()
        intent, resolved_input = router.resolve(user_input, last_context=last_ctx)
        return {
            "intent": intent,
            "resolved_input": resolved_input,
            "last_context": last_ctx,
            "artifacts": [],
            "tool_calls_log": [],
        }

    def load_context(state: ZenithState):
        query_text = state.get("resolved_input") or state.get("user_input", "")
        intent = state.get("intent", "conversation")

        if intent == "memory":
            memories = mem.get_all()
        elif is_meta_question(query_text) or is_private_request(query_text):
            memories = []
        else:
            memories = mem.search(query_text, limit=8)

        active_task = mem.get_active_task()
        pending_reminders = mem.get_reminders(status="pending")
        configured_model = state.get("model") or mem.get_setting("ai_model", AI_MODEL)
        if configured_model not in AVAILABLE_MODELS:
            configured_model = AI_MODEL

        raw_input = state.get("user_input", "")
        last_ctx = state.get("last_context") or {}
        desktop_ctx = {}
        if needs_desktop_context(raw_input, last_context=last_ctx):
            desktop_ctx = get_desktop_context()

        return {
            "memories": memories,
            "active_task": active_task,
            "pending_reminders": pending_reminders,
            "desktop_context": desktop_ctx,
            "model": configured_model,
        }

    def route_after_context(state: ZenithState) -> str:
        intent = state.get("intent", "conversation")
        if intent in {"image_search", "more_images"}:
            return "image_handler"
        if intent == "video_search":
            return "video_handler"
        if intent == "play_video":
            return "play_video_handler"
        if intent == "memory":
            return "memory_handler"
        if intent == "routine":
            return "routine_handler"
        return "agent"

    def _build_media_context(
        prev_ctx: dict,
        intent: str,
        raw_input: str,
        resolved_query: str,
        cleaned: str,
        family_intents: set,
        tool_name: str,
    ) -> dict:
        was_followup = prev_ctx.get("intent") in family_intents and resolved_query != raw_input
        base_subject = prev_ctx.get("base_subject") if was_followup else cleaned
        return {
            **prev_ctx,
            "intent": intent,
            "base_subject": base_subject or cleaned,
            "subject": cleaned,
            "tools": [tool_name],
        }

    def image_handler(state: ZenithState):
        intent = state.get("intent")
        ui_mode = bool(state.get("ui_mode", False))
        raw_input = state.get("user_input", "")
        query = state.get("resolved_input") or raw_input
        prev_ctx = state.get("last_context") or {}
        cleaned = clean_query(query)

        if intent == "image_search":
            new_ctx = _build_media_context(
                prev_ctx, "image_search", raw_input, query, cleaned,
                {"image_search", "more_images"}, "image_search",
            )
        else:
            new_ctx = {**prev_ctx, "intent": "more_images", "tools": ["more_images"]}

        if ui_mode:
            if intent == "more_images":
                items = fetch_more_images(max_results=4, save_to_disk=True)
            else:
                items = fetch_images(query, max_results=4, save_to_disk=True)

            if not items:
                return {
                    "response": "No accessible images found for that query.",
                    "artifacts": [],
                    "last_context": new_ctx,
                }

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
            label = prev_ctx.get("subject", "") if intent == "more_images" else cleaned
            return {
                "response": f"Found and loaded {len(artifacts)} image(s) for '{label}'.",
                "artifacts": artifacts,
                "last_context": new_ctx,
            }

        if intent == "more_images":
            items = show_more_images()
            if not items:
                return {"response": "No more accessible images found.", "last_context": new_ctx}
            return {"response": f"Displayed {len(items)} additional image(s).", "last_context": new_ctx}

        items = show_images(query)
        if not items:
            return {"response": f"No accessible images found for '{cleaned}'.", "last_context": new_ctx}
        return {"response": f"Here are the images I found for '{cleaned}'.", "last_context": new_ctx}

    def video_handler(state: ZenithState):
        ui_mode = bool(state.get("ui_mode", False))
        raw_input = state.get("user_input", "")
        query = state.get("resolved_input") or raw_input
        prev_ctx = state.get("last_context") or {}
        cleaned = clean_video_query(query)
        new_ctx = _build_media_context(
            prev_ctx, "video_search", raw_input, query, cleaned,
            {"video_search", "play_video"}, "video_search",
        )

        if ui_mode:
            items = fetch_videos(query, max_results=4, save_to_disk=True)
            if not items:
                return {"response": "No videos found for that query.", "artifacts": [], "last_context": new_ctx}
            artifacts = [
                {
                    "type": "video",
                    "path": item["path"],
                    "url": item["url"],
                    "embed_url": item.get("embed_url", ""),
                    "title": item["title"],
                    "duration": item["duration"],
                }
                for item in items
            ]
            lines = "\n".join(
                f"{i['index']}. {i['title']} ({i['duration'] or 'video'}) — {i['url']}"
                for i in items
            )
            return {
                "response": f"Found {len(items)} video(s) for '{cleaned}':\n{lines}",
                "artifacts": artifacts,
                "last_context": new_ctx,
            }

        items = show_videos(query)
        if not items:
            return {"response": "No videos found for that query.", "last_context": new_ctx}
        return {"response": f"Displayed {len(items)} video preview(s) for '{cleaned}'.", "last_context": new_ctx}

    def play_video_handler(state: ZenithState):
        prev_ctx = state.get("last_context") or {}
        idx = parse_video_selection(state.get("user_input", "")) or 1
        new_ctx = {**prev_ctx, "intent": "play_video", "tools": ["play_video"]}
        if state.get("ui_mode", False):
            item, err = get_video_selection(idx)
            if not item:
                return {"response": err, "artifacts": [], "last_context": new_ctx}
            return {
                "response": f"Playing Video #{idx} in chat: {item['title']}",
                "artifacts": [{
                    "type": "video_play",
                    "index": idx,
                    "url": item["url"],
                    "embed_url": item.get("embed_url", ""),
                    "title": item.get("title", "Video"),
                    "duration": item.get("duration", ""),
                }],
                "last_context": new_ctx,
            }
        msg = open_video(idx)
        return {"response": msg, "last_context": new_ctx}

    def memory_handler(state: ZenithState):
        memories = state.get("memories", [])
        if memories:
            lines = [f"- [{m['category']}] {m['information']} (importance {m.get('importance', 3)}/5)" for m in memories]
            answer = "Here is what I remember:\n" + "\n".join(lines)
        else:
            answer = "I don't have any saved memories."
        return {"response": answer}

    def routine_handler(state: ZenithState):
        routine = mem.match_routine(state.get("user_input", ""))
        if not routine:
            return {"response": "No matching active routine found."}
        summary = run_routine(routine, mem)
        return {"response": summary}

    def agent_node(state: ZenithState):
        started = time.perf_counter()
        intent = state.get("intent", "conversation")
        stream_cb = state.get("stream_callback")
        meta_q = is_meta_question(state.get("user_input", ""))
        llm_messages = sanitize_messages_for_llm(state.get("messages", []), meta_question=meta_q)
        last_ctx = state.get("last_context") or {}
        desktop_ctx = state.get("desktop_context") or {}
        extra_voice = {"voice_mode": True} if state.get("voice_mode") else {}

        if intent == "conversation":
            if stream_cb is not None:
                answer = ai_brain.stream_response(
                    messages=llm_messages,
                    memories=state.get("memories", []),
                    active_task=state.get("active_task"),
                    pending_reminders=state.get("pending_reminders"),
                    last_context=last_ctx,
                    desktop_context=desktop_ctx,
                    model=state.get("model"),
                    on_token=stream_cb,
                    **extra_voice,
                )
                streamed = True
            else:
                answer = ai_brain.generate_response(
                    messages=llm_messages,
                    memories=state.get("memories", []),
                    active_task=state.get("active_task"),
                    pending_reminders=state.get("pending_reminders"),
                    last_context=last_ctx,
                    desktop_context=desktop_ctx,
                    model=state.get("model"),
                    **extra_voice,
                )
                streamed = False
            tool_calls_log = []
            artifacts = []
        else:
            answer, tool_calls_log, artifacts = ai_brain.run_agent_turn(
                messages=llm_messages,
                memories=state.get("memories", []),
                active_task=state.get("active_task"),
                pending_reminders=state.get("pending_reminders"),
                last_context=last_ctx,
                desktop_context=desktop_ctx,
                registry=tool_registry,
                model=state.get("model"),
                on_event=state.get("event_callback"),
                **extra_voice,
            )
            streamed = False

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "response": answer,
            "tool_calls_log": tool_calls_log,
            "artifacts": artifacts,
            "latency_ms": elapsed_ms,
            "streamed": streamed,
        }

    def finalize_node(state: ZenithState):
        intent = state.get("intent", "conversation")
        latency_ms = state.get("latency_ms", 0)
        tools_used = [t.get("tool") for t in state.get("tool_calls_log", []) if t.get("tool")]
        prev_ctx = state.get("last_context") or {}

        if intent in {"image_search", "more_images", "video_search", "play_video"}:
            updated_ctx = prev_ctx
        elif intent == "conversation" and is_casual_ack(state.get("user_input", "")):
            updated_ctx = prev_ctx
        else:
            file_arts = [a for a in state.get("artifacts", []) if a.get("type") == "file"]
            latest_project = next((a.get("project") for a in reversed(file_arts) if a.get("project")), prev_ctx.get("project", ""))
            latest_file = next((a.get("path") for a in reversed(file_arts) if a.get("path")), prev_ctx.get("file_path", ""))
            updated_ctx = {
                "intent": intent,
                "base_subject": "",
                "subject": state.get("resolved_input") or state.get("user_input", ""),
                "tools": tools_used,
                "project": latest_project,
                "file_path": latest_file,
            }

        mem.set_setting("last_turn_context", json.dumps(updated_ctx))
        mem.log_activity(
            "assistant_turn",
            f"Intent={intent} | Model={state.get('model', AI_MODEL)} | {latency_ms}ms",
            {"intent": intent, "tools": tools_used, "latency_ms": latency_ms},
        )
        return {"last_context": updated_ctx}

    builder = StateGraph(ZenithState)
    builder.add_node("understand", understand_request)
    builder.add_node("load_context", load_context)
    builder.add_node("image_handler", image_handler)
    builder.add_node("video_handler", video_handler)
    builder.add_node("play_video_handler", play_video_handler)
    builder.add_node("memory_handler", memory_handler)
    builder.add_node("routine_handler", routine_handler)
    builder.add_node("agent", agent_node)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "understand")
    builder.add_edge("understand", "load_context")
    builder.add_conditional_edges(
        "load_context",
        route_after_context,
        {
            "image_handler": "image_handler",
            "video_handler": "video_handler",
            "play_video_handler": "play_video_handler",
            "memory_handler": "memory_handler",
            "routine_handler": "routine_handler",
            "agent": "agent",
        },
    )
    builder.add_edge("image_handler", "finalize")
    builder.add_edge("video_handler", "finalize")
    builder.add_edge("play_video_handler", "finalize")
    builder.add_edge("memory_handler", "finalize")
    builder.add_edge("routine_handler", "finalize")
    builder.add_edge("agent", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile()


zenith_graph = build_zenith_graph()

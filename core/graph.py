import time
from typing import Optional

from langgraph.graph import END, START, StateGraph

from config import AI_MODEL, AVAILABLE_MODELS
from core.brain import ZenithBrain
from core.router import RequestRouter
from core.state import ZenithState
from memory_system.manager import MemoryManager
from tools.builtin import build_default_registry
from tools.image_search import (
    fetch_images,
    fetch_more_images,
    show_images,
    show_more_images,
)
from tools.task_tools import run_routine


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

    def understand_request(state: ZenithState):
        intent = router.classify(state.get("user_input", ""))
        return {
            "intent": intent,
            "artifacts": [],
            "tool_calls_log": [],
        }

    def load_context(state: ZenithState):
        user_input = state.get("user_input", "")
        intent = state.get("intent", "conversation")

        if intent == "memory":
            memories = mem.get_all()
        else:
            memories = mem.search(user_input, limit=8)

        active_task = mem.get_active_task()
        pending_reminders = mem.get_reminders(status="pending")
        configured_model = state.get("model") or mem.get_setting("ai_model", AI_MODEL)
        if configured_model not in AVAILABLE_MODELS:
            configured_model = AI_MODEL

        return {
            "memories": memories,
            "active_task": active_task,
            "pending_reminders": pending_reminders,
            "model": configured_model,
        }

    def route_after_context(state: ZenithState) -> str:
        intent = state.get("intent", "conversation")
        if intent in {"image_search", "more_images"}:
            return "image_handler"
        if intent == "memory":
            return "memory_handler"
        if intent == "routine":
            return "routine_handler"
        return "agent"

    def image_handler(state: ZenithState):
        intent = state.get("intent")
        ui_mode = bool(state.get("ui_mode", False))

        if ui_mode:
            if intent == "more_images":
                items = fetch_more_images(max_results=4, save_to_disk=True)
            else:
                items = fetch_images(state.get("user_input", ""), max_results=4, save_to_disk=True)

            if not items:
                return {"response": "No accessible images found for that query.", "artifacts": []}

            artifacts = [
                {"type": "image", "path": item["path"], "url": item["url"], "title": item["title"]}
                for item in items if item.get("path")
            ]
            return {
                "response": f"Found and loaded {len(artifacts)} image(s).",
                "artifacts": artifacts,
            }

        if intent == "more_images":
            show_more_images()
            return {"response": "Here are the next images."}

        show_images(state.get("user_input", ""))
        return {"response": "Here are the images I found."}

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

        if intent == "conversation":
            if stream_cb is not None:
                answer = ai_brain.stream_response(
                    messages=state.get("messages", []),
                    memories=state.get("memories", []),
                    active_task=state.get("active_task"),
                    pending_reminders=state.get("pending_reminders"),
                    model=state.get("model"),
                    on_token=stream_cb,
                )
                streamed = True
            else:
                answer = ai_brain.generate_response(
                    messages=state.get("messages", []),
                    memories=state.get("memories", []),
                    active_task=state.get("active_task"),
                    pending_reminders=state.get("pending_reminders"),
                    model=state.get("model"),
                )
                streamed = False
            tool_calls_log = []
            artifacts = []
        else:
            answer, tool_calls_log, artifacts = ai_brain.run_agent_turn(
                messages=state.get("messages", []),
                memories=state.get("memories", []),
                active_task=state.get("active_task"),
                pending_reminders=state.get("pending_reminders"),
                registry=tool_registry,
                model=state.get("model"),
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
        tools_used = [t.get("tool") for t in state.get("tool_calls_log", [])]
        mem.log_activity(
            "assistant_turn",
            f"Intent={intent} | Model={state.get('model', AI_MODEL)} | {latency_ms}ms",
            {"intent": intent, "tools": tools_used, "latency_ms": latency_ms},
        )
        return {}

    builder = StateGraph(ZenithState)
    builder.add_node("understand", understand_request)
    builder.add_node("load_context", load_context)
    builder.add_node("image_handler", image_handler)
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
            "memory_handler": "memory_handler",
            "routine_handler": "routine_handler",
            "agent": "agent",
        },
    )
    builder.add_edge("image_handler", "finalize")
    builder.add_edge("memory_handler", "finalize")
    builder.add_edge("routine_handler", "finalize")
    builder.add_edge("agent", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile()


zenith_graph = build_zenith_graph()
build_jarvis_graph = build_zenith_graph
jarvis_graph = zenith_graph

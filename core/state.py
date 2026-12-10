from typing import Any, Callable, Dict, List, Optional, TypedDict


class ZenithState(TypedDict, total=False):
    messages: List[Dict[str, Any]]
    memories: List[Dict[str, Any]]
    user_input: str
    resolved_input: str
    intent: str
    response: str
    artifacts: List[Dict[str, Any]]
    tool_calls_log: List[Dict[str, Any]]
    active_task: Optional[Dict[str, Any]]
    pending_reminders: List[Dict[str, Any]]
    last_context: Dict[str, Any]
    desktop_context: Dict[str, Any]
    model: str
    latency_ms: int
    ui_mode: bool
    voice_mode: bool
    stream_callback: Optional[Callable[[str], None]]
    event_callback: Optional[Callable[[Dict[str, Any]], None]]
    streamed: bool

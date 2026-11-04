
from typing import TypedDict, List, Dict, Any


class JarvisState(TypedDict):
    messages: List[Dict[str, Any]]
    memories: List[Dict[str, Any]]
    user_input: str
    intent: str
    response: str

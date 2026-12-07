import json

from config import AI_MODEL

ALLOWED_CATEGORIES = {
    "personal",
    "preference",
    "goal",
    "project",
    "knowledge",
}

_TRIVIAL_MESSAGES = {
    "hi", "hello", "hey", "hello zenith", "hi zenith",
    "ok", "okay", "yes", "no", "y", "n",
    "thanks", "thank you", "thx", "cool", "nice", "good", "bye",
}


def should_extract_memories(user_message: str) -> bool:
    """Fast local filter to avoid extra LLM calls on greetings or pure questions."""
    text = (user_message or "").strip()
    lowered = text.lower()
    if not text or lowered in _TRIVIAL_MESSAGES:
        return False

    words = lowered.split()
    if len(words) <= 2:
        return False

    if lowered.endswith("?") and not any(
        marker in f" {lowered} " for marker in (" i ", " my ", " i'm ", " we ")
    ):
        return False

    media_cmds = ("show ", "find ", "get ", "fetch ", "display ", "play ", "watch ")
    media_nouns = (" image", " photo", " pic", " picture", " gif", " video", " clip", " wallpaper")
    if lowered.startswith(media_cmds) and any(n in lowered for n in media_nouns):
        if not any(marker in f" {lowered} " for marker in (" remember ", " my ", " i am ", " i'm ")):
            return False

    return True


def extract_memories(client, user_message, existing_memories=None, model=None):
    """Extract durable user memories and detect potential conflicts with existing ones."""
    existing_block = ""
    if existing_memories:
        lines = [
            f"- (id={m['id']}) [{m['category']}] {m['information']}"
            for m in existing_memories[:25]
        ]
        existing_block = "\nExisting saved memories (set replaces_id if a new fact updates/contradicts one):\n" + "\n".join(lines)

    prompt = f"""
You are the memory extraction module of Z.E.N.I.T.H.

Analyze the user's message and identify useful information
that may be valuable in future conversations.

Extract only information that is:
- Meaningful and potentially useful in the future.
- Explicitly stated by the user.
- Likely to remain relevant beyond this conversation.

Categories:
- personal: Personal background and identity information.
- preference: User preferences and working style.
- goal: Long-term goals and ambitions.
- project: Projects, technologies and ongoing work.
- knowledge: Useful facts explicitly shared by the user.

Do not extract:
- Greetings or casual conversation.
- Temporary information.
- Questions that do not reveal facts about the user.
- Guesses or assumptions.
- Passwords, API keys or other credentials.
- Sensitive personal information.
{existing_block}

Return valid JSON in this exact structure:

{{
    "memories": [
        {{
            "category": "project",
            "information": "Building a personal AI assistant using LangGraph",
            "importance": 4,
            "replaces_id": null
        }}
    ]
}}

Where "importance" is an integer from 1 (minor) to 5 (core identity/goal).
If nothing is worth remembering, return:
{{"memories": []}}

USER MESSAGE:
{user_message}
"""

    response = client.chat.completions.create(
        model=model or AI_MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        response_format={"type": "json_object"},
        temperature=0
    )

    result = json.loads(
        response.choices[0].message.content
    )

    extracted = []

    for item in result.get("memories", []):
        category = str(item.get("category", "")).lower()
        information = str(item.get("information", "")).strip()

        raw_importance = item.get("importance", 3)
        try:
            importance = max(1, min(5, int(raw_importance)))
        except (TypeError, ValueError):
            importance = 3

        replaces_id = item.get("replaces_id")
        if not isinstance(replaces_id, int):
            replaces_id = None

        if (
            category in ALLOWED_CATEGORIES
            and information
            and len(information) <= 500
        ):
            extracted.append({
                "category": category,
                "information": information,
                "importance": importance,
                "replaces_id": replaces_id,
            })

    return extracted

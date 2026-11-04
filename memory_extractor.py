
import json


ALLOWED_CATEGORIES = {
    "personal",
    "preference",
    "goal",
    "project",
    "knowledge",
}


def extract_memories(client, user_message):

    prompt = f"""
You are the memory extraction module of JARVIS.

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

Return valid JSON in this exact structure:

{{
    "memories": [
        {{
            "category": "project",
            "information": "Building a personal AI assistant using LangGraph"
        }}
    ]
}}

If nothing is worth remembering, return:
{{"memories": []}}

USER MESSAGE:
{user_message}
"""

    response = client.chat.completions.create(
        model="openai/gpt-oss-20b",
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

        category = item.get("category", "").lower()
        information = item.get("information", "").strip()

        if (
            category in ALLOWED_CATEGORIES
            and information
            and len(information) <= 500
        ):
            extracted.append({
                "category": category,
                "information": information
            })

    return extracted

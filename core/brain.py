
from groq import Groq

from config import GROQ_API_KEY, AI_MODEL


class JarvisBrain:

    def __init__(self):
        self.client = Groq(api_key=GROQ_API_KEY)
        self.model = AI_MODEL

    def generate_response(self, messages, memories=None):

        memory_context = "\n".join(
            f"- [{item['category']}] {item['information']}"
            for item in (memories or [])
        )

        system_prompt = f"""
You are JARVIS, a personal AI assistant.

Your responsibilities:
- Understand the user's instructions.
- Provide intelligent and accurate responses.
- Maintain conversation context.
- Use relevant saved memories.
- Never invent personal information.
- Be concise and clear.

Saved memories:
{memory_context or "No saved memories available."}
"""

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                *messages
            ],
            temperature=0.7
        )

        return response.choices[0].message.content

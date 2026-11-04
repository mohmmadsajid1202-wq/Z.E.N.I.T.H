
from memory_system.manager import MemoryManager
from core.graph import jarvis_graph
from memory_extractor import extract_memories
from groq import Groq
from config import GROQ_API_KEY


# ==========================================
# INITIALIZATION
# ==========================================

memory = MemoryManager()
memory.initialize()

client = Groq(api_key=GROQ_API_KEY)

pending_memories = []


# ==========================================
# PRIVACY DETECTION
# ==========================================

def is_private_request(text):
    private_phrases = [
        "don't save this",
        "dont save this",
        "do not save this",
        "don't remember this",
        "dont remember this",
        "do not remember this"
    ]

    text = text.lower()

    return any(phrase in text for phrase in private_phrases)


# ==========================================
# MEMORY CONFIRMATION
# ==========================================

def save_pending_memories():
    saved_count = 0

    for item in pending_memories:
        before = len(memory.get_all())

        memory.save(
            item["category"],
            item["information"]
        )

        after = len(memory.get_all())

        if after > before:
            saved_count += 1

    pending_memories.clear()

    return saved_count


def discard_pending_memories():
    pending_memories.clear()


# ==========================================
# AUTOMATIC MEMORY EXTRACTION
# ==========================================

def process_memory_extraction(user_input):

    extracted = extract_memories(client, user_input)
    existing_memories = memory.get_all()

    existing_set = {
        (
            item["category"],
            item["information"].strip().lower()
        )
        for item in existing_memories
    }

    pending_keys = {
        (
            item["category"],
            item["information"].strip().lower()
        )
        for item in pending_memories
    }

    for item in extracted:

        key = (
            item["category"],
            item["information"].strip().lower()
        )

        if key not in existing_set and key not in pending_keys:
            pending_memories.append(item)
            pending_keys.add(key)

    if pending_memories:

        print(
            "\nJARVIS: I found some information "
            "that may be useful to remember:"
        )

        for index, item in enumerate(pending_memories, start=1):
            print(
                f"{index}. [{item['category']}] "
                f"{item['information']}"
            )

        print("\nJARVIS: Should I save these memories? (yes/no)")


# ==========================================
# MAIN ASSISTANT
# ==========================================

print("=" * 50)
print("          J.A.R.V.I.S AI ASSISTANT")
print("=" * 50)


while True:

    try:

        user_input = input("\nYou: ").strip()

        if not user_input:
            continue

        command = user_input.lower().strip()
        private_turn = is_private_request(user_input)

        # EXIT
        if command == "exit":
            print("\nJARVIS: Goodbye!")
            break

        # PRIVATE REQUEST
        if private_turn:
            print(
                "\nJARVIS: I'll process this "
                "without saving it."
            )

        # PENDING MEMORY CONFIRMATION
        if pending_memories and not private_turn:

            if command in ["yes", "y", "save"]:

                saved_count = save_pending_memories()

                print(
                    f"\nJARVIS: Saved {saved_count} "
                    "memory item(s)."
                )

                continue

            elif command in ["no", "n", "don't save", "dont save"]:

                discard_pending_memories()

                print(
                    "\nJARVIS: Those memories were discarded."
                )

                continue

            else:

                print(
                    "\nJARVIS: I'll keep the memory proposal "
                    "pending and process your new request."
                )

        # MANUAL MEMORY SAVING
        if command.startswith("remember that ") and not private_turn:

            information = user_input[
                len("remember that "):
            ].strip()

            if information:

                memory.save("general", information)

                print("\nJARVIS: Memory saved.")

            else:

                print("\nJARVIS: What should I remember?")

            continue

        # LOAD CONVERSATION HISTORY
        conversation = memory.get_chat_history(limit=12)

        conversation.append({
            "role": "user",
            "content": user_input
        })

        # EXECUTE LANGGRAPH
        result = jarvis_graph.invoke({
            "messages": conversation,
            "memories": [],
            "user_input": user_input,
            "intent": "",
            "response": ""
        })

        answer = result["response"]

        # DISPLAY RESPONSE
        print("\nJARVIS:", answer)

        # SAVE CHAT HISTORY
        if not private_turn:

            memory.save_chat("user", user_input)
            memory.save_chat("assistant", answer)

        # AUTOMATIC MEMORY EXTRACTION
        if not private_turn:

            try:

                process_memory_extraction(user_input)

            except Exception as error:

                print(
                    "\nJARVIS: Memory extraction failed:",
                    error
                )

    except KeyboardInterrupt:

        print("\n\nJARVIS: Goodbye!")
        break

    except Exception as error:

        print("\nJARVIS: An error occurred:", error)

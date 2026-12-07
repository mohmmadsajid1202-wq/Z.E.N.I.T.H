from config import AI_MODEL, APP_NAME, GROQ_API_KEY
from core.router import is_private_request
from memory_extractor import extract_memories, should_extract_memories
from memory_system.manager import MemoryManager

# ==========================================
# LAZY INITIALIZATION
# ==========================================

memory = None
client = None
zenith_graph = None
pending_memories = []


def _get_memory() -> MemoryManager:
    global memory
    if memory is None:
        memory = MemoryManager()
        memory.initialize()
    return memory


def _get_client():
    global client
    if client is None:
        from groq import Groq

        client = Groq(api_key=GROQ_API_KEY)
    return client


def _get_graph():
    global zenith_graph
    if zenith_graph is None:
        from core.graph import zenith_graph as default_graph

        zenith_graph = default_graph
    return zenith_graph


# ==========================================
# MEMORY CONFIRMATION
# ==========================================

def save_pending_memories() -> int:
    mem = _get_memory()
    saved_count = 0

    for item in pending_memories:
        before = len(mem.get_all())
        replaces_id = item.get("replaces_id")
        if replaces_id:
            mem.supersede(
                replaces_id,
                item["category"],
                item["information"],
                importance=item.get("importance", 3),
            )
            saved_count += 1
        else:
            mem.save(
                item["category"],
                item["information"],
                importance=item.get("importance", 3),
            )
            after = len(mem.get_all())
            if after > before:
                saved_count += 1

    pending_memories.clear()
    return saved_count


def discard_pending_memories() -> None:
    pending_memories.clear()


# ==========================================
# AUTOMATIC MEMORY EXTRACTION
# ==========================================

def process_memory_extraction(user_input: str) -> None:
    mem = _get_memory()
    active_model = mem.get_setting("ai_model", AI_MODEL)
    existing_memories = mem.get_all()
    extracted = extract_memories(
        _get_client(),
        user_input,
        existing_memories=existing_memories,
        model=active_model,
    )

    existing_set = {
        (item["category"], item["information"].strip().lower())
        for item in existing_memories
    }
    pending_keys = {
        (item["category"], item["information"].strip().lower())
        for item in pending_memories
    }

    for item in extracted:
        key = (item["category"], item["information"].strip().lower())
        if key not in existing_set and key not in pending_keys:
            pending_memories.append(item)
            pending_keys.add(key)

    if pending_memories:
        print(f"\n{APP_NAME}: I found some information that may be useful to remember:")
        for index, item in enumerate(pending_memories, start=1):
            imp = item.get("importance", 3)
            print(f"{index}. [{item['category']} | imp {imp}/5] {item['information']}")
        print(f"\n{APP_NAME}: Should I save these memories? (yes/no)")


# ==========================================
# MAIN ASSISTANT
# ==========================================

def main() -> None:
    print("=" * 50)
    print(f"          {APP_NAME} AI ASSISTANT")
    print("=" * 50)

    while True:
        try:
            user_input = input("\nYou: ").strip()
            if not user_input:
                continue

            command = user_input.lower().strip()
            private_turn = is_private_request(user_input)

            if command == "exit":
                print(f"\n{APP_NAME}: Goodbye!")
                break

            if command in {"clear", "clear chat", "new chat"}:
                mem = _get_memory()
                mem.clear_chat()
                mem.set_setting("last_turn_context", "")
                print(f"\n{APP_NAME}: Conversation history cleared.")
                continue

            if private_turn:
                print(f"\n{APP_NAME}: I'll process this without saving it.")

            if pending_memories and not private_turn:
                if command in {"yes", "y", "save"}:
                    saved_count = save_pending_memories()
                    print(f"\n{APP_NAME}: Saved {saved_count} memory item(s).")
                    continue
                if command in {"no", "n", "don't save", "dont save"}:
                    discard_pending_memories()
                    print(f"\n{APP_NAME}: Those memories were discarded.")
                    continue
                print(f"\n{APP_NAME}: I'll keep the memory proposal pending and process your new request.")

            if command.startswith("remember that ") and not private_turn:
                information = user_input[len("remember that "):].strip()
                if information:
                    _get_memory().save("general", information)
                    print(f"\n{APP_NAME}: Memory saved.")
                else:
                    print(f"\n{APP_NAME}: What should I remember?")
                continue

            mem = _get_memory()
            conversation = mem.get_chat_history(limit=12)
            conversation.append({"role": "user", "content": user_input})

            stream_started = {"value": False}
            print(f"\n{APP_NAME}: ...", end="", flush=True)

            def _on_token(token: str) -> None:
                if not stream_started["value"]:
                    print(f"\r{APP_NAME}: ", end="", flush=True)
                    stream_started["value"] = True
                print(token, end="", flush=True)

            result = _get_graph().invoke({
                "messages": conversation,
                "memories": [],
                "user_input": user_input,
                "intent": "",
                "response": "",
                "model": mem.get_setting("ai_model", AI_MODEL),
                "ui_mode": False,
                "stream_callback": _on_token,
            })

            answer = result.get("response", "")
            desktop_ctx = result.get("desktop_context") or {}
            if stream_started["value"]:
                print()
                if desktop_ctx:
                    win = desktop_ctx.get("active_window") or (desktop_ctx.get("recent_windows") or [""])[0]
                    print(f"[Context: clipboard ({desktop_ctx.get('clipboard_kind', 'empty')})" + (f" | window: {win}]" if win else "]"))
            else:
                print("\r" + " " * 30 + "\r", end="", flush=True)
                tools_used = [t.get("tool") for t in result.get("tool_calls_log", []) if t.get("tool")]
                if desktop_ctx:
                    tools_used = ["desktop_context", *tools_used]
                if tools_used:
                    print(f"[Tools used: {', '.join(tools_used)}]")
                print(f"{APP_NAME}: {answer}")

            if not private_turn:
                mem.save_chat("user", user_input)
                stored_answer = (
                    "[Displayed saved memories]"
                    if result.get("intent") == "memory"
                    else answer
                )
                mem.save_chat("assistant", stored_answer)

                if should_extract_memories(user_input):
                    try:
                        process_memory_extraction(user_input)
                    except Exception as error:
                        print(f"\n{APP_NAME}: Memory extraction failed:", error)

        except (KeyboardInterrupt, EOFError):
            print(f"\n\n{APP_NAME}: Goodbye!")
            break
        except Exception as error:
            print(f"\n{APP_NAME}: An error occurred:", error)


if __name__ == "__main__":
    main()

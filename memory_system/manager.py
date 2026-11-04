from memory import (
    initialize_memory,
    get_memories,
    save_memory,
    update_memory,
    delete_memory,
    save_message,
    get_recent_messages
)


class MemoryManager:

    def initialize(self):
        initialize_memory()

    def get_all(self):
        return get_memories()

    def get_by_category(self, category):
        return get_memories(category)

    def save(self, category, information):
        save_memory(category, information)

    def update(self, memory_id, information):
        update_memory(memory_id, information)

    def delete(self, memory_id):
        delete_memory(memory_id)

    def save_chat(self, role, content):
        save_message(role, content)

    def get_chat_history(self, limit=12):
        return get_recent_messages(limit)   
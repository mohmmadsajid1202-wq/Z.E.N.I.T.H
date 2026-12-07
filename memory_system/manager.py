from memory import (
    initialize_memory,
    get_memories,
    search_memories,
    save_memory,
    update_memory,
    supersede_memory,
    delete_memory,
    save_message,
    get_recent_messages,
    clear_chat_history,
    create_task,
    get_tasks,
    get_active_task,
    advance_task_step,
    update_task_status,
    delete_task,
    create_reminder,
    get_reminders,
    get_due_reminders,
    update_reminder_status,
    delete_reminder,
    create_routine,
    get_routines,
    find_routine_by_phrase,
    toggle_routine,
    mark_routine_run,
    delete_routine,
    upsert_indexed_file,
    search_indexed_files,
    get_indexed_files_stats,
    clear_indexed_files,
    log_activity,
    get_recent_activity,
    get_setting,
    set_setting,
    get_all_settings,
)


class MemoryManager:

    def __init__(self, db_path=None):
        self.db_path = db_path

    def initialize(self):
        initialize_memory(db_path=self.db_path)

    # Memories
    def get_all(self):
        return get_memories(db_path=self.db_path)

    def get_by_category(self, category):
        return get_memories(category=category, db_path=self.db_path)

    def search(self, query, limit=8):
        return search_memories(query, limit=limit, db_path=self.db_path)

    def save(self, category, information, importance=3):
        return save_memory(category, information, importance=importance, db_path=self.db_path)

    def update(self, memory_id, information, category=None, importance=None):
        update_memory(memory_id, information, category=category, importance=importance, db_path=self.db_path)

    def supersede(self, old_memory_id, category, new_information, importance=4):
        return supersede_memory(old_memory_id, category, new_information, importance=importance, db_path=self.db_path)

    def delete(self, memory_id):
        delete_memory(memory_id, db_path=self.db_path)

    # Chat history
    def save_chat(self, role, content):
        save_message(role, content, db_path=self.db_path)

    def get_chat_history(self, limit=12):
        return get_recent_messages(limit=limit, db_path=self.db_path)

    def clear_chat(self):
        clear_chat_history(db_path=self.db_path)

    # Tasks
    def add_task(self, title, steps=None, priority="normal"):
        return create_task(title, steps=steps, priority=priority, db_path=self.db_path)

    def get_tasks(self, status=None):
        return get_tasks(status=status, db_path=self.db_path)

    def get_active_task(self):
        return get_active_task(db_path=self.db_path)

    def advance_task(self, task_id):
        return advance_task_step(task_id, db_path=self.db_path)

    def set_task_status(self, task_id, status=None, steps=None, current_step=None, title=None, priority=None):
        update_task_status(
            task_id,
            status=status,
            steps=steps,
            current_step=current_step,
            title=title,
            priority=priority,
            db_path=self.db_path,
        )

    def delete_task(self, task_id):
        delete_task(task_id, db_path=self.db_path)

    # Reminders
    def add_reminder(self, title, remind_at_iso, recurrence="none"):
        return create_reminder(title, remind_at_iso, recurrence=recurrence, db_path=self.db_path)

    def get_reminders(self, status=None):
        return get_reminders(status=status, db_path=self.db_path)

    def get_due_reminders(self, now_iso=None):
        return get_due_reminders(now_iso=now_iso, db_path=self.db_path)

    def set_reminder_status(self, reminder_id, status):
        update_reminder_status(reminder_id, status, db_path=self.db_path)

    def delete_reminder(self, reminder_id):
        delete_reminder(reminder_id, db_path=self.db_path)

    # Routines
    def add_routine(self, name, description, trigger_phrase, steps, enabled=True):
        return create_routine(name, description, trigger_phrase, steps, enabled=enabled, db_path=self.db_path)

    def get_routines(self, enabled_only=False):
        return get_routines(enabled_only=enabled_only, db_path=self.db_path)

    def match_routine(self, text):
        return find_routine_by_phrase(text, db_path=self.db_path)

    def toggle_routine(self, routine_id, enabled):
        toggle_routine(routine_id, enabled, db_path=self.db_path)

    def mark_routine_run(self, routine_id):
        mark_routine_run(routine_id, db_path=self.db_path)

    def delete_routine(self, routine_id):
        delete_routine(routine_id, db_path=self.db_path)

    # Files
    def upsert_file(self, path, filename, extension, size, mtime, content_preview, tokens_text):
        upsert_indexed_file(
            path, filename, extension, size, mtime, content_preview, tokens_text,
            db_path=self.db_path
        )

    def search_files(self, query, limit=15):
        return search_indexed_files(query, limit=limit, db_path=self.db_path)

    def get_file_stats(self):
        return get_indexed_files_stats(db_path=self.db_path)

    def clear_files(self):
        clear_indexed_files(db_path=self.db_path)

    # Activity & settings
    def log_activity(self, event_type, summary, details=None):
        log_activity(event_type, summary, details=details, db_path=self.db_path)

    def get_recent_activity(self, limit=20):
        return get_recent_activity(limit=limit, db_path=self.db_path)

    def get_setting(self, key, default=None):
        return get_setting(key, default=default, db_path=self.db_path)

    def set_setting(self, key, value):
        set_setting(key, value, db_path=self.db_path)

    def get_all_settings(self):
        return get_all_settings(db_path=self.db_path)

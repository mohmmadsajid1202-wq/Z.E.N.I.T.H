from contextlib import contextmanager
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "zenith.db"

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def set_db_path(path):
    global DB_PATH
    DB_PATH = Path(path)


@contextmanager
def connect(db_path=None):
    target = Path(db_path) if db_path is not None else DB_PATH
    db = sqlite3.connect(target, timeout=15.0)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            yield db
    finally:
        db.close()


def _tokenize(text):
    return set(_TOKEN_RE.findall((text or "").lower()))


def initialize_memory(db_path=None):
    with connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                information TEXT
            )
        """)

        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(memories)")
        }

        if "category" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN category TEXT NOT NULL DEFAULT 'general'
            """)

        if "created_at" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN created_at TIMESTAMP
            """)

        if "updated_at" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN updated_at TIMESTAMP
            """)

        if "importance" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN importance INTEGER NOT NULL DEFAULT 3
            """)

        if "access_count" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN access_count INTEGER NOT NULL DEFAULT 0
            """)

        if "last_accessed" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN last_accessed TIMESTAMP
            """)

        if "superseded_by" not in columns:
            db.execute("""
                ALTER TABLE memories
                ADD COLUMN superseded_by INTEGER
            """)

        db.execute("""
            UPDATE memories
            SET created_at = CURRENT_TIMESTAMP
            WHERE created_at IS NULL
        """)

        db.execute("""
            UPDATE memories
            SET updated_at = CURRENT_TIMESTAMP
            WHERE updated_at IS NULL
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_memory_category_information
            ON memories(category, information)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                current_step INTEGER NOT NULL DEFAULT 1,
                total_steps INTEGER NOT NULL DEFAULT 1,
                steps_json TEXT NOT NULL DEFAULT '[]',
                priority TEXT NOT NULL DEFAULT 'normal',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                recurrence TEXT NOT NULL DEFAULT 'none',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS routines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL DEFAULT '',
                trigger_phrase TEXT NOT NULL DEFAULT '',
                steps_json TEXT NOT NULL DEFAULT '[]',
                enabled INTEGER NOT NULL DEFAULT 1,
                last_run TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS indexed_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL UNIQUE,
                filename TEXT NOT NULL,
                extension TEXT NOT NULL DEFAULT '',
                size INTEGER NOT NULL DEFAULT 0,
                mtime REAL NOT NULL DEFAULT 0,
                content_preview TEXT NOT NULL DEFAULT '',
                tokens_text TEXT NOT NULL DEFAULT '',
                indexed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        seeded = db.execute(
            "SELECT value FROM app_settings WHERE key = 'seeded_defaults'"
        ).fetchone()

        if not seeded:
            existing_routines = db.execute(
                "SELECT COUNT(*) AS cnt FROM routines"
            ).fetchone()["cnt"]

            if existing_routines == 0:
                default_routines = [
                    (
                        "Study Mode",
                        "Prepares focus environment, sets a 25-minute study timer, and logs a study session.",
                        "start study mode",
                        json.dumps([
                            {"action": "create_task", "title": "Focused Study Session", "steps": ["Review notes", "Deep work (25 min)", "Summarize takeaways"]},
                            {"action": "create_reminder", "title": "Study break - stretch & hydrate", "when": "in 25 min"},
                        ]),
                    ),
                    (
                        "Morning Briefing",
                        "Summarizes active tasks, pending reminders, and top project memories.",
                        "morning briefing",
                        json.dumps([
                            {"action": "list_tasks"},
                            {"action": "list_reminders"},
                        ]),
                    ),
                ]
                db.executemany("""
                    INSERT OR IGNORE INTO routines (name, description, trigger_phrase, steps_json)
                    VALUES (?, ?, ?, ?)
                """, default_routines)

            db.execute("""
                INSERT OR IGNORE INTO app_settings (key, value)
                VALUES ('seeded_defaults', '1')
            """)


# ==========================================
# MEMORIES
# ==========================================

def save_memory(category, information, importance=3, db_path=None):
    clean_info = (information or "").strip()
    if not clean_info:
        return None

    clean_cat = (category or "general").strip().lower()
    importance = max(1, min(5, int(importance)))

    with connect(db_path) as db:
        cursor = db.execute("""
            INSERT OR IGNORE INTO memories (category, information, importance)
            VALUES (?, ?, ?)
        """, (clean_cat, clean_info, importance))
        if cursor.rowcount > 0:
            return cursor.lastrowid
        row = db.execute("""
            SELECT id FROM memories
            WHERE category = ? AND information = ?
        """, (clean_cat, clean_info)).fetchone()
        return row["id"] if row else None


def get_memories(category=None, include_superseded=False, db_path=None):
    where_clauses = []
    params = []

    if not include_superseded:
        where_clauses.append("superseded_by IS NULL")

    if category:
        where_clauses.append("category = ?")
        params.append(category.lower())

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    with connect(db_path) as db:
        rows = db.execute(f"""
            SELECT * FROM memories
            {where_sql}
            ORDER BY importance DESC, updated_at DESC
        """, params).fetchall()

    return [dict(row) for row in rows]


def search_memories(query, limit=8, db_path=None):
    """Rank active memories using hybrid token overlap, importance, and recency."""
    memories = get_memories(include_superseded=False, db_path=db_path)
    if not memories:
        return []

    query_tokens = _tokenize(query)
    now = datetime.now(timezone.utc)
    scored = []

    for mem in memories:
        mem_tokens = _tokenize(f"{mem['category']} {mem['information']}")
        overlap = len(query_tokens & mem_tokens) if query_tokens else 0
        union_size = len(query_tokens | mem_tokens) or 1
        lexical_score = (overlap / math.sqrt(len(mem_tokens) or 1)) + (overlap / union_size)

        importance_score = (mem.get("importance") or 3) * 0.25

        recency_score = 0.0
        updated_str = mem.get("updated_at")
        if updated_str:
            try:
                updated_dt = datetime.fromisoformat(str(updated_str).replace("Z", "+00:00"))
                if updated_dt.tzinfo is None:
                    updated_dt = updated_dt.replace(tzinfo=timezone.utc)
                age_days = max(0.0, (now - updated_dt).total_seconds() / 86400.0)
                recency_score = 0.3 / (1.0 + age_days * 0.1)
            except ValueError:
                pass

        total_score = lexical_score * 3.0 + importance_score + recency_score
        scored.append((total_score, mem))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_memories = [item[1] for item in scored[:limit]]

    if top_memories:
        ids = [m["id"] for m in top_memories]
        placeholders = ",".join("?" for _ in ids)
        with connect(db_path) as db:
            db.execute(f"""
                UPDATE memories
                SET access_count = COALESCE(access_count, 0) + 1,
                    last_accessed = CURRENT_TIMESTAMP
                WHERE id IN ({placeholders})
            """, ids)

    return top_memories


def update_memory(memory_id, new_information, category=None, importance=None, db_path=None):
    fields = ["information = ?", "updated_at = CURRENT_TIMESTAMP"]
    params = [new_information.strip()]

    if category is not None:
        fields.append("category = ?")
        params.append(category.lower())

    if importance is not None:
        fields.append("importance = ?")
        params.append(max(1, min(5, int(importance))))

    params.append(memory_id)

    with connect(db_path) as db:
        db.execute(f"""
            UPDATE memories
            SET {', '.join(fields)}
            WHERE id = ?
        """, params)


def supersede_memory(old_memory_id, category, new_information, importance=4, db_path=None):
    new_id = save_memory(category, new_information, importance=importance, db_path=db_path)
    if new_id and old_memory_id and new_id != old_memory_id:
        with connect(db_path) as db:
            db.execute("""
                UPDATE memories
                SET superseded_by = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (new_id, old_memory_id))
    return new_id


def delete_memory(memory_id, db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))


# ==========================================
# CHAT HISTORY
# ==========================================

def save_message(role, content, db_path=None):
    with connect(db_path) as db:
        db.execute("""
            INSERT INTO chat_history (role, content)
            VALUES (?, ?)
        """, (role, content))


def get_recent_messages(limit=12, db_path=None):
    with connect(db_path) as db:
        rows = db.execute("""
            SELECT role, content FROM (
                SELECT id, role, content
                FROM chat_history
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id ASC
        """, (limit,)).fetchall()

    return [dict(row) for row in rows]


def clear_chat_history(db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM chat_history")


# ==========================================
# TASKS
# ==========================================

def create_task(title, steps=None, priority="normal", db_path=None):
    step_list = [
        {"title": s, "done": False} if isinstance(s, str) else s
        for s in (steps or ["Execute task"])
    ]
    total_steps = max(1, len(step_list))

    with connect(db_path) as db:
        cursor = db.execute("""
            INSERT INTO tasks (title, status, current_step, total_steps, steps_json, priority)
            VALUES (?, 'active', 1, ?, ?, ?)
        """, (title.strip(), total_steps, json.dumps(step_list), priority))
        return cursor.lastrowid


def _hydrate_task(row):
    data = dict(row)
    try:
        data["steps"] = json.loads(data.get("steps_json") or "[]")
    except json.JSONDecodeError:
        data["steps"] = []
    return data


def get_tasks(status=None, db_path=None):
    with connect(db_path) as db:
        if status:
            rows = db.execute("""
                SELECT * FROM tasks WHERE status = ?
                ORDER BY updated_at DESC, id DESC
            """, (status,)).fetchall()
        else:
            rows = db.execute("""
                SELECT * FROM tasks
                ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END,
                         updated_at DESC, id DESC
            """).fetchall()
    return [_hydrate_task(r) for r in rows]


def get_active_task(db_path=None):
    with connect(db_path) as db:
        row = db.execute("""
            SELECT * FROM tasks
            WHERE status IN ('active', 'waiting')
            ORDER BY updated_at DESC, id DESC
            LIMIT 1
        """).fetchone()
    return _hydrate_task(row) if row else None


def advance_task_step(task_id, db_path=None):
    with connect(db_path) as db:
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        task = _hydrate_task(row)
        steps = task["steps"]
        idx = max(0, task["current_step"] - 1)
        if idx < len(steps):
            steps[idx]["done"] = True

        next_step = task["current_step"] + 1
        if next_step > task["total_steps"]:
            status = "completed"
            current_step = task["total_steps"]
        else:
            status = "active"
            current_step = next_step

        db.execute("""
            UPDATE tasks
            SET current_step = ?, status = ?, steps_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (current_step, status, json.dumps(steps), task_id))
        updated = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _hydrate_task(updated)


def update_task_status(task_id, status=None, steps=None, current_step=None, title=None, priority=None, db_path=None):
    fields = ["updated_at = CURRENT_TIMESTAMP"]
    params = []
    if title is not None and title.strip():
        fields.append("title = ?")
        params.append(title.strip())
    if priority is not None:
        fields.append("priority = ?")
        params.append(priority.lower())
    if status is not None:
        fields.append("status = ?")
        params.append(status)
    if steps is not None:
        fields.append("steps_json = ?")
        fields.append("total_steps = ?")
        params.append(json.dumps(steps))
        params.append(max(1, len(steps)))
    if current_step is not None:
        fields.append("current_step = ?")
        params.append(current_step)
    params.append(task_id)

    with connect(db_path) as db:
        db.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", params)


def delete_task(task_id, db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


# ==========================================
# REMINDERS
# ==========================================

def create_reminder(title, remind_at_iso, recurrence="none", db_path=None):
    with connect(db_path) as db:
        cursor = db.execute("""
            INSERT INTO reminders (title, remind_at, status, recurrence)
            VALUES (?, ?, 'pending', ?)
        """, (title.strip(), remind_at_iso, recurrence))
        return cursor.lastrowid


def get_reminders(status=None, db_path=None):
    with connect(db_path) as db:
        if status:
            rows = db.execute("""
                SELECT * FROM reminders WHERE status = ?
                ORDER BY remind_at ASC
            """, (status,)).fetchall()
        else:
            rows = db.execute("""
                SELECT * FROM reminders
                ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'triggered' THEN 1 ELSE 2 END,
                         remind_at ASC
            """).fetchall()
    return [dict(r) for r in rows]


def get_due_reminders(now_iso=None, db_path=None):
    target_now = now_iso or datetime.now().isoformat(timespec="seconds")
    with connect(db_path) as db:
        rows = db.execute("""
            SELECT * FROM reminders
            WHERE status = 'pending' AND remind_at <= ?
            ORDER BY remind_at ASC
        """, (target_now,)).fetchall()
    return [dict(r) for r in rows]


def update_reminder_status(reminder_id, status, db_path=None):
    with connect(db_path) as db:
        db.execute("""
            UPDATE reminders SET status = ? WHERE id = ?
        """, (status, reminder_id))


def delete_reminder(reminder_id, db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))


# ==========================================
# ROUTINES
# ==========================================

def _hydrate_routine(row):
    data = dict(row)
    try:
        data["steps"] = json.loads(data.get("steps_json") or "[]")
    except json.JSONDecodeError:
        data["steps"] = []
    return data


def create_routine(name, description, trigger_phrase, steps, enabled=True, db_path=None):
    with connect(db_path) as db:
        cursor = db.execute("""
            INSERT OR REPLACE INTO routines (name, description, trigger_phrase, steps_json, enabled)
            VALUES (?, ?, ?, ?, ?)
        """, (name.strip(), description.strip(), trigger_phrase.strip().lower(), json.dumps(steps), 1 if enabled else 0))
        return cursor.lastrowid


def get_routines(enabled_only=False, db_path=None):
    with connect(db_path) as db:
        if enabled_only:
            rows = db.execute(
                "SELECT * FROM routines WHERE enabled = 1 ORDER BY id ASC"
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM routines ORDER BY id ASC").fetchall()
    return [_hydrate_routine(r) for r in rows]


def find_routine_by_phrase(text, db_path=None):
    lowered = (text or "").lower().strip()
    for routine in get_routines(enabled_only=True, db_path=db_path):
        phrase = (routine.get("trigger_phrase") or "").strip().lower()
        name = (routine.get("name") or "").strip().lower()
        if phrase and phrase in lowered:
            return routine
        if name and f"run {name}" in lowered:
            return routine
    return None


def toggle_routine(routine_id, enabled, db_path=None):
    with connect(db_path) as db:
        db.execute(
            "UPDATE routines SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, routine_id),
        )


def mark_routine_run(routine_id, db_path=None):
    with connect(db_path) as db:
        db.execute(
            "UPDATE routines SET last_run = CURRENT_TIMESTAMP WHERE id = ?",
            (routine_id,),
        )


def delete_routine(routine_id, db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM routines WHERE id = ?", (routine_id,))


# ==========================================
# INDEXED FILES
# ==========================================

def upsert_indexed_file(path, filename, extension, size, mtime, content_preview, tokens_text, db_path=None):
    with connect(db_path) as db:
        db.execute("""
            INSERT INTO indexed_files (path, filename, extension, size, mtime, content_preview, tokens_text, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(path) DO UPDATE SET
                filename = excluded.filename,
                extension = excluded.extension,
                size = excluded.size,
                mtime = excluded.mtime,
                content_preview = excluded.content_preview,
                tokens_text = excluded.tokens_text,
                indexed_at = CURRENT_TIMESTAMP
        """, (str(path), filename, extension.lower(), int(size), float(mtime), content_preview, tokens_text))


def search_indexed_files(query, limit=15, db_path=None):
    query_tokens = _tokenize(query)
    with connect(db_path) as db:
        rows = db.execute("SELECT * FROM indexed_files").fetchall()

    results = []
    for row in rows:
        item = dict(row)
        haystack = f"{item['filename']} {item['path']} {item['tokens_text']}".lower()
        if not query_tokens:
            results.append((1.0, item))
            continue

        score = 0.0
        q_lower = query.lower().strip()
        if q_lower and q_lower in item["filename"].lower():
            score += 5.0
        elif q_lower and q_lower in haystack:
            score += 2.5

        file_tokens = _tokenize(haystack)
        overlap = len(query_tokens & file_tokens)
        if overlap > 0:
            score += overlap * 1.5

        if score > 0:
            results.append((score, item))

    results.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in results[:limit]]


def get_indexed_files_stats(db_path=None):
    with connect(db_path) as db:
        row = db.execute("""
            SELECT COUNT(*) AS count, COALESCE(SUM(size), 0) AS total_bytes, MAX(indexed_at) AS last_indexed
            FROM indexed_files
        """).fetchone()
    return dict(row) if row else {"count": 0, "total_bytes": 0, "last_indexed": None}


def clear_indexed_files(db_path=None):
    with connect(db_path) as db:
        db.execute("DELETE FROM indexed_files")


# ==========================================
# ACTIVITY LOG & SETTINGS
# ==========================================

def log_activity(event_type, summary, details=None, db_path=None):
    with connect(db_path) as db:
        db.execute("""
            INSERT INTO activity_log (event_type, summary, details_json)
            VALUES (?, ?, ?)
        """, (event_type, summary, json.dumps(details or {})))


def get_recent_activity(limit=20, db_path=None):
    with connect(db_path) as db:
        rows = db.execute("""
            SELECT * FROM activity_log
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        try:
            item["details"] = json.loads(item.get("details_json") or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        result.append(item)
    return result


def get_setting(key, default=None, db_path=None):
    with connect(db_path) as db:
        row = db.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else default


def set_setting(key, value, db_path=None):
    with connect(db_path) as db:
        db.execute("""
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
        """, (key, str(value)))


def get_all_settings(db_path=None):
    with connect(db_path) as db:
        rows = db.execute("SELECT key, value FROM app_settings").fetchall()
    return {row["key"]: row["value"] for row in rows}

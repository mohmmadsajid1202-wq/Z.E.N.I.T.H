
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "jarvis.db"


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db



def initialize_memory():
    with connect() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                information TEXT
            )
        """)

        columns = [
            row["name"]
            for row in db.execute("PRAGMA table_info(memories)")
        ]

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



def save_memory(category, information):
    with connect() as db:
        db.execute("""
            INSERT OR IGNORE INTO memories (category, information)
            VALUES (?, ?)
        """, (category, information))


def get_memories(category=None):
    with connect() as db:
        if category:
            rows = db.execute("""
                SELECT * FROM memories
                WHERE category = ?
                ORDER BY updated_at DESC
            """, (category,)).fetchall()
        else:
            rows = db.execute("""
                SELECT * FROM memories
                ORDER BY updated_at DESC
            """).fetchall()

    return [dict(row) for row in rows]


def update_memory(memory_id, new_information):
    with connect() as db:
        db.execute("""
            UPDATE memories
            SET information = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_information, memory_id))


def delete_memory(memory_id):
    with connect() as db:
        db.execute(
            "DELETE FROM memories WHERE id = ?",
            (memory_id,)
        )


def save_message(role, content):
    with connect() as db:
        db.execute("""
            INSERT INTO chat_history (role, content)
            VALUES (?, ?)
        """, (role, content))


def get_recent_messages(limit=12):
    with connect() as db:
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

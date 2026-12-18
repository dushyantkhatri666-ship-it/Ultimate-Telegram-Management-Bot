from __future__ import annotations
from pathlib import Path
import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS bot_settings (
 key TEXT PRIMARY KEY,
 value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS button_queue (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 source_chat_id INTEGER NOT NULL,
 source_message_id INTEGER NOT NULL,
 url TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(source_chat_id, source_message_id)
);
CREATE TABLE IF NOT EXISTS chat_settings (
 chat_id INTEGER PRIMARY KEY,
 language TEXT NOT NULL DEFAULT 'en',
 welcome TEXT,
 rules TEXT,
 links_enabled INTEGER NOT NULL DEFAULT 0,
 antiflood_enabled INTEGER NOT NULL DEFAULT 1,
 captcha_enabled INTEGER NOT NULL DEFAULT 0,
 join_auto_approve INTEGER NOT NULL DEFAULT 0,
 antiraid_enabled INTEGER NOT NULL DEFAULT 0,
 slow_mode_seconds INTEGER NOT NULL DEFAULT 0,
 duplicate_enabled INTEGER NOT NULL DEFAULT 1,
 media_enabled INTEGER NOT NULL DEFAULT 0,
 stickers_enabled INTEGER NOT NULL DEFAULT 0,
 forwards_enabled INTEGER NOT NULL DEFAULT 0,
 antiscam_enabled INTEGER NOT NULL DEFAULT 1,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS warnings (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 chat_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 reason TEXT NOT NULL,
 admin_id INTEGER,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS blacklist (
 chat_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 reason TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(chat_id,user_id)
);
CREATE TABLE IF NOT EXISTS filters (
 chat_id INTEGER NOT NULL,
 keyword TEXT NOT NULL,
 reply TEXT NOT NULL,
 PRIMARY KEY(chat_id,keyword)
);
CREATE TABLE IF NOT EXISTS auto_replies (
 chat_id INTEGER NOT NULL,
 keyword TEXT NOT NULL,
 reply TEXT NOT NULL,
 PRIMARY KEY(chat_id,keyword)
);
CREATE TABLE IF NOT EXISTS user_notes (
 chat_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 note TEXT NOT NULL,
 admin_id INTEGER,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS reports (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 chat_id INTEGER NOT NULL,
 reporter_id INTEGER NOT NULL,
 message TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'open',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS admin_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 chat_id INTEGER NOT NULL,
 admin_id INTEGER NOT NULL,
 action TEXT NOT NULL,
 target_id INTEGER,
 details TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS scheduled_posts (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 chat_id INTEGER NOT NULL,
 text TEXT NOT NULL,
 send_at TEXT NOT NULL,
 sent INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS forward_rules (
 source_chat_id INTEGER NOT NULL,
 destination_chat_id INTEGER NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(source_chat_id,destination_chat_id)
);
CREATE TABLE IF NOT EXISTS word_filters (
 chat_id INTEGER NOT NULL,
 word TEXT NOT NULL,
 PRIMARY KEY(chat_id,word)
);
CREATE TABLE IF NOT EXISTS message_fingerprints (
 chat_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 fingerprint TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(chat_id,user_id,fingerprint)
);
CREATE TABLE IF NOT EXISTS member_activity (
 chat_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 messages INTEGER NOT NULL DEFAULT 0,
 last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(chat_id,user_id)
);
"""

class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA foreign_keys = ON")
        await self.conn.executescript(SCHEMA)
        await self.conn.executescript(STORY_SCHEMA)
        queue_columns = await self.conn.execute("PRAGMA table_info(button_queue)")
        existing_queue_columns = {row["name"] for row in await queue_columns.fetchall()}
        queue_migrations = {
            "content": "TEXT NOT NULL DEFAULT ''",
            "entities": "TEXT NOT NULL DEFAULT '[]'",
            "is_caption": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, definition in queue_migrations.items():
            if name not in existing_queue_columns:
                await self.conn.execute(f"ALTER TABLE button_queue ADD COLUMN {name} {definition}")
        story_columns = await self.conn.execute("PRAGMA table_info(stories)")
        existing_story_columns = {row["name"] for row in await story_columns.fetchall()}
        if "cover_file_id" not in existing_story_columns:
            await self.conn.execute("ALTER TABLE stories ADD COLUMN cover_file_id TEXT")
        if "cover_url" not in existing_story_columns:
            await self.conn.execute("ALTER TABLE stories ADD COLUMN cover_url TEXT")
        if "source_url" not in existing_story_columns:
            await self.conn.execute("ALTER TABLE stories ADD COLUMN source_url TEXT")
        story_migrations = {
            "genre": "TEXT",
            "language": "TEXT",
            "total_episodes": "INTEGER",
            "show_status": "TEXT",
        }
        for name, definition in story_migrations.items():
            if name not in existing_story_columns:
                await self.conn.execute(f"ALTER TABLE stories ADD COLUMN {name} {definition}")
        columns = await self.conn.execute("PRAGMA table_info(chat_settings)")
        existing = {row["name"] for row in await columns.fetchall()}
        migrations = {
            "join_auto_approve": "INTEGER NOT NULL DEFAULT 0",
            "antiraid_enabled": "INTEGER NOT NULL DEFAULT 0",
            "duplicate_enabled": "INTEGER NOT NULL DEFAULT 1",
            "media_enabled": "INTEGER NOT NULL DEFAULT 0",
            "stickers_enabled": "INTEGER NOT NULL DEFAULT 0",
            "forwards_enabled": "INTEGER NOT NULL DEFAULT 0",
            "antiscam_enabled": "INTEGER NOT NULL DEFAULT 1",
        }
        for name, definition in migrations.items():
            if name not in existing:
                await self.conn.execute(f"ALTER TABLE chat_settings ADD COLUMN {name} {definition}")
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    def _db(self) -> aiosqlite.Connection:
        if not self.conn:
            raise RuntimeError("Database is not connected")
        return self.conn

    async def execute(self, sql: str, params: tuple = ()) -> int:
        cur = await self._db().execute(sql, params)
        await self._db().commit()
        return int(cur.lastrowid if cur.lastrowid is not None else cur.rowcount)

    async def fetchone(self, sql: str, params: tuple = ()):
        cur = await self._db().execute(sql, params)
        return await cur.fetchone()

    async def fetchall(self, sql: str, params: tuple = ()):
        cur = await self._db().execute(sql, params)
        return await cur.fetchall()

    async def setting(self, chat_id: int):
        await self.execute("INSERT OR IGNORE INTO chat_settings(chat_id) VALUES(?)", (chat_id,))
        return await self.fetchone("SELECT * FROM chat_settings WHERE chat_id=?", (chat_id,))

    async def log(self, chat_id: int, admin_id: int, action: str, target_id: int | None = None, details: str = ""):
        await self.execute(
            "INSERT INTO admin_logs(chat_id,admin_id,action,target_id,details) VALUES(?,?,?,?,?)",
            (chat_id, admin_id, action, target_id, details),
        )


# Authorized audio library: only Telegram file_ids for content the owner may distribute.
STORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS stories (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 title TEXT NOT NULL COLLATE NOCASE UNIQUE,
 description TEXT NOT NULL DEFAULT '',
 cover_file_id TEXT,
 cover_url TEXT,
 source_url TEXT,
 genre TEXT,
 language TEXT,
 total_episodes INTEGER,
 show_status TEXT,
 active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS story_episodes (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
 episode_number INTEGER NOT NULL,
 title TEXT NOT NULL DEFAULT '',
 telegram_file_id TEXT NOT NULL,
 media_type TEXT NOT NULL DEFAULT 'audio',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(story_id, episode_number)
);
"""

from __future__ import annotations
import re, time
from collections import defaultdict, deque
from aiogram import Bot
from aiogram.types import Message
from bot.db import Database

URL_RE = re.compile(r"(https?://|t\.me/|www\.)", re.I)
BAD_WORDS: set[str] = set()

class ModerationService:
    def __init__(self, db: Database):
        self.db = db
        self.recent: dict[tuple[int,int], deque[float]] = defaultdict(deque)

    async def is_admin(self, bot: Bot, chat_id: int, user_id: int) -> bool:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            return member.status in {"administrator", "creator"}
        except Exception:
            return False

    async def inspect(self, message: Message) -> str | None:
        if not message.from_user or not message.chat:
            return None
        chat_id, user_id = message.chat.id, message.from_user.id
        row = await self.db.setting(chat_id)
        black = await self.db.fetchone("SELECT 1 FROM blacklist WHERE chat_id=? AND user_id=?", (chat_id,user_id))
        if black:
            return "blacklist"
        body = message.text or message.caption or ""
        if row["links_enabled"] and URL_RE.search(body):
            return "link"
        if row["antiflood_enabled"]:
            key = (chat_id,user_id); now = time.monotonic(); q = self.recent[key]
            while q and now-q[0] > 8: q.popleft()
            q.append(now)
            if len(q) > 6:
                return "flood"
        return None

    async def enforce(self, bot: Bot, message: Message, reason: str) -> None:
        try:
            await message.delete()
        except Exception:
            pass
        if reason == "blacklist" and message.from_user:
            try: await bot.ban_chat_member(message.chat.id, message.from_user.id)
            except Exception: pass

    async def warn(self, chat_id: int, user_id: int, admin_id: int, reason: str) -> int:
        await self.db.execute("INSERT INTO warnings(chat_id,user_id,reason,admin_id) VALUES(?,?,?,?)",
                              (chat_id,user_id,reason,admin_id))
        row = await self.db.fetchone("SELECT COUNT(*) AS n FROM warnings WHERE chat_id=? AND user_id=?",
                                     (chat_id,user_id))
        return int(row["n"])

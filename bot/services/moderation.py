from __future__ import annotations
import hashlib, re, time
from collections import defaultdict, deque
from urllib.parse import urlparse
from aiogram import Bot
from aiogram.types import Message
from bot.db import Database

URL_RE = re.compile(r"(https?://[^\\s]+|www\\.[^\\s]+|t\\.me/[^\\s]+)", re.I)
SHORTENERS = {"bit.ly","tinyurl.com","t.co","cutt.ly","is.gd","rb.gy","rebrand.ly","ow.ly"}

def suspicious_url(text: str) -> bool:
    for raw in URL_RE.findall(text):
        candidate = raw if "://" in raw else "https://" + raw
        try:
            host = (urlparse(candidate).hostname or "").lower()
        except ValueError:
            return True
        if host in SHORTENERS or host.startswith("xn--") or "@" in raw:
            return True
    return False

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
        if await self.db.fetchone("SELECT 1 FROM blacklist WHERE chat_id=? AND user_id=?", (chat_id,user_id)):
            return "blacklist"
        body = message.text or message.caption or ""
        if row["links_enabled"] and URL_RE.search(body):
            return "link"
        if row["antiscam_enabled"] and suspicious_url(body):
            return "suspicious_link"
        words = await self.db.fetchall("SELECT word FROM word_filters WHERE chat_id=?", (chat_id,))
        lowered = body.casefold()
        if any(item["word"].casefold() in lowered for item in words if item["word"]):
            return "word_filter"
        if row["media_enabled"] and any((message.photo,message.video,message.document,message.audio,message.voice,message.animation,message.video_note)):
            return "media"
        if row["stickers_enabled"] and message.sticker:
            return "sticker"
        if row["forwards_enabled"] and message.forward_origin:
            return "forward"
        if body and row["duplicate_enabled"]:
            await self.db.execute("DELETE FROM message_fingerprints WHERE created_at < datetime('now','-30 seconds')")
            fingerprint = hashlib.sha256(body.strip().casefold().encode()).hexdigest()
            previous = await self.db.fetchone(
                "SELECT 1 FROM message_fingerprints WHERE chat_id=? AND user_id=? AND fingerprint=? AND created_at>=datetime('now','-30 seconds')",
                (chat_id,user_id,fingerprint))
            if previous:
                return "duplicate"
            await self.db.execute(
                "INSERT OR REPLACE INTO message_fingerprints(chat_id,user_id,fingerprint,created_at) VALUES(?,?,?,CURRENT_TIMESTAMP)",
                (chat_id,user_id,fingerprint))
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
            try:
                await bot.ban_chat_member(message.chat.id, message.from_user.id)
            except Exception:
                pass

    async def warn(self, chat_id: int, user_id: int, admin_id: int, reason: str) -> int:
        await self.db.execute("INSERT INTO warnings(chat_id,user_id,reason,admin_id) VALUES(?,?,?,?)",
                              (chat_id,user_id,reason,admin_id))
        row = await self.db.fetchone("SELECT COUNT(*) AS n FROM warnings WHERE chat_id=? AND user_id=?",
                                     (chat_id,user_id))
        return int(row["n"])

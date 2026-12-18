from __future__ import annotations
import asyncio, logging
from datetime import datetime, timezone
from aiogram import Bot
from bot.db import Database

log=logging.getLogger(__name__)

class SchedulerService:
    def __init__(self, db: Database, interval: float=5.0):
        self.db=db
        self.interval=interval
        self._stopping=False

    async def run(self, bot: Bot):
        self._stopping=False
        while not self._stopping:
            try:
                now=datetime.now(timezone.utc).isoformat()
                due=await self.db.fetchall("SELECT id,chat_id,text FROM scheduled_posts WHERE sent=0 AND send_at<=?",(now,))
                for item in due:
                    try:
                        await bot.send_message(item["chat_id"],item["text"])
                        await self.db.execute("UPDATE scheduled_posts SET sent=1 WHERE id=?",(item["id"],))
                    except Exception:
                        log.exception("Scheduled post %s failed",item["id"])
            except Exception:
                log.exception("Scheduler iteration failed")
            await asyncio.sleep(self.interval)

    def stop(self):
        self._stopping=True

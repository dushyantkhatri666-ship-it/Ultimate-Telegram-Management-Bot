from __future__ import annotations
from datetime import datetime, timezone
from aiogram import Router, Bot
from aiogram.filters import Command
from aiogram.types import Message
from bot.db import Database
from bot.services.moderation import ModerationService
from bot.services.backup import BackupService
from bot.config import Settings

def build_admin_router(db: Database, moderation: ModerationService, backup: BackupService, settings: Settings) -> Router:
    router=Router(name="admin-tools")

    async def admin_ok(message: Message, bot: Bot) -> bool:
        return bool(message.from_user and await moderation.is_admin(bot,message.chat.id,message.from_user.id))

    def target_id(message: Message):
        if message.reply_to_message and message.reply_to_message.from_user:
            return message.reply_to_message.from_user.id
        parts=(message.text or "").split()
        if len(parts)>1 and parts[1].isdigit(): return int(parts[1])
        return None

    @router.message(Command("blacklist"))
    async def blacklist(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        uid=target_id(message)
        if not uid: return await message.answer("Reply to a user or use /blacklist USER_ID [reason].")
        reason=(message.text or "").partition(" ")[2].strip()
        await db.execute("INSERT OR REPLACE INTO blacklist(chat_id,user_id,reason) VALUES(?,?,?)",(message.chat.id,uid,reason))
        await db.log(message.chat.id,message.from_user.id,"blacklist",uid,reason)
        await message.answer(f"User {uid} added to the blacklist.")

    @router.message(Command("unblacklist"))
    async def unblacklist(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        uid=target_id(message)
        if not uid: return await message.answer("Reply to a user or use /unblacklist USER_ID.")
        await db.execute("DELETE FROM blacklist WHERE chat_id=? AND user_id=?",(message.chat.id,uid))
        await message.answer(f"User {uid} removed from the blacklist.")

    @router.message(Command("note"))
    async def note(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        uid=target_id(message)
        if not uid or not message.reply_to_message: return await message.answer("Reply to a user's message: /note your note")
        value=(message.text or "").partition(" ")[2].strip()
        if not value: return await message.answer("Usage: reply to a user with /note note text")
        await db.execute("INSERT INTO user_notes(chat_id,user_id,note,admin_id) VALUES(?,?,?,?)",(message.chat.id,uid,value,message.from_user.id))
        await message.answer("User note saved.")

    @router.message(Command("notes"))
    async def notes(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        uid=target_id(message)
        if not uid: return await message.answer("Reply to a user or use /notes USER_ID.")
        rows=await db.fetchall("SELECT note,created_at FROM user_notes WHERE chat_id=? AND user_id=? ORDER BY id DESC LIMIT 10",(message.chat.id,uid))
        await message.answer("\\n".join(f"• {r['created_at']}: {r['note']}" for r in rows) or "No notes found.")

    @router.message(Command("setlang"))
    async def setlang(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        lang=(message.text or "").partition(" ")[2].strip().lower()
        if lang not in {"en","hi"}: return await message.answer("Usage: /setlang en|hi")
        await db.setting(message.chat.id)
        await db.execute("UPDATE chat_settings SET language=? WHERE chat_id=?",(lang,message.chat.id))
        await message.answer(f"Group language set to {lang}.")

    @router.message(Command("schedule"))
    async def schedule(message: Message, bot: Bot):
        if not await admin_ok(message,bot): return
        parts=(message.text or "").split(maxsplit=2)
        if len(parts)<3: return await message.answer("Usage: /schedule 2026-12-31T18:30:00+00:00 Your post")
        try:
            dt=datetime.fromisoformat(parts[1])
            if dt.tzinfo is None: raise ValueError("Timezone required")
        except ValueError:
            return await message.answer("Use ISO 8601 date/time with timezone, e.g. 2026-12-31T18:30:00+00:00")
        await db.execute("INSERT INTO scheduled_posts(chat_id,text,send_at) VALUES(?,?,?)",(message.chat.id,parts[2],dt.astimezone(timezone.utc).isoformat()))
        await message.answer("Post scheduled. Keep the bot online until it is sent.")

    @router.message(Command("backup"))
    async def create_backup(message: Message):
        if not message.from_user or message.from_user.id not in settings.owner_ids:
            return
        path=await backup.create()
        await message.answer(f"Database backup created: {path.name}")


    @router.message(Command("broadcast"))
    async def broadcast(message: Message, bot: Bot):
        if not message.from_user or message.from_user.id not in settings.owner_ids:
            return
        text=(message.text or "").partition(" ")[2].strip()
        if not text: return await message.answer("Usage: /broadcast announcement text")
        groups=await db.fetchall("SELECT chat_id FROM chat_settings")
        sent=0
        failed=0
        for group in groups:
            try:
                await bot.send_message(group["chat_id"],text)
                sent+=1
            except Exception:
                failed+=1
        await message.answer(f"Broadcast finished. Sent: {sent}; failed: {failed}.")

    @router.message(Command("botstatus"))
    async def bot_status(message: Message):
        if not message.from_user or message.from_user.id not in settings.owner_ids:
            return
        groups=await db.fetchone("SELECT COUNT(*) AS n FROM chat_settings")
        reports=await db.fetchone("SELECT COUNT(*) AS n FROM reports WHERE status='open'")
        await message.answer(f"Bot database status: online\\nConnected groups: {groups['n']}\\nOpen reports: {reports['n']}")

    return router

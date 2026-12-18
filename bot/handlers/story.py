from __future__ import annotations

from aiogram import Router, Bot, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from bot.db import Database
from bot.config import Settings


def build_story_router(db: Database, settings: Settings) -> Router:
    router = Router(name="story-library")

    def is_owner(user_id: int) -> bool:
        return user_id in settings.owner_ids

    async def require_owner(message: Message) -> bool:
        if message.from_user and is_owner(message.from_user.id):
            return True
        actual_id = message.from_user.id if message.from_user else "unknown"
        await message.answer(
            "⛔ यह Owner-only command है।\\n"
            f"तुम्हारा Telegram ID: <code>{actual_id}</code>\\n"
            "Railway → Variables में OWNER_IDS की value में यही numeric ID डालो, फिर redeploy करो।"
        )
        return False

    @router.message(Command("myid"))
    async def my_id(message: Message):
        uid = message.from_user.id if message.from_user else "unknown"
        configured = bool(message.from_user and is_owner(message.from_user.id))
        await message.answer(
            f"🆔 Telegram ID: <code>{uid}</code>\\n"
            f"Owner access: {'✅ enabled' if configured else '❌ not enabled'}"
        )

    @router.message(Command("addstory"))
    async def add_story(message: Message):
        if not await require_owner(message):
            return
        title = (message.text or "").partition(" ")[2].strip()
        if not title:
            return await message.answer("उपयोग: /addstory कहानी का नाम")
        try:
            await db.execute("INSERT INTO stories(title) VALUES(?)", (title,))
        except Exception:
            row = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
            if row:
                return await message.answer(f"यह कहानी पहले से है। Story ID: {row['id']}")
            raise
        row = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
        await message.answer(f"कहानी जोड़ दी गई।\nStory ID: {row['id']}\nअब ऑडियो एपिसोड जोड़ने के लिए /addepisode {row['id']} 1 एपिसोड का नाम लिखें और इस कमांड का जवाब ऑडियो से दें।")

    @router.message(Command("addepisode"))
    async def add_episode(message: Message):
        if not await require_owner(message):
            return
        if not message.reply_to_message:
            return await message.answer("किसी ऑडियो/वॉइस फाइल पर reply करके लिखें: /addepisode STORY_ID EPISODE_NUMBER Episode title")
        media = message.reply_to_message.audio or message.reply_to_message.document or message.reply_to_message.voice
        if not media or not getattr(media, "file_id", None):
            return await message.answer("Reply की गई पोस्ट में audio, voice या audio document होना चाहिए।")
        parts = (message.text or "").split(maxsplit=3)
        if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
            return await message.answer("उपयोग: /addepisode STORY_ID EPISODE_NUMBER Episode title")
        story_id, number = int(parts[1]), int(parts[2])
        title = parts[3] if len(parts) > 3 else f"Episode {number}"
        story = await db.fetchone("SELECT id FROM stories WHERE id=? AND active=1", (story_id,))
        if not story:
            return await message.answer("Story ID नहीं मिली। पहले /addstory करें।")
        media_type = "voice" if message.reply_to_message.voice else "document" if message.reply_to_message.document else "audio"
        try:
            await db.execute(
                "INSERT INTO story_episodes(story_id,episode_number,title,telegram_file_id,media_type) VALUES(?,?,?,?,?)",
                (story_id, number, title, media.file_id, media_type),
            )
        except Exception:
            return await message.answer("इस कहानी में यह episode number पहले से मौजूद है।")
        await message.answer(f"Episode {number} सुरक्षित कर दिया गया।")

    @router.message(Command("stories"))
    async def search_stories(message: Message):
        query = (message.text or "").partition(" ")[2].strip()
        if query:
            rows = await db.fetchall("SELECT id,title FROM stories WHERE active=1 AND title LIKE ? ORDER BY title LIMIT 20", (f"%{query}%",))
        else:
            rows = await db.fetchall("SELECT id,title FROM stories WHERE active=1 ORDER BY title LIMIT 20")
        if not rows:
            return await message.answer("कोई कहानी नहीं मिली।")
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=row["title"][:60], callback_data=f"story:{row['id']}")]
            for row in rows
        ])
        await message.answer("कहानी चुनें:", reply_markup=keyboard)

    @router.callback_query(F.data.startswith("story:"))
    async def show_episodes(query: CallbackQuery):
        story_id = int(query.data.split(":", 1)[1])
        story = await db.fetchone("SELECT title FROM stories WHERE id=? AND active=1", (story_id,))
        if not story:
            return await query.answer("कहानी उपलब्ध नहीं है।", show_alert=True)
        rows = await db.fetchall("SELECT id,episode_number,title FROM story_episodes WHERE story_id=? ORDER BY episode_number LIMIT 100", (story_id,))
        if not rows:
            return await query.answer("इस कहानी के एपिसोड अभी उपलब्ध नहीं हैं।", show_alert=True)
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"भाग {row['episode_number']} — {row['title']}"[:60], callback_data=f"episode:{row['id']}")]
            for row in rows
        ])
        await query.message.answer(f"<b>{story['title']}</b>\nएपिसोड चुनें:", reply_markup=keyboard)
        await query.answer()

    @router.callback_query(F.data.startswith("episode:"))
    async def send_episode(query: CallbackQuery, bot: Bot):
        episode_id = int(query.data.split(":", 1)[1])
        row = await db.fetchone(
            "SELECT s.title AS story_title,e.episode_number,e.title,e.telegram_file_id,e.media_type FROM story_episodes e JOIN stories s ON s.id=e.story_id WHERE e.id=? AND s.active=1",
            (episode_id,),
        )
        if not row:
            return await query.answer("यह एपिसोड उपलब्ध नहीं है।", show_alert=True)
        caption = f"{row['story_title']} — भाग {row['episode_number']}: {row['title']}"[:1000]
        try:
            if row["media_type"] == "voice":
                await bot.send_voice(query.from_user.id, row["telegram_file_id"], caption=caption)
            elif row["media_type"] == "document":
                await bot.send_document(query.from_user.id, row["telegram_file_id"], caption=caption)
            else:
                await bot.send_audio(query.from_user.id, row["telegram_file_id"], caption=caption, title=row["title"][:64])
        except Exception:
            return await query.answer("ऑडियो भेज नहीं पाया। पहले बॉट को निजी चैट में /start भेजें, फिर दोबारा कोशिश करें।", show_alert=True)
        await query.answer("एपिसोड भेज दिया गया।")

    @router.message(Command("storyhelp"))
    async def story_help(message: Message):
        await message.answer(
            "📚 <b>Story Library</b>\n"
            "/stories — सभी कहानियाँ\n"
            "/stories कहानी का नाम — खोजें\n"
            "एपिसोड चुनकर ऑडियो प्राप्त करें।\n\n"
            "Admin: /addstory नाम और ऑडियो पर reply करके /addepisode STORY_ID NUMBER नाम"
        )

    return router

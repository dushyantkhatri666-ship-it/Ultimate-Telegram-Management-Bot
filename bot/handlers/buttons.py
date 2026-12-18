from __future__ import annotations
import re
from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from bot.db import Database
from bot.config import Settings

URL_RE = re.compile(r"https?://[^\\s<>\\x22\\x27]+", re.IGNORECASE)
DEFAULT_BUTTON_LABEL = "Play Now"


def extract_url(message: Message) -> str | None:
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    for entity in entities:
        if entity.type == "text_link" and entity.url:
            return entity.url
        if entity.type == "url":
            value = text[entity.offset:entity.offset + entity.length]
            if value.startswith(("http://", "https://")):
                return value
    match = URL_RE.search(text)
    return match.group(0).rstrip(").,!?") if match else None


def build_button_router(db: Database, settings: Settings) -> Router:
    router = Router(name="auto-button-maker")

    async def is_owner(message: Message) -> bool:
        if message.from_user and message.from_user.id in settings.owner_ids:
            return True
        await message.answer("⛔ यह command केवल bot owner चला सकता है।")
        return False

    async def get_setting(key: str, default: str) -> str:
        row = await db.fetchone("SELECT value FROM bot_settings WHERE key=?", (key,))
        return row["value"] if row else default

    async def set_setting(key: str, value: str) -> None:
        await db.execute("INSERT OR REPLACE INTO bot_settings(key,value) VALUES(?,?)", (key, value))

    async def apply_button(bot: Bot, chat_id: int, message_id: int, url: str, label: str) -> None:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, url=url)]
        ])
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=keyboard)

    @router.message(Command("setbutton"))
    async def set_button(message: Message):
        if not await is_owner(message):
            return
        label = (message.text or "").partition(" ")[2].strip()
        if not label:
            return await message.answer("उदाहरण: /setbutton Play Now")
        if len(label) > 64:
            return await message.answer("बटन का नाम 64 अक्षरों से छोटा रखें।")
        await set_setting("button_label", label)
        await message.answer(f"✅ बटन का नाम सेव हो गया: <b>{label}</b>")

    @router.message(Command("buttonauto"))
    async def button_auto(message: Message):
        if not await is_owner(message):
            return
        value = (message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on", "off"}:
            current = await get_setting("button_auto", "on")
            return await message.answer(f"Auto Button Maker: <b>{current.upper()}</b>\nइसे बदलने के लिए /buttonauto on या /buttonauto off")
        await set_setting("button_auto", value)
        await message.answer(f"✅ नए चैनल पोस्ट के लिए Auto Button Maker {value.upper()} कर दिया।")

    @router.message(Command("buttonize"))
    async def buttonize_forwarded(message: Message, bot: Bot):
        if not await is_owner(message):
            return
        forwarded = message.reply_to_message
        if not forwarded or not forwarded.forward_origin:
            return await message.answer("पहले चैनल की पुरानी पोस्ट मुझे forward करो, फिर उस forwarded पोस्ट पर reply करके /buttonize भेजो।")
        origin = forwarded.forward_origin
        if getattr(origin, "type", None) != "channel":
            return await message.answer("यह चैनल पोस्ट का forward नहीं लग रहा। सीधे चैनल से पोस्ट forward करो।")
        url = extract_url(forwarded)
        if not url:
            return await message.answer("इस पोस्ट में कोई http/https लिंक नहीं मिला।")
        label = await get_setting("button_label", DEFAULT_BUTTON_LABEL)
        try:
            await apply_button(bot, origin.chat.id, origin.message_id, url, label)
        except Exception as exc:
            return await message.answer(
                "❌ मूल चैनल पोस्ट पर बटन नहीं लग पाया। Bot को उस चैनल में admin बनाकर "
                "Edit Messages permission दो।\n"
                f"<code>{type(exc).__name__}</code>"
            )
        await message.answer(f"✅ पुरानी पोस्ट पर <b>{label}</b> बटन लगा दिया।")

    @router.channel_post()
    async def auto_button_new_channel_post(message: Message, bot: Bot):
        if await get_setting("button_auto", "on") != "on":
            return
        url = extract_url(message)
        if not url:
            return
        label = await get_setting("button_label", DEFAULT_BUTTON_LABEL)
        try:
            await apply_button(bot, message.chat.id, message.message_id, url, label)
        except Exception:
            # Do not interrupt channel publishing if Telegram permissions are missing.
            return

    return router

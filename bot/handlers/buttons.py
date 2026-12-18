from __future__ import annotations
import re
import asyncio
import json
from html import escape
from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, MessageEntity, InlineKeyboardMarkup, InlineKeyboardButton
from bot.db import Database
from bot.config import Settings

URL_RE = re.compile(r"https?://[^\s<>\x22\x27]+", re.IGNORECASE)
DEFAULT_BUTTON_LABEL = "Play Now"
BULK_LIMIT = 500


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

    def remove_visible_url(content: str | None, entities, url: str):
        """Remove a visible URL or the label text of a matching hidden text_link."""
        if not content:
            return content, entities

        def utf16_to_index(value: str, offset: int) -> int:
            units = 0
            for index, char in enumerate(value):
                next_units = units + (2 if ord(char) > 0xFFFF else 1)
                if next_units > offset:
                    return index
                units = next_units
            return len(value)

        # Remove the URL (including hidden-link label) and the known decorative
        # 📎📎➡️ line. Keep all other story text and emoji untouched.
        spans = []
        for entity in entities or []:
            if entity.type == "text_link" and entity.url == url:
                spans.append((
                    utf16_to_index(content, entity.offset),
                    utf16_to_index(content, entity.offset + entity.length),
                ))
                break

        if not spans:
            match = next((
                item for item in URL_RE.finditer(content)
                if item.group(0).rstrip(").,!?") == url
            ), None)
            if match:
                spans.append(match.span())

        spans.extend(m.span() for m in re.finditer(r"📎\\s*📎\\s*➡️[^\\r\\n]*", content))
        if not spans:
            return content, entities

        spans.sort()
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))

        cleaned = content
        for start, end in reversed(merged):
            cleaned = cleaned[:start] + cleaned[end:]
        cleaned = re.sub(r"[ \\t]{2,}", " ", cleaned)
        cleaned = re.sub(r" *\\n[ \\t]*\\n(?:[ \\t]*\\n)+", "\\n\\n", cleaned).strip()

        removed_unit_spans = [
            (len(content[:start].encode("utf-16-le")) // 2,
             len(content[:end].encode("utf-16-le")) // 2)
            for start, end in merged
        ]
        adjusted = []
        for entity in entities or []:
            e_start = entity.offset
            e_end = entity.offset + entity.length
            if any(e_start < end and e_end > start for start, end in removed_unit_spans):
                continue
            shift = sum(end - start for start, end in removed_unit_spans if end <= e_start)
            adjusted.append(entity.model_copy(update={"offset": max(0, e_start - shift)}))
        return cleaned, adjusted

    async def apply_button(
        bot: Bot, chat_id: int, message_id: int, url: str, label: str,
        content: str | None, entities, is_caption: bool,
    ) -> None:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=label, url=url)]
        ])
        cleaned, adjusted_entities = remove_visible_url(content, entities, url)
        if is_caption:
            await bot.edit_message_caption(
                chat_id=chat_id, message_id=message_id, caption=cleaned or "",
                caption_entities=adjusted_entities or None, reply_markup=keyboard,
            )
        elif cleaned is not None:
            await bot.edit_message_text(
                chat_id=chat_id, message_id=message_id, text=cleaned,
                entities=adjusted_entities or None, reply_markup=keyboard,
            )
        else:
            await bot.edit_message_reply_markup(
                chat_id=chat_id, message_id=message_id, reply_markup=keyboard
            )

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
        await message.answer(f"✅ बटन का नाम सेव हो गया: <b>{escape(label)}</b>")

    @router.message(Command("buttonauto"))
    async def button_auto(message: Message):
        if not await is_owner(message):
            return
        value = (message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on", "off"}:
            current = await get_setting("button_auto", "on")
            return await message.answer(f"Auto Button Maker: <b>{current.upper()}</b>\\nइसे बदलने के लिए /buttonauto on या /buttonauto off")
        await set_setting("button_auto", value)
        await message.answer(f"✅ नए चैनल पोस्ट के लिए Auto Button Maker {value.upper()} कर दिया।")

    # Forward old channel posts to the bot in one or more batches. They are queued,
    # not edited yet, so the owner can review the count before starting bulk mode.
    @router.message(F.forward_origin)
    async def collect_forwarded_posts(message: Message):
        if not await is_owner(message):
            return
        origin = message.forward_origin
        if getattr(origin, "type", None) != "channel":
            return
        url = extract_url(message)
        if not url:
            return
        await db.execute(
            """INSERT OR IGNORE INTO button_queue
               (source_chat_id,source_message_id,url,content,entities,is_caption)
               VALUES(?,?,?,?,?,?)""",
            (
                origin.chat.id, origin.message_id, url,
                message.text or message.caption or "",
                json.dumps([e.model_dump(exclude_none=True) for e in (message.entities or message.caption_entities or [])]),
                1 if message.caption is not None else 0,
            ),
        )

    @router.message(Command("buttonqueue"))
    async def button_queue_status(message: Message):
        if not await is_owner(message):
            return
        row = await db.fetchone("SELECT COUNT(*) AS n FROM button_queue")
        count = int(row["n"])
        await message.answer(
            f"📥 Bulk Button Queue में <b>{count}</b> पोस्ट हैं।\\n"
            "सभी पर बटन लगाने के लिए /buttonizeall भेजें।"
        )

    @router.message(Command("buttonclear"))
    async def clear_button_queue(message: Message):
        if not await is_owner(message):
            return
        await db.execute("DELETE FROM button_queue")
        await message.answer("🧹 Bulk Button Queue खाली कर दी गई। चैनल की पोस्ट नहीं हटाई गईं।")

    @router.message(Command("buttonizeall"))
    async def buttonize_all(message: Message, bot: Bot):
        if not await is_owner(message):
            return
        rows = await db.fetchall(
            "SELECT id,source_chat_id,source_message_id,url,content,entities,is_caption FROM button_queue ORDER BY id LIMIT ?",
            (BULK_LIMIT,),
        )
        if not rows:
            return await message.answer("📭 Queue खाली है। पहले चैनल की पुरानी पोस्ट bot को forward करो।")
        label = await get_setting("button_label", DEFAULT_BUTTON_LABEL)
        success = 0
        failed = 0
        for row in rows:
            try:
                await apply_button(
                    bot, int(row["source_chat_id"]), int(row["source_message_id"]),
                    str(row["url"]), label, str(row["content"] or ""),
                    [MessageEntity(**e) for e in json.loads(row["entities"] or "[]")],
                    bool(row["is_caption"]),
                )
                await db.execute("DELETE FROM button_queue WHERE id=?", (row["id"],))
                success += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.05)
        remaining = await db.fetchone("SELECT COUNT(*) AS n FROM button_queue")
        await message.answer(
            f"✅ Bulk काम पूरा।\\n"
            f"सफल: <b>{success}</b> पोस्ट\\n"
            f"असफल: <b>{failed}</b> पोस्ट\\n"
            f"Queue में बाकी: <b>{int(remaining['n'])}</b> पोस्ट\\n"
            "असफल पोस्ट Queue में रखी हैं; permission ठीक करके /buttonizeall दोबारा भेज सकते हो।"
        )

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
            await apply_button(
                bot, origin.chat.id, origin.message_id, url, label,
                forwarded.text or forwarded.caption or "",
                forwarded.entities or forwarded.caption_entities or [],
                forwarded.caption is not None,
            )
        except Exception as exc:
            return await message.answer(
                "❌ मूल चैनल पोस्ट पर बटन नहीं लग पाया। Bot को उस चैनल में admin बनाकर "
                "Edit Messages permission दो。\\n"
                f"<code>{type(exc).__name__}</code>"
            )
        await message.answer(f"✅ पुरानी पोस्ट पर <b>{escape(label)}</b> बटन लगा दिया।")

    @router.channel_post()
    async def auto_button_new_channel_post(message: Message, bot: Bot):
        if await get_setting("button_auto", "on") != "on":
            return
        url = extract_url(message)
        if not url:
            return
        label = await get_setting("button_label", DEFAULT_BUTTON_LABEL)
        try:
            await apply_button(
                bot, message.chat.id, message.message_id, url, label,
                message.text or message.caption or "",
                message.entities or message.caption_entities or [],
                message.caption is not None,
            )
        except Exception:
            # Do not interrupt channel publishing if Telegram permissions are missing.
            return

    return router

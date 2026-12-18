from __future__ import annotations
from html.parser import HTMLParser
from html import escape
from urllib.parse import urlparse
import re
import httpx
from aiogram import Router, Bot, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from bot.db import Database
from bot.config import Settings

def build_story_router(db: Database, settings: Settings) -> Router:
    router = Router(name="story-library")
    def is_owner(uid: int) -> bool:
        return uid in settings.owner_ids
    async def owner_msg(message: Message) -> bool:
        if message.from_user and is_owner(message.from_user.id): return True
        uid = message.from_user.id if message.from_user else "unknown"
        await message.answer(f"⛔ Owner access नहीं मिला। Telegram ID: <code>{uid}</code>\\nOWNER_IDS में यही ID रखें।")
        return False
    async def owner_cb(query: CallbackQuery) -> bool:
        if is_owner(query.from_user.id): return True
        await query.answer("यह सुविधा केवल Owner के लिए है।", show_alert=True)
        return False
    def parse_meta(value: str):
        title, sep, desc = value.partition("|")
        return title.strip(), desc.strip() if sep else ""

    async def show_story(target: Message, sid: int, uid: int):
        s = await db.fetchone(
            "SELECT id,title,description,cover_file_id,cover_url,genre,language,total_episodes,show_status FROM stories WHERE id=? AND active=1",
            (sid,),
        )
        if not s:
            return await target.answer("यह कहानी उपलब्ध नहीं है।")
        eps = await db.fetchall(
            "SELECT id,episode_number,title FROM story_episodes WHERE story_id=? ORDER BY episode_number",
            (sid,),
        )
        total = s["total_episodes"]
        total_text = f"{total:,}" if isinstance(total, int) and total > 0 else "Pocket FM पेज पर उपलब्ध नहीं"
        description = (s["description"] or "Pocket FM पेज पर विवरण उपलब्ध नहीं है।").strip()[:520]
        caption = (
            f"📚 <b>{s['title']}</b>\n"
            f"🎭 Genre: <b>{s['genre'] or 'पेज पर उपलब्ध नहीं'}</b>\n"
            f"🌐 Language: <b>{s['language'] or 'पेज पर उपलब्ध नहीं'}</b>\n"
            f"📱 Platform: <b>Pocket FM</b>\n"
            f"🎧 Pocket FM कुल एपिसोड: <b>{total_text}</b>\n"
            f"📌 Status: <b>{s['show_status'] or 'पेज पर उपलब्ध नहीं'}</b>\n"
            f"🎵 बॉट में अपलोड एपिसोड: <b>{len(eps)}</b>\n"
            f"\n📝 <b>विवरण</b>\n{description}"
        )
        if len(caption) > 1024:
            caption = caption[:1000].rsplit(" ", 1)[0] + "…"
        rows = [[InlineKeyboardButton(text=f"▶️ भाग {e['episode_number']} — {e['title']}"[:60], callback_data=f"episode:{e['id']}")] for e in eps[:80]]
        if is_owner(uid):
            rows += [
                [InlineKeyboardButton(text="✏️ स्टोरी संपादित करें", callback_data=f"storyedit:{sid}")],
                [InlineKeyboardButton(text="🖼 कवर फोटो बदलें", callback_data=f"storycover:{sid}")],
                [InlineKeyboardButton(text="🗑 पूरी स्टोरी डिलीट करें", callback_data=f"storydelete:{sid}")]
            ]
        rows.append([InlineKeyboardButton(text="⬅️ सभी कहानियाँ", callback_data="storieshome")])
        markup = InlineKeyboardMarkup(inline_keyboard=rows)
        if s["cover_file_id"]:
            await target.answer_photo(s["cover_file_id"], caption=caption, reply_markup=markup)
        elif s["cover_url"]:
            try:
                await target.answer_photo(s["cover_url"], caption=caption, reply_markup=markup)
            except Exception:
                await target.answer(caption, reply_markup=markup)
        else:
            await target.answer(caption, reply_markup=markup)

    @router.message(Command("myid"))
    async def myid(message: Message):
        uid = message.from_user.id if message.from_user else "unknown"
        await message.answer(f"🆔 Telegram ID: <code>{uid}</code>\\nOwner access: {'✅ enabled' if message.from_user and is_owner(message.from_user.id) else '❌ not enabled'}")


    class PocketFMMetadata(HTMLParser):
        def __init__(self):
            super().__init__()
            self.meta = {}
            self.page_title = False
            self.title_text = []
            self.visible_text = []
            self.image_urls = []
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag.lower() == "meta":
                key = (attrs.get("property") or attrs.get("name") or "").lower()
                if key in ("og:title", "og:description", "og:image", "twitter:title", "twitter:description", "twitter:image") and attrs.get("content"):
                    self.meta.setdefault(key, attrs["content"].strip())
            elif tag.lower() == "img":
                image_url = attrs.get("src") or attrs.get("data-src") or attrs.get("data-original")
                if image_url and image_url.startswith("https://"):
                    self.image_urls.append(image_url)
            elif tag.lower() == "title":
                self.page_title = True
        def handle_endtag(self, tag):
            if tag.lower() == "title":
                self.page_title = False
        def handle_data(self, data):
            clean = " ".join(data.split())
            if clean:
                self.visible_text.append(clean)
            if self.page_title and clean:
                self.title_text.append(clean)

    async def translate_description_to_hindi(description: str) -> str:
        if not description:
            return ""
        if re.search(r"[\u0900-\u097F]", description):
            return description
        try:
            async with httpx.AsyncClient(timeout=12.0) as translate_client:
                response = await translate_client.get(
                    "https://api.mymemory.translated.net/get",
                    params={"q": description[:4500], "langpair": "en|hi"},
                )
                response.raise_for_status()
                payload = response.json()
            translated = payload.get("responseData", {}).get("translatedText", "")
            if str(payload.get("responseStatus")) == "200" and translated:
                from html import unescape
                return unescape(translated).strip()
        except Exception:
            pass
        return ""

    @router.message(Command("story"))
    async def story_command(message: Message):
        if not await owner_msg(message): return
        raw = (message.text or "").partition(" ")[2].strip()
        if not raw:
            return await message.answer("तीन तरीके:\\n/story कहानी का नाम\\n/story Pocket FM लिंक\\n/story कहानी का नाम | Pocket FM लिंक")
        supplied_title = ""
        url = ""
        if "|" in raw:
            supplied_title, url = [part.strip() for part in raw.split("|", 1)]
        else:
            words = raw.split()
            url_index = next((i for i, word in enumerate(words) if word.startswith("https://")), None)
            if url_index is not None:
                supplied_title = " ".join(words[:url_index]).strip()
                url = " ".join(words[url_index:]).strip()
            else:
                supplied_title = raw
        if not url:
            title = supplied_title[:180]
            existing = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
            if existing:
                sid = existing["id"]
                note = "यह स्टोरी पहले से लाइब्रेरी में थी।"
            else:
                await db.execute("INSERT INTO stories(title,description) VALUES(?,?)", (title, ""))
                saved = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
                sid = saved["id"]
                note = "नाम से स्टोरी एंट्री बना दी।"
            return await message.answer(f"✅ {note}\\n📚 <b>{escape(title)}</b>\\nStory ID: <code>{sid}</code>\\nसिर्फ नाम से कवर/विवरण अपने-आप नहीं मिलते। अगर लिंक भेजोगे तो सार्वजनिक पेज से जानकारी लेने की कोशिश करूँगा।\\nऑडियो पर reply करके: <code>/addepisode {sid} 1 एपिसोड का नाम</code>")
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in ("pocketfm.com", "www.pocketfm.com"):
            return await message.answer("कृपया Pocket FM का https स्टोरी लिंक भेजें।")
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0"}) as client:
                response = await client.get(url)
                response.raise_for_status()
            parser = PocketFMMetadata()
            parser.feed(response.text[:2000000])
            page_title = parser.meta.get("og:title") or parser.meta.get("twitter:title") or " ".join(parser.title_text).strip()
            page_title = re.sub(r"\s*[|—-]\s*(Audio Series|Pocket FM).*$", "", page_title, flags=re.I).strip()
            title = (supplied_title or page_title).strip()[:180]
            visible = " ".join(parser.visible_text)
            description = (parser.meta.get("og:description") or parser.meta.get("twitter:description") or "").strip()
            if not description:
                age_index = re.search(r"Age Rating\s+(?:Loading\s*)?", visible, flags=re.I)
                if age_index:
                    remaining = visible[age_index.end():]
                    description = re.split(r"Show Team|Original Author", remaining, maxsplit=1, flags=re.I)[0].strip()
            original_description = description
            description = await translate_description_to_hindi(description[:4500])
            if not description and original_description:
                description = "हिंदी अनुवाद अभी उपलब्ध नहीं है। मूल विवरण Pocket FM लिंक पर देखें।"
            if not cover:
                cover = next((image for image in parser.image_urls if image.startswith("https://")), "")
            genre_match = re.search(r"Genre\s+([A-Za-z]+)", visible, flags=re.I)
            episodes_match = re.search(r"\b([\d,]+)\s+episodes\b", visible, flags=re.I)
            genre = genre_match.group(1).strip() if genre_match else ""
            total_episodes = int(episodes_match.group(1).replace(",", "")) if episodes_match else None
            status = "Completed" if re.search(r"\bCompleted\b", visible, flags=re.I) else ("Ongoing" if re.search(r"\bOngoing\b", visible, flags=re.I) else "")
            language_match = re.search(r"Language\s+([A-Za-z][A-Za-z -]{1,30})", visible, flags=re.I)
            language = language_match.group(1).strip() if language_match else ""
            if not title:
                return await message.answer("इस लिंक से स्टोरी का नाम नहीं मिला। नाम लिखकर फिर कोशिश करो।")
            existing = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
            if existing:
                await db.execute("UPDATE stories SET description=?,cover_url=?,source_url=?,genre=?,language=?,total_episodes=?,show_status=? WHERE id=?", (description, cover, url, genre, language, total_episodes, status, existing["id"]))
                sid, note = existing["id"], "पुरानी स्टोरी की जानकारी अपडेट कर दी।"
            else:
                await db.execute("INSERT INTO stories(title,description,cover_url,source_url,genre,language,total_episodes,show_status) VALUES(?,?,?,?,?,?,?,?)", (title, description, cover, url, genre, language, total_episodes, status))
                saved = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
                sid, note = saved["id"], "नई स्टोरी जोड़ दी।"
            await message.answer(f"✅ {note}\\nअब नीचे स्टोरी कार्ड है। Story ID: <code>{sid}</code>\\nऑडियो जोड़ने के लिए अपनी अनुमति-प्राप्त ऑडियो पर reply करके लिखो: <code>/addepisode {sid} 1 एपिसोड का नाम</code>")
            await show_story(message, sid, message.from_user.id)
        except httpx.HTTPError:
            await message.answer("Pocket FM पेज नहीं खुल पाया। लिंक जाँचो या सिर्फ नाम से एंट्री बना लो।")
        except Exception:
            await message.answer("जानकारी पढ़ते समय समस्या आई। /addstory से मैन्युअल जोड़ सकते हो।")

    class PocketSearchLinks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []
            self._href = ""
            self._text = []
        def handle_starttag(self, tag, attrs):
            if tag == "a":
                attrs = dict(attrs)
                self._href = attrs.get("href", "")
                self._text = []
        def handle_data(self, data):
            if self._href:
                self._text.append(data)
        def handle_endtag(self, tag):
            if tag == "a" and self._href:
                self.links.append((self._href, " ".join(self._text).strip()))
                self._href = ""
                self._text = []

    async def find_pocketfm_show(title: str):
        query = f'site:pocketfm.com/show "{title}"'
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            response = await client.get("https://html.duckduckgo.com/html/", params={"q": query})
            response.raise_for_status()
        search_parser = PocketSearchLinks()
        search_parser.feed(response.text[:1500000])
        wanted = {w.lower() for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2}
        candidates = []
        for href, label in search_parser.links:
            if "pocketfm.com/show/" not in href:
                continue
            if href.startswith("//"):
                href = "https:" + href
            if href.startswith("/"):
                continue
            words = {w.lower() for w in re.findall(r"[a-z0-9]+", label.lower()) if len(w) > 2}
            score = len(wanted & words) / max(1, len(wanted))
            candidates.append((score, href))
        candidates.sort(reverse=True)
        if candidates and candidates[0][0] >= 0.5:
            return candidates[0][1]
        return ""

    @router.message(Command("storycard"))
    async def storycard_from_channel_post(message: Message, bot: Bot):
        if not await owner_msg(message): return
        source = message.reply_to_message
        if not source:
            return await message.answer("पहले चैनल की फोटो+लिंक वाली पोस्ट बॉट को Forward करो, फिर Forward की हुई पोस्ट पर Reply करके /storycard लिखो।")
        if not source.photo:
            return await message.answer("Forward की गई पोस्ट में फोटो नहीं मिली।")
        origin = getattr(source, "forward_origin", None)
        source_chat = getattr(origin, "chat", None)
        source_message_id = getattr(origin, "message_id", None)
        if not source_chat or not source_message_id:
            return await message.answer("पोस्ट को Telegram के Forward विकल्प से भेजो, Copy/Paste मत करो।")
        source_caption = source.caption or ""
        urls = re.findall(r"https?://[^\s<>]+", source_caption)
        urls.extend(entity.url for entity in (source.caption_entities or []) if getattr(entity, "url", None))
        urls = list(dict.fromkeys(u.rstrip(".,;!?)\]") for u in urls))
        play_url = next((u for u in urls if urlparse(u).hostname in ("t.me", "www.t.me", "telegram.me", "www.telegram.me")), "")
        if not play_url:
            play_url = next((u for u in urls if urlparse(u).hostname not in ("pocketfm.com", "www.pocketfm.com")), "")
        # Remove visible labels belonging to Telegram hidden text links.
        # Their target URLs are retained separately for the Play Story button.
        caption_bytes = source_caption.encode("utf-16-le")
        spans = []
        for entity in (source.caption_entities or []):
            if getattr(entity, "url", None):
                spans.append((entity.offset * 2, (entity.offset + entity.length) * 2))
        for span_start, span_end in sorted(spans, reverse=True):
            caption_bytes = caption_bytes[:span_start] + (" " * ((span_end - span_start) // 2)).encode("utf-16-le") + caption_bytes[span_end:]
        title_text = caption_bytes.decode("utf-16-le", errors="ignore")
        for u in urls:
            title_text = title_text.replace(u, " ")
        title_text = re.sub(r"https?://\\S+", " ", title_text)

        # Ignore decorative labels such as "Complete Story Click Here",
        # including stylized Unicode lettering and emoji around the phrase.
        def normalized_label(value: str) -> str:
            value = value.casefold().translate(str.maketrans({
                "ƈ": "c", "ơ": "o", "ɱ": "m", "℘": "p", "Ɩ": "l",
                "ɛ": "e", "ɬ": "t", "ₛ": "s", "ₜ": "t", "ₒ": "o", "ᵣ": "r",
            }))
            return re.sub(r"[^a-z]+", "", value)

        kept_lines = []
        for line in title_text.splitlines():
            if "completestoryclickhere" in normalized_label(line):
                continue
            kept_lines.append(line)
        title_text = " ".join(kept_lines)
        title = re.sub(r"\\s+", " ", title_text).strip(" |—-:\\n\\t")
        title = re.sub(r"^[^\\w\\u0900-\\u097F]+|[^\\w\\u0900-\\u097F]+$", "", title)
        if not title:
            return await message.answer("फोटो के caption में स्टोरी का नाम नहीं मिला। नाम और चैनल लिंक दोनों caption में होने चाहिए।")
        if not play_url:
            return await message.answer("चैनल का Play लिंक नहीं मिला। फोटो के caption में चैनल लिंक रखें।")
        try:
            pocket_url = await find_pocketfm_show(title)
            if not pocket_url:
                return await message.answer(f"Pocket FM पर “{escape(title)}” नाम से भरोसेमंद मैच नहीं मिला। गलत स्टोरी नहीं जोड़ूँगा।")
            async with httpx.AsyncClient(timeout=25.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
                response = await client.get(pocket_url)
                response.raise_for_status()
            parser = PocketFMMetadata()
            parser.feed(response.text[:3000000])
            visible = " ".join(parser.visible_text)
            page_title = parser.meta.get("og:title") or parser.meta.get("twitter:title") or " ".join(parser.title_text).strip()
            page_title = re.sub(r"\s*[|—-]\s*(Audio Series|Pocket FM).*$", "", page_title, flags=re.I).strip()
            actual_title = page_title or title
            description = (parser.meta.get("og:description") or parser.meta.get("twitter:description") or "").strip()
            if not description:
                age_index = re.search(r"Age Rating\s+(?:Loading\s*)?", visible, flags=re.I)
                if age_index:
                    description = re.split(r"Show Team|Original Author", visible[age_index.end():], maxsplit=1, flags=re.I)[0].strip()
            if not description:
                return await message.answer("Pocket FM पर स्टोरी मिल गई, लेकिन पूरा विवरण सार्वजनिक पेज से नहीं मिला।")
            hindi_description = await translate_description_to_hindi(description[:4500])
            if not hindi_description:
                return await message.answer("स्टोरी मिली, लेकिन विवरण का हिंदी अनुवाद उपलब्ध नहीं हुआ। इसलिए अधूरा कार्ड पोस्ट नहीं किया।")
            genre_match = re.search(r"Genre\s+([A-Za-z]+)", visible, flags=re.I)
            episodes_match = re.search(r"([\d,]+)\s+episodes", visible, flags=re.I) or re.search(r"Total Episodes\s+([\d,]+)", visible, flags=re.I)
            status = "Completed" if re.search(r"\bCompleted\b", visible, flags=re.I) else ("Ongoing" if re.search(r"\bOngoing\b", visible, flags=re.I) else "")
            rating_match = re.search(r"Audience Rating\s+([0-9.]+)", visible, flags=re.I)
            genre = genre_match.group(1).strip() if genre_match else "पेज पर उपलब्ध नहीं"
            episodes = episodes_match.group(1) if episodes_match else "पेज पर उपलब्ध नहीं"
            status = status or "पेज पर उपलब्ध नहीं"
            rating = rating_match.group(1) if rating_match else "उपलब्ध नहीं"
            card_caption = (
                f"📚 <b>{escape(actual_title)}</b>\n"
                f"🎭 Genre: <b>{escape(genre)}</b>\n"
                f"🎧 कुल एपिसोड: <b>{escape(episodes)}</b>\n"
                f"📌 स्थिति: <b>{escape(status)}</b>\n"
                f"⭐ रेटिंग: <b>{escape(rating)}</b>\n"
                f"🔎 Pocket FM पर मिला: <a href=\"{escape(pocket_url)}\">स्टोरी पेज</a>"
            )
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="▶️ Play Story", url=play_url)]
            ])
            await bot.edit_message_caption(
                chat_id=source_chat.id, message_id=source_message_id,
                caption=card_caption[:1024], parse_mode="HTML", reply_markup=keyboard
            )
            details = (
                f"📝 <b>{escape(actual_title)} — पूरी कहानी का विवरण</b>\n\n"
                f"{escape(hindi_description)}\n\n"
                f"📖 स्रोत: <a href=\"{escape(pocket_url)}\">Pocket FM</a>"
            )
            await bot.send_message(source_chat.id, details[:3900], parse_mode="HTML")
            await message.answer("✅ वही पुरानी फोटो रखी है। Pocket FM पर नाम से खोजकर मिली जानकारी लगाई और Play Story बटन में तुम्हारा चैनल लिंक रखा है।")
        except Exception as exc:
            await message.answer("कार्ड अपडेट नहीं हुआ। बॉट को चैनल Admin बनाकर Edit Messages और Post Messages की अनुमति दो।\n" + f"कारण: <code>{escape(str(exc)[:160])}</code>")

    @router.message(Command("addstory"))
    async def addstory(message: Message):
        if not await owner_msg(message): return
        title, desc = parse_meta((message.text or "").partition(" ")[2].strip())
        if not title: return await message.answer("उपयोग: /addstory कहानी का नाम | विवरण")
        try:
            await db.execute("INSERT INTO stories(title,description) VALUES(?,?)", (title, desc))
        except Exception:
            old = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
            if old: return await message.answer(f"यह कहानी पहले से है। Story ID: {old['id']}")
            raise
        s = await db.fetchone("SELECT id FROM stories WHERE title=?", (title,))
        await message.answer(f"✅ कहानी जोड़ दी गई। ID: <code>{s['id']}</code>\\nकवर फोटो पर reply करके /setcover {s['id']} लिखें।\\nऑडियो पर reply करके /addepisode {s['id']} 1 एपिसोड का नाम लिखें।")

    @router.message(Command("setcover"))
    async def setcover(message: Message):
        if not await owner_msg(message): return
        p = (message.text or "").split()
        if len(p) != 2 or not p[1].isdigit(): return await message.answer("फोटो पर reply करके /setcover STORY_ID लिखें।")
        if not message.reply_to_message or not message.reply_to_message.photo: return await message.answer("कवर फोटो वाले मैसेज पर reply करें।")
        result = await db.execute("UPDATE stories SET cover_file_id=? WHERE id=? AND active=1", (message.reply_to_message.photo[-1].file_id, int(p[1])))
        await message.answer("✅ कवर फोटो सेव हो गया।" if result else "Story ID नहीं मिली।")

    @router.message(Command("editstory"))
    async def editstory(message: Message):
        if not await owner_msg(message): return
        p = (message.text or "").split(maxsplit=1)
        if len(p) < 2: return await message.answer("उपयोग: /editstory ID नया नाम | विवरण")
        sid, sep, meta = p[1].partition(" ")
        if not sid.isdigit() or not sep: return await message.answer("उपयोग: /editstory ID नया नाम | विवरण")
        title, desc = parse_meta(meta)
        if not title: return await message.answer("नाम खाली नहीं हो सकता।")
        result = await db.execute("UPDATE stories SET title=?,description=? WHERE id=? AND active=1", (title, desc, int(sid)))
        await message.answer("✅ स्टोरी अपडेट हो गई।" if result else "Story ID नहीं मिली।")

    @router.message(Command("addepisode"))
    async def addepisode(message: Message):
        if not await owner_msg(message): return
        if not message.reply_to_message: return await message.answer("ऑडियो/वॉइस/डॉक्यूमेंट पर reply करके /addepisode STORY_ID NUMBER नाम लिखें।")
        media = message.reply_to_message.audio or message.reply_to_message.document or message.reply_to_message.voice
        if not media or not getattr(media, "file_id", None): return await message.answer("Reply की गई पोस्ट में audio, voice या document होना चाहिए।")
        p = (message.text or "").split(maxsplit=3)
        if len(p) < 3 or not p[1].isdigit() or not p[2].isdigit(): return await message.answer("उपयोग: /addepisode STORY_ID NUMBER नाम")
        sid, num = int(p[1]), int(p[2])
        if not await db.fetchone("SELECT id FROM stories WHERE id=? AND active=1", (sid,)): return await message.answer("Story ID नहीं मिली।")
        kind = "voice" if message.reply_to_message.voice else "document" if message.reply_to_message.document else "audio"
        try:
            await db.execute("INSERT INTO story_episodes(story_id,episode_number,title,telegram_file_id,media_type) VALUES(?,?,?,?,?)", (sid,num,p[3] if len(p)>3 else f"Episode {num}",media.file_id,kind))
        except Exception: return await message.answer("यह episode number पहले से मौजूद है।")
        await message.answer(f"✅ भाग {num} सेव हो गया।")

    @router.message(Command("delstory"))
    async def delstory(message: Message):
        if not await owner_msg(message): return
        p=(message.text or "").split()
        if len(p)!=2 or not p[1].isdigit(): return await message.answer("उपयोग: /delstory STORY_ID")
        s=await db.fetchone("SELECT title FROM stories WHERE id=?",(int(p[1]),))
        if not s: return await message.answer("Story ID नहीं मिली।")
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="हाँ, डिलीट करें",callback_data=f"storydelok:{p[1]}"),InlineKeyboardButton(text="रद्द करें",callback_data="storydelno")]])
        await message.answer(f"⚠️ {s['title']} और उसके सभी एपिसोड डिलीट होंगे। पुष्टि करें:",reply_markup=kb)

    @router.message(Command("delep"))
    async def delep(message: Message):
        if not await owner_msg(message): return
        p=(message.text or "").split()
        if len(p)!=3 or not p[1].isdigit() or not p[2].isdigit(): return await message.answer("उपयोग: /delep STORY_ID EPISODE_NUMBER")
        e=await db.fetchone("SELECT id,title FROM story_episodes WHERE story_id=? AND episode_number=?",(int(p[1]),int(p[2])))
        if not e: return await message.answer("एपिसोड नहीं मिला।")
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="हाँ, हटाएँ",callback_data=f"epdelok:{e['id']}"),InlineKeyboardButton(text="रद्द करें",callback_data="storydelno")]])
        await message.answer(f"भाग {p[2]} — {e['title']} हटाएँ?",reply_markup=kb)

    @router.callback_query(F.data == "storydelno")
    async def cancel_delete(q: CallbackQuery):
        await q.answer("रद्द किया गया।")
        if q.message: await q.message.edit_reply_markup(reply_markup=None)

    @router.callback_query(F.data.startswith("storydelok:"))
    async def confirm_story_delete(q: CallbackQuery):
        if not await owner_cb(q): return
        sid=int(q.data.split(":")[1])
        n=await db.execute("DELETE FROM stories WHERE id=?",(sid,))
        await q.answer("स्टोरी डिलीट हो गई।" if n else "स्टोरी नहीं मिली।",show_alert=True)
        if q.message: await q.message.edit_text("🗑 स्टोरी और उसके सभी एपिसोड हटा दिए गए।" if n else "स्टोरी नहीं मिली।")

    @router.callback_query(F.data.startswith("epdelok:"))
    async def confirm_ep_delete(q: CallbackQuery):
        if not await owner_cb(q): return
        eid=int(q.data.split(":")[1])
        n=await db.execute("DELETE FROM story_episodes WHERE id=?",(eid,))
        await q.answer("एपिसोड हटा दिया गया।" if n else "एपिसोड नहीं मिला।",show_alert=True)
        if q.message: await q.message.edit_text("🗑 एपिसोड डिलीट कर दिया गया।" if n else "एपिसोड नहीं मिला।")

    @router.callback_query(F.data.startswith("storydelete:"))
    async def ask_story_delete(q: CallbackQuery):
        if not await owner_cb(q): return
        sid=q.data.split(":")[1]
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="हाँ, डिलीट करें",callback_data=f"storydelok:{sid}"),InlineKeyboardButton(text="रद्द करें",callback_data="storydelno")]])
        await q.answer()
        if q.message: await q.message.answer("पूरी स्टोरी और सभी एपिसोड डिलीट होंगे। पुष्टि करें:",reply_markup=kb)

    @router.callback_query(F.data.startswith("episodedelete:"))
    async def ask_ep_delete(q: CallbackQuery):
        if not await owner_cb(q): return
        eid=q.data.split(":")[1]
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="हाँ, हटाएँ",callback_data=f"epdelok:{eid}"),InlineKeyboardButton(text="रद्द करें",callback_data="storydelno")]])
        await q.answer()
        if q.message: await q.message.answer("क्या यह एपिसोड डिलीट करना है?",reply_markup=kb)

    @router.callback_query(F.data.startswith("storyedit:"))
    async def edit_hint(q: CallbackQuery):
        if not await owner_cb(q): return
        sid=q.data.split(":")[1]
        await q.answer()
        if q.message: await q.message.answer(f"/editstory {sid} नया नाम | विवरण भेजें।")

    @router.callback_query(F.data.startswith("storycover:"))
    async def cover_hint(q: CallbackQuery):
        if not await owner_cb(q): return
        sid=q.data.split(":")[1]
        await q.answer()
        if q.message: await q.message.answer(f"नई फोटो भेजें और उस पर reply करके /setcover {sid} लिखें।")

    @router.message(Command("stories"))
    async def stories(message: Message):
        term=(message.text or "").partition(" ")[2].strip()
        if term: rows=await db.fetchall("SELECT id,title FROM stories WHERE active=1 AND title LIKE ? ORDER BY title LIMIT 20",(f"%{term}%",))
        else: rows=await db.fetchall("SELECT id,title FROM stories WHERE active=1 ORDER BY title LIMIT 20")
        if not rows: return await message.answer("कोई कहानी नहीं मिली।")
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=r["title"][:60],callback_data=f"story:{r['id']}")] for r in rows])
        await message.answer("📚 कहानी चुनें:",reply_markup=kb)

    @router.callback_query(F.data == "storieshome")
    async def stories_home(q: CallbackQuery):
        rows=await db.fetchall("SELECT id,title FROM stories WHERE active=1 ORDER BY title LIMIT 20")
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=r["title"][:60],callback_data=f"story:{r['id']}")] for r in rows])
        if q.message: await q.message.answer("📚 कहानी चुनें:",reply_markup=kb)
        await q.answer()

    @router.callback_query(F.data.startswith("story:"))
    async def story_open(q: CallbackQuery):
        await show_story(q.message,int(q.data.split(":")[1]),q.from_user.id)
        await q.answer()

    @router.callback_query(F.data.startswith("episode:"))
    async def episode_send(q: CallbackQuery, bot: Bot):
        eid=int(q.data.split(":")[1])
        e=await db.fetchone("SELECT s.title AS story_title,e.episode_number,e.title,e.telegram_file_id,e.media_type FROM story_episodes e JOIN stories s ON s.id=e.story_id WHERE e.id=? AND s.active=1",(eid,))
        if not e: return await q.answer("एपिसोड उपलब्ध नहीं है।",show_alert=True)
        caption=f"{e['story_title']} — भाग {e['episode_number']}: {e['title']}"[:1000]
        try:
            if e["media_type"]=="voice": await bot.send_voice(q.from_user.id,e["telegram_file_id"],caption=caption)
            elif e["media_type"]=="document": await bot.send_document(q.from_user.id,e["telegram_file_id"],caption=caption)
            else: await bot.send_audio(q.from_user.id,e["telegram_file_id"],caption=caption,title=e["title"][:64])
        except Exception: return await q.answer("पहले बॉट को निजी चैट में /start भेजें, फिर कोशिश करें।",show_alert=True)
        await q.answer("एपिसोड भेज दिया गया।")

    @router.message(Command("storyhelp"))
    async def storyhelp(message: Message):
        await message.answer("📚 <b>STORY LIBRARY</b>\\n/stories — कहानियाँ और एपिसोड देखें।\\nOwner: /story नाम, लिंक, या नाम | लिंक — स्टोरी जोड़ें/जानकारी लाएँ।\\nOwner: /addstory नाम | विवरण\\nOwner: फोटो पर reply /setcover ID\\nOwner: ऑडियो पर reply /addepisode ID NUMBER नाम\\nOwner: /editstory ID नया नाम | विवरण\\nOwner: /delstory ID — पूरी स्टोरी हटाएँ\\nOwner: /delep ID NUMBER — एक एपिसोड हटाएँ।\\nकेवल वही सामग्री अपलोड करें जिसे साझा करने का अधिकार हो।\\nOwner: चैनल की फोटो+Pocket FM लिंक वाली पोस्ट Forward करके Reply में /storycard — उसी फोटो का caption अपडेट करें।")
    return router

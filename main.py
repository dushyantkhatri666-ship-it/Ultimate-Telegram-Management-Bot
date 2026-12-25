import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, BufferedInputFile
from dotenv import load_dotenv
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, TCON, APIC, COMM
from mutagen.mp4 import MP4, MP4Cover
from mutagen.flac import FLAC, Picture
from mutagen.oggvorbis import OggVorbis
from mutagen.oggopus import OggOpus

load_dotenv()
logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN", "").strip()
MAX_BYTES = 20 * 1024 * 1024
DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
SETTINGS_FILE = DATA_DIR / "settings.json"
COVER_FILE = DATA_DIR / "cover.jpg"
FIXED_TAG = "@Boss_king12"
BATCH_DELAY = 2.5
MAX_BATCH = 30


class CoverFlow(StatesGroup):
    waiting_cover = State()


def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(settings):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings), encoding="utf-8")


def safe_filename(name):
    name = Path(name or "audio.mp3").name
    return name[:120] if name else "audio.mp3"


def embed_tags(audio_bytes, filename, cover_bytes):
    ext = Path(filename).suffix.lower()
    if ext not in {".mp3", ".m4a", ".mp4", ".m4b", ".flac", ".ogg", ".opus"}:
        raise ValueError("Unsupported format. MP3, M4A, FLAC, OGG या OPUS भेजें।")

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        temp_path = Path(tmp.name)
        tmp.write(audio_bytes)

    try:
        audio = MutagenFile(str(temp_path))
        if audio is None:
            raise ValueError("Audio file पढ़ी नहीं जा सकी।")

        if ext == ".mp3":
            try:
                tags = ID3(str(temp_path))
            except ID3NoHeaderError:
                tags = ID3()
            for frame in ("TIT2", "TPE1", "TALB", "TCON", "APIC", "COMM"):
                tags.delall(frame)
            tags.add(TIT2(encoding=3, text=FIXED_TAG))
            tags.add(TPE1(encoding=3, text=FIXED_TAG))
            tags.add(TALB(encoding=3, text=FIXED_TAG))
            tags.add(TCON(encoding=3, text=FIXED_TAG))
            tags.add(COMM(encoding=3, lang="eng", desc="", text=FIXED_TAG))
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))
            tags.save(str(temp_path), v2_version=3)
        elif isinstance(audio, MP4):
            audio["\xa9nam"] = [FIXED_TAG]
            audio["\xa9ART"] = [FIXED_TAG]
            audio["\xa9alb"] = [FIXED_TAG]
            audio["\xa9gen"] = [FIXED_TAG]
            audio["\xa9cmt"] = [FIXED_TAG]
            audio["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]
            audio.save()
        elif isinstance(audio, FLAC):
            for key in ("title", "artist", "album", "genre", "comment"):
                audio[key] = [FIXED_TAG]
            pic = Picture()
            pic.data, pic.type, pic.mime, pic.desc = cover_bytes, 3, "image/jpeg", "Cover"
            pic.width, pic.height, pic.depth = 0, 0, 0
            audio.clear_pictures()
            audio.add_picture(pic)
            audio.save()
        elif isinstance(audio, (OggVorbis, OggOpus)):
            for key in ("title", "artist", "album", "genre", "comment"):
                audio[key] = [FIXED_TAG]
            pic = Picture()
            pic.data, pic.type, pic.mime, pic.desc = cover_bytes, 3, "image/jpeg", "Cover"
            pic.width, pic.height, pic.depth = 0, 0, 0
            import base64
            audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
            audio.save()
        else:
            raise ValueError("यह audio format supported नहीं है।")

        return temp_path.read_bytes()
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


async def start(message: Message, state: FSMContext):
    await state.clear()
    settings = load_settings()
    ready = COVER_FILE.exists() and bool(settings.get("owner_id"))
    if ready:
        await message.answer(
            "🎵 <b>Audio Tag & Cover Bot तैयार है!</b>\n"
            "एक साथ कई audio भेजें। सभी में fixed cover और सभी tags में "
            "<code>@Boss_king12</code> अपने आप लगेंगे।\n\n"
            "Cover बदलने के लिए /setcover भेजें।"
        )
    else:
        await message.answer(
            "🎵 <b>Audio Tag & Cover Bot</b>\n\n"
            "पहली बार /setcover भेजकर अपनी cover photo सेट करें। "
            "उसके बाद एक साथ कई audio भेज सकते हैं।\n"
            "हर audio के Title, Artist, Album, Genre और Comment में "
            "<code>@Boss_king12</code> लगेगा।"
        )


async def setcover(message: Message, state: FSMContext):
    settings = load_settings()
    owner_id = settings.get("owner_id")
    if owner_id and int(owner_id) != message.from_user.id:
        return await message.answer("यह सेटिंग केवल bot owner बदल सकता है।")
    await state.set_state(CoverFlow.waiting_cover)
    await message.answer("अपनी पसंद की cover photo भेजें। यह सभी audio में स्थायी रूप से लगेगी।")


async def receive_cover(message: Message, state: FSMContext, bot: Bot):
    if not message.photo:
        return await message.answer("कृपया photo के रूप में cover image भेजें।")
    settings = load_settings()
    owner_id = settings.get("owner_id")
    if owner_id and int(owner_id) != message.from_user.id:
        await state.clear()
        return await message.answer("यह सेटिंग केवल bot owner बदल सकता है।")
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    data = await bot.download_file(file.file_path)
    cover_bytes = data.read() if hasattr(data, "read") else bytes(data)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COVER_FILE.write_bytes(cover_bytes)
    settings["owner_id"] = message.from_user.id
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Cover photo save हो गई। अब एक साथ कई audio भेजें; हर file में वही cover और fixed tags लगेंगे।")


async def process_batch(bot: Bot, chat_id: int, messages):
    if not COVER_FILE.exists():
        await bot.send_message(chat_id, "पहले /setcover भेजकर cover photo सेट करें।")
        return
    cover = COVER_FILE.read_bytes()
    await bot.send_message(chat_id, f"⏳ {len(messages)} audio मिलीं। अब एक-एक करके process कर रहा हूँ…")
    done = 0
    for message in messages[:MAX_BATCH]:
        media = message.audio or message.document
        if not media:
            continue
        filename = safe_filename(getattr(media, "file_name", None) or "audio.mp3")
        if media.file_size and media.file_size > MAX_BYTES:
            await bot.send_message(chat_id, f"❌ {filename}: 20 MB से बड़ी है, छोड़ दी।")
            continue
        try:
            remote = await bot.get_file(media.file_id)
            stream = await bot.download_file(remote.file_path)
            audio_bytes = stream.read() if hasattr(stream, "read") else bytes(stream)
            result = await asyncio.to_thread(embed_tags, audio_bytes, filename, cover)
            out_name = f"{Path(filename).stem}_tagged{Path(filename).suffix}"
            await bot.send_document(
                chat_id,
                BufferedInputFile(result, filename=out_name),
                caption=f"✅ {out_name}\nTags: {FIXED_TAG}"
            )
            done += 1
        except Exception as exc:
            logging.exception("Failed processing %s", filename)
            await bot.send_message(chat_id, f"❌ {filename}: process नहीं हो सकी ({str(exc)[:250]})")
    extra = max(0, len(messages) - MAX_BATCH)
    summary = f"✅ पूरा हुआ: {done}/{min(len(messages), MAX_BATCH)} audio"
    if extra:
        summary += f"\nबाकी {extra} files इस batch limit से अधिक थीं। 30-30 करके भेजें।"
    await bot.send_message(chat_id, summary)


class BatchCollector:
    def __init__(self, bot):
        self.bot = bot
        self.pending = {}
        self.tasks = {}

    async def add(self, message):
        media = message.audio or message.document
        if not media:
            return
        filename = getattr(media, "file_name", None) or "audio.mp3"
        if not Path(filename).suffix:
            return await message.answer("File extension नहीं मिली। Audio को file के रूप में भेजें।")
        if media.file_size and media.file_size > MAX_BYTES:
            return await message.answer("अधिकतम 20 MB की audio भेजें।")
        key = message.chat.id
        self.pending.setdefault(key, []).append(message)
        old = self.tasks.get(key)
        if old and not old.done():
            old.cancel()
        self.tasks[key] = asyncio.create_task(self._flush_later(key))

    async def _flush_later(self, chat_id):
        try:
            await asyncio.sleep(BATCH_DELAY)
            messages = self.pending.pop(chat_id, [])
            if messages:
                await process_batch(self.bot, chat_id, messages)
        except asyncio.CancelledError:
            return
        finally:
            if self.tasks.get(chat_id) is asyncio.current_task():
                self.tasks.pop(chat_id, None)


async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("ठीक है।")


async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable सेट करें।")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    bot = Bot(TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    collector = BatchCollector(bot)
    dp.message.register(start, CommandStart())
    dp.message.register(cancel, Command("cancel"))
    dp.message.register(setcover, Command("setcover"))
    dp.message.register(receive_cover, CoverFlow.waiting_cover)
    dp.message.register(collector.add, F.audio | F.document)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

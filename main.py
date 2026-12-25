import asyncio
import io
import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, BufferedInputFile
from dotenv import load_dotenv
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, TIT2, TPE1, TALB, TCON, APIC
from mutagen.mp4 import MP4, MP4Cover
from mutagen.flac import FLAC, Picture
from mutagen.oggvorbis import OggVorbis
from mutagen.oggopus import OggOpus
import base64

load_dotenv()
logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN", "").strip()
MAX_BYTES = 20 * 1024 * 1024

class TagFlow(StatesGroup):
    waiting_audio = State()
    waiting_cover = State()
    waiting_details = State()

def clean_name(value: str) -> str:
    value = re.sub(r'[\\\\/:*?"<>|]+', "_", value).strip(" .")
    return (value or "tagged_audio")[:100]

def embed_tags(audio_bytes: bytes, filename: str, cover_bytes: bytes, cover_mime: str,
               title: str, artist: str, album: str, genre: str):
    ext = Path(filename).suffix.lower()
    stream = io.BytesIO(audio_bytes)
    audio = MutagenFile(stream)
    if audio is None:
        raise ValueError("यह audio format supported नहीं है। MP3, M4A, FLAC या OGG भेजें।")

    if ext == ".mp3" or audio.mime and "mpeg" in audio.mime[0]:
        stream.seek(0)
        tags = ID3(fileobj=stream) if audio.tags else ID3()
        tags.delall("TIT2"); tags.delall("TPE1"); tags.delall("TALB"); tags.delall("TCON"); tags.delall("APIC")
        tags.add(TIT2(encoding=3, text=title))
        if artist: tags.add(TPE1(encoding=3, text=artist))
        if album: tags.add(TALB(encoding=3, text=album))
        if genre: tags.add(TCON(encoding=3, text=genre))
        tags.add(APIC(encoding=3, mime=cover_mime, type=3, desc="Cover", data=cover_bytes))
        out = io.BytesIO()
        out.write(audio_bytes)
        out.seek(0)
        tags.save(out, v2_version=3)
        result = out.getvalue()
    elif ext in (".m4a", ".mp4", ".m4b") or audio.__class__.__name__ == "MP4":
        mp4 = MP4(stream)
        mp4["\xa9nam"] = [title]
        if artist: mp4["\xa9ART"] = [artist]
        if album: mp4["\xa9alb"] = [album]
        if genre: mp4["\xa9gen"] = [genre]
        imageformat = MP4Cover.FORMAT_PNG if cover_mime == "image/png" else MP4Cover.FORMAT_JPEG
        mp4["covr"] = [MP4Cover(cover_bytes, imageformat=imageformat)]
        out = io.BytesIO(); mp4.save(out); result = out.getvalue()
    elif ext == ".flac" or audio.__class__.__name__ == "FLAC":
        flac = FLAC(stream)
        flac["title"] = [title]
        if artist: flac["artist"] = [artist]
        if album: flac["album"] = [album]
        if genre: flac["genre"] = [genre]
        pic = Picture(); pic.data = cover_bytes; pic.type = 3; pic.mime = cover_mime
        pic.desc = "Cover"
        pic.width = 0; pic.height = 0; pic.depth = 0
        flac.clear_pictures(); flac.add_picture(pic)
        out = io.BytesIO(); flac.save(out); result = out.getvalue()
    elif ext in (".ogg", ".opus") or isinstance(audio, (OggVorbis, OggOpus)):
        ogg = audio
        ogg["title"] = title
        if artist: ogg["artist"] = artist
        if album: ogg["album"] = album
        if genre: ogg["genre"] = genre
        pic = Picture(); pic.data = cover_bytes; pic.type = 3; pic.mime = cover_mime
        pic.desc = "Cover"
        encoded = base64.b64encode(pic.write()).decode("ascii")
        ogg["metadata_block_picture"] = [encoded]
        out = io.BytesIO(); ogg.save(out); result = out.getvalue()
    else:
        raise ValueError("अभी MP3, M4A, FLAC, OGG और OPUS formats supported हैं।")
    return result

async def start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(TagFlow.waiting_audio)
    await message.answer(
        "🎵 <b>Audio Tag & Cover Bot</b>\n\n"
        "अपनी MP3 / M4A / FLAC / OGG / OPUS audio file भेजें।\n"
        "फिर cover photo और Title | Artist | Album | Genre भरें।\n"
        "बॉट फोटो और tags को audio file के अंदर embed करके नई file देगा।\n\n"
        "/cancel — प्रक्रिया रोकें"
    )

async def receive_audio(message: Message, state: FSMContext, bot: Bot):
    media = message.audio or message.document
    if not media:
        return await message.answer("कृपया audio file को Audio या File के रूप में भेजें।")
    name = getattr(media, "file_name", None) or (message.audio.file_name if message.audio else None) or "audio.mp3"
    if not Path(name).suffix:
        return await message.answer("File extension नहीं मिली। MP3, M4A, FLAC या OGG file भेजें।")
    if media.file_size and media.file_size > MAX_BYTES:
        return await message.answer("अभी अधिकतम 20 MB की audio file भेजें।")
    file = await bot.get_file(media.file_id)
    data = io.BytesIO()
    await bot.download_file(file.file_path, destination=data)
    audio_bytes = data.getvalue()
    await state.update_data(audio=audio_bytes, filename=name)
    await state.set_state(TagFlow.waiting_cover)
    await message.answer("✅ Audio मिल गई। अब वह photo भेजें जिसे audio का embedded thumbnail/cover बनाना है।")

async def receive_cover(message: Message, state: FSMContext, bot: Bot):
    if not message.photo:
        return await message.answer("कृपया cover photo भेजें।")
    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    data = io.BytesIO()
    await bot.download_file(file.file_path, destination=data)
    cover = data.getvalue()
    mime = "image/jpeg"
    if len(cover) > 8 * 1024 * 1024:
        return await message.answer("Photo 8 MB से छोटी भेजें।")
    await state.update_data(cover=cover, cover_mime=mime)
    await state.set_state(TagFlow.waiting_details)
    await message.answer(
        "अब tags एक ही message में भेजें, इस format में:\n"
        "<code>Title | Artist | Album | Genre</code>\n\n"
        "उदाहरण: <code>My Song | Singer Name | Album 1 | Romantic</code>\n"
        "जो जानकारी नहीं है उसे खाली छोड़ सकते हैं।"
    )

async def receive_details(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw:
        return await message.answer("Tags text में भेजें: Title | Artist | Album | Genre")
    parts = [p.strip() for p in raw.split("|", 3)]
    if len(parts) > 4: parts = parts[:4]
    parts += [""] * (4-len(parts))
    title, artist, album, genre = parts
    if not title:
        return await message.answer("Title जरूरी है। फिर से भेजें: Title | Artist | Album | Genre")
    data = await state.get_data()
    status = await message.answer("⏳ Audio में tags और cover embed हो रहे हैं…")
    try:
        result = await asyncio.to_thread(
            embed_tags, data["audio"], data["filename"], data["cover"],
            data["cover_mime"], title, artist, album, genre
        )
        output_name = clean_name(Path(data["filename"]).stem + "_tagged" + Path(data["filename"]).suffix)
        await message.answer_document(
            BufferedInputFile(result, filename=output_name),
            caption="✅ <b>तैयार!</b> Tags और cover photo audio file के अंदर embed हैं।"
        )
        await status.delete()
        await state.clear()
        await message.answer("दूसरी audio के लिए /start दबाएँ।")
    except Exception as exc:
        logging.exception("Tagging failed")
        await status.edit_text("❌ Audio process नहीं हो सकी: " + str(exc)[:700] + "\n/start से दोबारा कोशिश करें।")
        await state.clear()

async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("प्रक्रिया रद्द कर दी गई। नई audio के लिए /start दबाएँ।")

async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable सेट करें।")
    bot = Bot(TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.register(start, CommandStart())
    dp.message.register(cancel, Command("cancel"))
    dp.message.register(receive_audio, TagFlow.waiting_audio, F.audio | F.document)
    dp.message.register(receive_cover, TagFlow.waiting_cover)
    dp.message.register(receive_details, TagFlow.waiting_details, F.text)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

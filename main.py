import io
import json
import logging
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import telebot
from telebot import apihelper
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
DATA_DIR = Path(os.getenv("DATA_DIR", str(Path.home() / "audio-tag-bot" / "data")))
SETTINGS_FILE = DATA_DIR / "settings.json"
COVER_FILE = DATA_DIR / "cover.jpg"
FIXED_TAG = "@Boss_king12"
BATCH_DELAY = 2.5
MAX_BATCH = 30

if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable सेट करें।")

apihelper.CONNECT_TIMEOUT = 60
apihelper.READ_TIMEOUT = 180
apihelper.RETRY_ON_ERROR = True
apihelper.RETRY_TIMEOUT = 3

bot = telebot.TeleBot(TOKEN)
lock = threading.Lock()
pending = {}
timers = {}
waiting_cover = set()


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
            import base64
            for key in ("title", "artist", "album", "genre", "comment"):
                audio[key] = [FIXED_TAG]
            pic = Picture()
            pic.data, pic.type, pic.mime, pic.desc = cover_bytes, 3, "image/jpeg", "Cover"
            pic.width, pic.height, pic.depth = 0, 0, 0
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



def convert_to_mp3(audio_bytes, filename):
    """Convert non-MP3 input to MP3; keep existing MP3 audio unchanged."""
    if Path(filename).suffix.lower() == ".mp3":
        return audio_bytes
    input_path = None
    output_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix.lower(), delete=False) as src:
            input_path = Path(src.name)
            src.write(audio_bytes)
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as dst:
            output_path = Path(dst.name)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(input_path), "-vn", "-codec:a", "libmp3lame", "-q:a", "2", str(output_path)],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600
        )
        return output_path.read_bytes()
    except FileNotFoundError:
        raise RuntimeError("MP3 conversion के लिए FFmpeg install करें: pkg install ffmpeg")
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="ignore")[-300:]
        raise RuntimeError("MP3 conversion failed: " + detail)
    finally:
        for path in (input_path, output_path):
            if path:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def process_batch(chat_id, messages):
    if not COVER_FILE.exists():
        bot.send_message(chat_id, "पहले /setcover भेजकर cover photo सेट करें।")
        return
    cover = COVER_FILE.read_bytes()
    batch = messages[:MAX_BATCH]
    bot.send_message(chat_id, f"⏳ {len(batch)} audio मिलीं। एक-एक करके process कर रहा हूँ…")
    done = 0
    for message in batch:
        media = message.audio or message.document
        if not media:
            continue
        filename = safe_filename(getattr(media, "file_name", None) or "audio.mp3")
        if media.file_size and media.file_size > MAX_BYTES:
            bot.send_message(chat_id, f"❌ {filename}: 20 MB से बड़ी है, छोड़ दी।")
            continue
        try:
            remote = bot.get_file(media.file_id)
            audio_bytes = None
            last_error = None
            for attempt in range(3):
                try:
                    audio_bytes = bot.download_file(remote.file_path)
                    break
                except Exception as download_error:
                    last_error = download_error
                    logging.warning("Download attempt %s/3 failed for %s: %s", attempt + 1, filename, download_error)
                    if attempt < 2:
                        time.sleep(3 * (attempt + 1))
            if audio_bytes is None:
                raise last_error or RuntimeError("Audio download failed")
            if not audio_bytes:
                raise RuntimeError("Telegram से डाउनलोड हुई audio खाली है। दोबारा भेजें।")
            mp3_bytes = convert_to_mp3(audio_bytes, filename)
            if not mp3_bytes:
                raise RuntimeError("MP3 conversion ने खाली फाइल बनाई।")
            result = embed_tags(mp3_bytes, f"{Path(filename).stem}.mp3", cover)
            if not result:
                raise RuntimeError("Tagged MP3 खाली बनी है।")
            out_name = f"{Path(filename).stem}_tagged.mp3"
            output_file = io.BytesIO(result)
            output_file.name = out_name
            output_file.seek(0)
            bot.send_document(chat_id, output_file, caption=f"✅ {out_name}\nTags: {FIXED_TAG}")
            done += 1
        except Exception as exc:
            logging.exception("Failed processing %s", filename)
            bot.send_message(chat_id, f"❌ {filename}: process नहीं हो सकी ({str(exc)[:200]})")
    extra = max(0, len(messages) - MAX_BATCH)
    summary = f"✅ पूरा हुआ: {done}/{len(batch)} audio"
    if extra:
        summary += f"\nबाकी {extra} files limit से अधिक थीं। 30-30 करके भेजें।"
    bot.send_message(chat_id, summary)


def flush_batch(chat_id):
    with lock:
        messages = pending.pop(chat_id, [])
        timers.pop(chat_id, None)
    if messages:
        process_batch(chat_id, messages)


@bot.message_handler(commands=["start"])
def start(message):
    if COVER_FILE.exists() and load_settings().get("owner_id"):
        bot.reply_to(message, "🎵 Audio Tag & Cover Bot तैयार है!\nएक साथ कई audio भेजें। सभी में वही cover और सभी tags में @Boss_king12 लगेगा।\nCover बदलने के लिए /setcover भेजें।")
    else:
        bot.reply_to(message, "🎵 Audio Tag & Cover Bot\nपहली बार /setcover भेजकर cover photo सेट करें। फिर एक साथ audio भेजें।")


@bot.message_handler(commands=["setcover"])
def setcover(message):
    settings = load_settings()
    owner_id = settings.get("owner_id")
    if owner_id and int(owner_id) != message.from_user.id:
        bot.reply_to(message, "यह सेटिंग केवल bot owner बदल सकता है।")
        return
    with lock:
        waiting_cover.add(message.from_user.id)
    bot.reply_to(message, "अपनी cover photo भेजें। यही फोटो सभी audio में लगेगी।")


@bot.message_handler(content_types=["photo"])
def receive_photo(message):
    with lock:
        waiting = message.from_user.id in waiting_cover
    if not waiting:
        return
    settings = load_settings()
    owner_id = settings.get("owner_id")
    if owner_id and int(owner_id) != message.from_user.id:
        return
    try:
        photo = message.photo[-1]
        remote = bot.get_file(photo.file_id)
        cover_bytes = bot.download_file(remote.file_path)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        COVER_FILE.write_bytes(cover_bytes)
        settings["owner_id"] = message.from_user.id
        save_settings(settings)
        with lock:
            waiting_cover.discard(message.from_user.id)
        bot.reply_to(message, "✅ Cover photo save हो गई। अब audio भेजें।")
    except Exception as exc:
        logging.exception("Cover save failed")
        bot.reply_to(message, f"Cover save नहीं हुई: {str(exc)[:200]}")


@bot.message_handler(content_types=["audio", "document"])
def receive_audio(message):
    media = message.audio or message.document
    filename = getattr(media, "file_name", None) or "audio.mp3"
    if not Path(filename).suffix:
        bot.reply_to(message, "Audio को original file के रूप में भेजें ताकि उसका extension मिले।")
        return
    if media.file_size and media.file_size > MAX_BYTES:
        bot.reply_to(message, "अधिकतम 20 MB की audio भेजें।")
        return
    chat_id = message.chat.id
    with lock:
        pending.setdefault(chat_id, []).append(message)
        old_timer = timers.get(chat_id)
        if old_timer:
            old_timer.cancel()
        timer = threading.Timer(BATCH_DELAY, flush_batch, args=(chat_id,))
        timer.daemon = True
        timers[chat_id] = timer
        timer.start()


if __name__ == "__main__":
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.info("Audio Tag & Cover Bot is starting (network timeouts: connect=60s, read=180s, retries enabled)")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)

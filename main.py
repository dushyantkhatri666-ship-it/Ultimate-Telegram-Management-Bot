import io
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import telebot
from telebot import apihelper
from dotenv import load_dotenv
from mutagen import File as MutagenFile
from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, TCON, TCOM, APIC, COMM
from mutagen.mp4 import MP4, MP4Cover
from mutagen.mp3 import MP3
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
BATCH_DELAY = 2.0
DB_FILE = DATA_DIR / "audio_history.sqlite3"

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


def db_connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audio_history (
            chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'received',
            received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (chat_id, message_id)
        )
    """)
    return conn


def record_received(message, filename):
    with db_connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO audio_history (chat_id, message_id, filename, status) VALUES (?, ?, ?, 'received')",
            (message.chat.id, message.message_id, filename),
        )


def update_audio_status(message, status):
    media = message.audio or message.document
    filename = (safe_filename(getattr(media, "file_name", None)) or "unknown") if media else "unknown"
    with db_connect() as conn:
        conn.execute(
            """INSERT INTO audio_history (chat_id, message_id, filename, status)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(chat_id, message_id) DO UPDATE SET
               status=excluded.status, updated_at=CURRENT_TIMESTAMP""",
            (message.chat.id, message.message_id, filename, status),
        )


def get_audio_totals(chat_id):
    with db_connect() as conn:
        row = conn.execute(
            """SELECT COUNT(*),
                      SUM(CASE WHEN status='done' THEN 1 ELSE 0 END),
                      SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END),
                      SUM(CASE WHEN status='received' THEN 1 ELSE 0 END)
               FROM audio_history WHERE chat_id=?""",
            (chat_id,),
        ).fetchone()
    return tuple(int(value or 0) for value in row)


def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(settings):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings), encoding="utf-8")


def safe_filename(name):
    name = Path(name or "").name
    return name[:120] if name else ""


def get_media_filename(media):
    # Telegram audio messages may omit file_name; infer from MIME type.
    name = safe_filename(getattr(media, "file_name", None))
    if name and Path(name).suffix:
        return name
    mime = (getattr(media, "mime_type", None) or "").lower().split(";")[0].strip()
    mime_extensions = {
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/mp4": ".m4a",
        "audio/x-m4a": ".m4a",
        "audio/flac": ".flac",
        "audio/x-flac": ".flac",
        "audio/ogg": ".ogg",
        "application/ogg": ".ogg",
        "audio/opus": ".opus",
        "audio/aac": ".aac",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
    }
    ext = mime_extensions.get(mime)
    if ext:
        return f"audio{ext}"
    raise ValueError(
        f"Telegram ने original filename/format नहीं दिया (MIME: {mime or 'unknown'}). "
        "इसे Telegram में Document/File के रूप में भेजें।"
    )


def embed_tags(audio_bytes, filename, cover_bytes):
    ext = Path(filename).suffix.lower()
    if ext not in {".mp3", ".m4a", ".mp4", ".m4b", ".flac", ".ogg", ".opus", ".aac", ".wav", ".wma"}:
        raise ValueError("Unsupported audio format. MP3, M4A, FLAC, OGG, OPUS, AAC या WAV भेजें।")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg install नहीं है। Termux में: pkg install ffmpeg")

    with tempfile.TemporaryDirectory(prefix="audio_mp3_") as workdir:
        input_path = Path(workdir) / f"input{ext}"
        output_path = Path(workdir) / "converted.mp3"
        input_path.write_bytes(audio_bytes)
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(input_path), "-map", "0:a:0", "-vn",
            "-map_metadata", "-1", "-codec:a", "libmp3lame",
            "-q:a", "2", str(output_path),
        ]
        converted = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if converted.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
            detail = (converted.stderr or "FFmpeg conversion failed").strip()[-300:]
            raise RuntimeError(f"MP3 conversion failed: {detail}")

        tags = ID3()
        tags.add(TIT2(encoding=3, text=FIXED_TAG))
        tags.add(TPE1(encoding=3, text=FIXED_TAG))
        tags.add(TALB(encoding=3, text=FIXED_TAG))
        tags.add(TCON(encoding=3, text=FIXED_TAG))
        tags.add(TCOM(encoding=3, text=FIXED_TAG))
        tags.add(COMM(encoding=3, lang="eng", desc="", text=FIXED_TAG))
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))
        tags.save(str(output_path), v2_version=3)
        return output_path.read_bytes(), ".mp3"




def process_batch(chat_id, messages):
    if not COVER_FILE.exists():
        bot.send_message(chat_id, "पहले /setcover भेजकर cover photo सेट करें।")
        return
    cover = COVER_FILE.read_bytes()
    batch = list(messages)
    total = len(batch)
    bot.send_message(chat_id, f"⏳ कुल {total} audio मिलीं। सभी को क्रम से process कर रहा हूँ…")
    done = 0
    failed = 0
    for index, message in enumerate(batch, start=1):
        media = message.audio or message.document
        if not media:
            continue
        try:
            filename = get_media_filename(media)
        except Exception as name_error:
            failed += 1
            update_audio_status(message, "failed")
            bot.send_message(chat_id, f"❌ फ़ाइल का original format पता नहीं चला: {name_error}")
            continue
        if media.file_size and media.file_size > MAX_BYTES:
            failed += 1
            update_audio_status(message, "failed")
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
            result, actual_ext = embed_tags(audio_bytes, filename, cover)
            if not result:
                raise RuntimeError("Tagged audio खाली बनी है।")
            out_name = f"{Path(filename).stem}_tagged{actual_ext}"
            # Send as Telegram music/audio (not as a document). Keep the
            # intended filename on disk so Telegram receives a proper MP3 name.
            with tempfile.TemporaryDirectory(prefix="audio_send_") as send_dir:
                send_path = Path(send_dir) / out_name
                thumb_path = Path(send_dir) / "cover_thumb.jpg"
                send_path.write_bytes(result)
                if send_path.stat().st_size <= 0:
                    raise RuntimeError("MP3 output file is empty before Telegram upload.")

                # Telegram's player thumbnail is separate from the MP3's
                # embedded ID3 cover. Build a small JPEG from the user's
                # saved cover and send it explicitly.
                ffmpeg = shutil.which("ffmpeg")
                thumb_cmd = [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(COVER_FILE), "-vf",
                    "scale=320:320:force_original_aspect_ratio=decrease",
                    "-frames:v", "1", "-q:v", "7", str(thumb_path),
                ]
                thumb_result = subprocess.run(
                    thumb_cmd, capture_output=True, text=True, timeout=60
                )
                if (thumb_result.returncode != 0 or not thumb_path.exists()
                        or thumb_path.stat().st_size == 0
                        or thumb_path.stat().st_size > 200 * 1024):
                    detail = (thumb_result.stderr or "Thumbnail बनाने में समस्या").strip()[-200:]
                    raise RuntimeError(f"Cover thumbnail तैयार नहीं हुई: {detail}")

                # Read duration from the finished MP3, not the original
                # container, and pass it explicitly to Telegram.
                duration_seconds = max(1, int(round(MP3(str(send_path)).info.length)))
                with send_path.open("rb") as output_file, thumb_path.open("rb") as thumb_file:
                    bot.send_audio(
                        chat_id,
                        output_file,
                        caption=f"✅ {out_name}\nTag: {FIXED_TAG}",
                        duration=duration_seconds,
                        title=FIXED_TAG,
                        performer=FIXED_TAG,
                        thumbnail=thumb_file,
                    )
            done += 1
            update_audio_status(message, "done")
        except Exception as exc:
            failed += 1
            update_audio_status(message, "failed")
            logging.exception("Failed processing %s", filename)
            bot.send_message(chat_id, f"❌ {filename}: process नहीं हो सकी ({str(exc)[:200]})")
        if index % 5 == 0 or index == total:
            bot.send_message(chat_id, f"📊 इस बैच की प्रगति: {index}/{total} | सफल: {done} | असफल: {failed}")
    received_all, total_done, total_failed, queued = get_audio_totals(chat_id)
    summary = (
        f"✅ बैच पूरा हुआ: {total}/{total} audio\n"
        f"इस बैच में सफल: {done}\nइस बैच में असफल: {failed}\n"
        f"📚 अब तक का रिकॉर्ड: प्राप्त {received_all} | सफल {total_done} | असफल {total_failed} | बाकी {queued}"
    )
    bot.send_message(chat_id, summary)


def flush_batch(chat_id):
    with lock:
        messages = pending.pop(chat_id, [])
        timers.pop(chat_id, None)
    if messages:
        process_batch(chat_id, messages)


@bot.message_handler(commands=["start"])
def start(message):
    # Clear any old persistent reply keyboard left by an earlier bot version.
    remove_keyboard = telebot.types.ReplyKeyboardRemove(remove_keyboard=True)
    if COVER_FILE.exists() and load_settings().get("owner_id"):
        bot.reply_to(
            message,
            "🎵 Audio Tag & Cover Bot तैयार है!\nकोई भी supported audio भेजें; output हमेशा MP3 मिलेगा।\nCover बदलने के लिए /setcover भेजें।",
            reply_markup=remove_keyboard,
        )
    else:
        bot.reply_to(
            message,
            "🎵 Audio Tag & Cover Bot\nपहली बार /setcover भेजकर cover photo सेट करें। फिर audio फ़ाइल भेजें।",
            reply_markup=remove_keyboard,
        )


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
    try:
        filename = get_media_filename(media)
    except Exception as name_error:
        bot.reply_to(message, f"❌ Original format नहीं मिला: {name_error}")
        return
    if not Path(filename).suffix:
        bot.reply_to(message, "Audio को original file के रूप में भेजें ताकि उसका extension मिले।")
        return
    if media.file_size and media.file_size > MAX_BYTES:
        bot.reply_to(message, "अधिकतम 20 MB की audio भेजें।")
        return
    chat_id = message.chat.id
    record_received(message, filename)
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

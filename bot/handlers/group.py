from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, ChatMemberUpdated, ChatJoinRequest, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ChatPermissions, BufferedInputFile
from bot.db import Database
from bot.services.moderation import ModerationService
from bot.i18n import tr
from collections import defaultdict, deque
import time

def build_group_router(db: Database, moderation: ModerationService) -> Router:
    router = Router(name="group")
    captcha_answers: dict[tuple[int,int], int] = {}
    join_events: dict[int, deque[float]] = defaultdict(deque)

    def main_menu():
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🛡️ Moderation", callback_data="menu:moderation"),
             InlineKeyboardButton(text="🔐 Protection", callback_data="menu:protection")],
            [InlineKeyboardButton(text="⚙️ Automation", callback_data="menu:automation"),
             InlineKeyboardButton(text="👋 Community", callback_data="menu:community")],
            [InlineKeyboardButton(text="📊 Reports & Stats", callback_data="menu:reports"),
             InlineKeyboardButton(text="📚 Story Library", callback_data="menu:stories")],
            [InlineKeyboardButton(text="👑 Owner Tools", callback_data="menu:owner")]
        ])

    MENU_PAGES = {
        "moderation": ("🛡️ <b>MODERATION CENTER</b>", "Manage members with clear, audited actions.\n\n• Reply to a member: /warn [reason]\n• Reply: /mute [minutes], /unmute, /ban, /kick\n• Reply: /tempban [minutes], /resetwarnings\n• /unban USER_ID\n• /blacklist USER_ID [reason]\n• /unblacklist USER_ID\n• /warnings — check your warnings\n• /purge — reply to the first message to delete"),
        "protection": ("🔐 <b>GROUP PROTECTION</b>", "Control spam, links and risky content.\n\n• /locklinks on|off\n• /antiflood on|off\n• /antiraid on|off\n• /captcha on|off\n• /addword WORD and /delword WORD\n• /lockmedia on|off\n• /lockstickers on|off\n• /lockforwards on|off\n• /antiduplicate on|off\n\nNote: anti-scam checks use basic URL heuristics, not a live threat-intelligence feed."),
        "automation": ("⚙️ <b>AUTOMATION STUDIO</b>", "Automate routine group tasks.\n\n• /filter WORD REPLY — save a keyword response\n• /stop WORD — remove a filter\n• /autoreply WORD REPLY — save an auto reply\n• /delreply WORD — remove an auto reply\n• /setforward DESTINATION_CHAT_ID\n• /removeforward DESTINATION_CHAT_ID\n• /schedule ISO8601_WITH_TIMEZONE MESSAGE\n\nThe bot must be able to post in the destination chat."),
        "community": ("👋 <b>WELCOME & COMMUNITY</b>", "Set up the group experience.\n\n• /setwelcome TEXT — use {name} for the member name\n• /setrules TEXT — save group rules\n• /rules — show current rules\n• /setlang hi or /setlang en\n• /joinrequests auto or /joinrequests manual\n• /id — show chat and user IDs"),
        "reports": ("📊 <b>REPORTS & ANALYTICS</b>", "Review member activity and moderator work.\n\n• /report DETAILS — submit a report\n• /appeal DETAILS — submit an appeal\n• /reports — moderator report inbox\n• /resolve REPORT_ID — close a report\n• /stats — group activity summary\n• /exportstats — download CSV activity\n• /note — reply to a member with /note TEXT\n• /notes USER_ID — view saved notes\n• /pin or /unpin — reply to a message"),
        "stories": ("📚 <b>STORY LIBRARY</b>", "Browse audio and episodes that the owner is authorized to share.\n\n• /stories — browse available stories\n• /stories KEYWORD — search titles\n• /storyhelp — full library instructions\n\nStart the bot in a private chat before requesting an episode."),
        "owner": ("👑 <b>OWNER CONTROL ROOM</b>", "Owner-only maintenance tools.\n\n• /botstatus — database and group status\n• /backup — create a database backup\n• /broadcast MESSAGE — send to connected groups\n• /addstory TITLE | DESCRIPTION — create a story\n• /setcover ID — reply to a photo to set cover\n• /addepisode ID NUMBER TITLE — add audio episode\n• /editstory ID TITLE | DESCRIPTION — edit story\n• /delstory ID — delete story and episodes\n• /delep ID NUMBER — delete one episode\n\nOwner commands require your numeric Telegram ID in OWNER_IDS.")
    }

    @router.message(Command("start", "help"))
    async def help_cmd(message: Message):
        await message.answer(
            "✨ <b>ULTIMATE TELEGRAM MANAGER</b>\n"
            "<i>Your all-in-one group command center.</i>\n\n"
            "Choose a control panel below to explore commands and manage your community.\n\n"
            "🟢 <b>Quick start</b>  Add me to your group, promote me with the permissions you need, then open a panel.",
            reply_markup=main_menu()
        )

    @router.callback_query(F.data.startswith("menu:"))
    async def menu_navigation(query: CallbackQuery):
        page = query.data.split(":", 1)[1]
        if page == "home":
            text = "✨ <b>ULTIMATE TELEGRAM MANAGER</b>\n<i>Your all-in-one group command center.</i>\n\nChoose a control panel below."
            markup = main_menu()
        elif page in MENU_PAGES:
            heading, body = MENU_PAGES[page]
            text = heading + "\n\n" + body
            markup = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="⬅️ Main menu", callback_data="menu:home")]
            ])
        else:
            return await query.answer("This menu is unavailable.", show_alert=True)
        if query.message:
            await query.message.edit_text(text, reply_markup=markup)
        await query.answer()

    @router.message(Command("id"))
    async def id_cmd(message: Message):
        await message.answer(f"Chat ID: {message.chat.id}\\nUser ID: {message.from_user.id if message.from_user else 'unknown'}")

    @router.message(Command("stats"))
    async def stats_cmd(message: Message):
        row = await db.fetchone("SELECT COUNT(*) AS n FROM member_activity WHERE chat_id=?", (message.chat.id,))
        warns = await db.fetchone("SELECT COUNT(*) AS n FROM warnings WHERE chat_id=?", (message.chat.id,))
        await message.answer(f"Tracked members: {row['n']}\\nWarnings: {warns['n']}")

    @router.message(Command("report"))
    async def report_cmd(message: Message):
        reason = (message.text or "").partition(" ")[2].strip() or "No details"
        await db.execute("INSERT INTO reports(chat_id,reporter_id,message) VALUES(?,?,?)",
                         (message.chat.id, message.from_user.id, reason))
        await message.answer("Report sent to moderators.")

    @router.message(Command("setwelcome"))
    async def setwelcome(message: Message, bot: Bot):
        if not await moderation.is_admin(bot, message.chat.id, message.from_user.id): return
        await db.setting(message.chat.id)
        value = (message.text or "").partition(" ")[2].strip()
        await db.execute("UPDATE chat_settings SET welcome=? WHERE chat_id=?", (value, message.chat.id))
        await message.answer("Welcome message updated.")

    @router.message(Command("setrules"))
    async def setrules(message: Message, bot: Bot):
        if not await moderation.is_admin(bot, message.chat.id, message.from_user.id): return
        await db.setting(message.chat.id)
        value = (message.text or "").partition(" ")[2].strip()
        await db.execute("UPDATE chat_settings SET rules=? WHERE chat_id=?", (value, message.chat.id))
        await message.answer("Rules updated.")

    @router.message(Command("locklinks"))
    async def locklinks(message: Message, bot: Bot):
        if not await moderation.is_admin(bot, message.chat.id, message.from_user.id): return
        await db.setting(message.chat.id)
        value = (message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on","off"}: return await message.answer("Usage: /locklinks on|off")
        await db.execute("UPDATE chat_settings SET links_enabled=? WHERE chat_id=?", (int(value=="on"),message.chat.id))
        await message.answer(f"Link filter: {value}")

    @router.message(Command("antiflood"))
    async def antiflood(message: Message, bot: Bot):
        if not await moderation.is_admin(bot, message.chat.id, message.from_user.id): return
        await db.setting(message.chat.id)
        value = (message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on","off"}: return await message.answer("Usage: /antiflood on|off")
        await db.execute("UPDATE chat_settings SET antiflood_enabled=? WHERE chat_id=?", (int(value=="on"),message.chat.id))
        await message.answer(f"Anti-flood: {value}")

    async def target_from_reply(message: Message):
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.answer("Reply to the target user's message to use this command.")
            return None
        return message.reply_to_message.from_user

    @router.message(Command("warn"))
    async def warn_cmd(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        target = await target_from_reply(message)
        if not target: return
        reason = (message.text or "").partition(" ")[2].strip() or "No reason provided"
        count = await moderation.warn(message.chat.id,target.id,message.from_user.id,reason)
        await db.log(message.chat.id,message.from_user.id,"warn",target.id,reason)
        await message.answer(f"{target.full_name} warned ({count}/3).")
        if count >= 3:
            try: await bot.ban_chat_member(message.chat.id,target.id)
            except Exception: pass

    @router.message(Command("warnings"))
    async def warnings_cmd(message: Message):
        target_id = message.reply_to_message.from_user.id if message.reply_to_message and message.reply_to_message.from_user else message.from_user.id
        row = await db.fetchone("SELECT COUNT(*) AS n FROM warnings WHERE chat_id=? AND user_id=?", (message.chat.id,target_id))
        await message.answer(f"Warnings: {row['n']}")

    @router.message(Command("ban", "kick", "mute", "unmute"))
    async def punish_cmd(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        target = await target_from_reply(message)
        if not target: return
        cmd = (message.text or "").split()[0].split("@")[0].lstrip("/")
        try:
            if cmd == "ban": await bot.ban_chat_member(message.chat.id,target.id)
            elif cmd == "kick":
                await bot.ban_chat_member(message.chat.id,target.id)
                await bot.unban_chat_member(message.chat.id,target.id)
            elif cmd == "mute":
                from datetime import datetime, timedelta, timezone
                from aiogram.types import ChatPermissions
                args=(message.text or "").split()
                minutes=max(1,min(int(args[1]) if len(args)>1 else 10,10080))
                until=datetime.now(timezone.utc)+timedelta(minutes=minutes)
                await bot.restrict_chat_member(message.chat.id,target.id,permissions=ChatPermissions(can_send_messages=False),until_date=until)
            else:
                from aiogram.types import ChatPermissions
                await bot.restrict_chat_member(message.chat.id,target.id,permissions=ChatPermissions(can_send_messages=True,can_send_audios=True,can_send_documents=True,can_send_photos=True,can_send_videos=True,can_send_video_notes=True,can_send_voice_notes=True,can_send_polls=True,can_send_other_messages=True,can_add_web_page_previews=True))
            await db.log(message.chat.id,message.from_user.id,cmd,target.id)
            await message.answer(f"{cmd.title()} applied to {target.full_name}.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")

    @router.message(F.new_chat_members)
    async def welcome(message: Message, bot: Bot):
        import secrets
        row = await db.setting(message.chat.id)
        for member in message.new_chat_members:
            raid_triggered = False
            if row["antiraid_enabled"]:
                queue = join_events[message.chat.id]
                now = time.monotonic()
                while queue and now - queue[0] > 30:
                    queue.popleft()
                queue.append(now)
                raid_triggered = len(queue) >= 8
                if raid_triggered:
                    await message.answer("Anti-raid alert: rapid joins detected. New members must verify.")
            if row["captcha_enabled"] or raid_triggered:
                first, second = secrets.randbelow(8)+1, secrets.randbelow(8)+1
                answer = first + second
                captcha_answers[(message.chat.id,member.id)] = answer
                try:
                    await bot.restrict_chat_member(message.chat.id,member.id,permissions=ChatPermissions(can_send_messages=False))
                    choices=list({answer, max(1,answer-1), answer+1})
                    secrets.SystemRandom().shuffle(choices)
                    keyboard=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(text=str(value),callback_data=f"captcha:{message.chat.id}:{member.id}:{value}")
                        for value in choices
                    ]])
                    await message.answer(f"Welcome {member.full_name}! Solve {first} + {second} to verify you are human.",reply_markup=keyboard)
                except Exception:
                    captcha_answers.pop((message.chat.id,member.id),None)
            else:
                text = row["welcome"] or tr(row["language"],"welcome",name=member.full_name)
                await message.answer(text.replace("{name}",member.full_name))

    @router.callback_query(F.data.startswith("captcha:"))
    async def captcha_callback(query: CallbackQuery, bot: Bot):
        try:
            _, chat_raw, user_raw, answer_raw = query.data.split(":")
            chat_id, user_id, selected = int(chat_raw), int(user_raw), int(answer_raw)
        except (ValueError,AttributeError):
            return await query.answer("Invalid verification.",show_alert=True)
        if query.from_user.id != user_id:
            return await query.answer("This verification belongs to another member.",show_alert=True)
        expected=captcha_answers.get((chat_id,user_id))
        if expected is None:
            return await query.answer("Verification expired. Ask an admin to retry.",show_alert=True)
        if selected != expected:
            return await query.answer("Incorrect answer. Try again.",show_alert=True)
        captcha_answers.pop((chat_id,user_id),None)
        try:
            await bot.restrict_chat_member(chat_id,user_id,permissions=ChatPermissions(
                can_send_messages=True,can_send_audios=True,can_send_documents=True,can_send_photos=True,
                can_send_videos=True,can_send_video_notes=True,can_send_voice_notes=True,can_send_polls=True,
                can_send_other_messages=True,can_add_web_page_previews=True))
            await query.answer("Verified! Welcome.")
            if query.message: await query.message.edit_text("Verification complete. Welcome!")
        except Exception:
            await query.answer("Could not remove restriction. Contact an admin.",show_alert=True)

    @router.message(F.left_chat_member)
    async def goodbye(message: Message):
        row = await db.setting(message.chat.id)
        await message.answer(tr(row["language"],"goodbye",name=message.left_chat_member.full_name))

    @router.message(Command("filter"))
    async def add_filter(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split(maxsplit=2)
        if len(parts)<3: return await message.answer("Usage: /filter keyword reply")
        await db.execute("INSERT OR REPLACE INTO filters(chat_id,keyword,reply) VALUES(?,?,?)",(message.chat.id,parts[1].lower(),parts[2]))
        await message.answer("Filter saved.")

    @router.message(Command("stop"))
    async def remove_filter(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        keyword=(message.text or "").partition(" ")[2].strip().lower()
        await db.execute("DELETE FROM filters WHERE chat_id=? AND keyword=?",(message.chat.id,keyword))
        await message.answer("Filter removed.")


    @router.message(Command("addword", "delword"))
    async def word_filter(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split(maxsplit=1)
        if len(parts)<2: return await message.answer("Usage: /addword word or /delword word")
        word=parts[1].strip().casefold()
        if parts[0].split("@")[0]=="/addword":
            await db.execute("INSERT OR IGNORE INTO word_filters(chat_id,word) VALUES(?,?)",(message.chat.id,word))
            await message.answer("Word added to the filter.")
        else:
            await db.execute("DELETE FROM word_filters WHERE chat_id=? AND word=?",(message.chat.id,word))
            await message.answer("Word removed from the filter.")

    @router.message(Command("lockmedia", "lockstickers", "lockforwards", "antiduplicate"))
    async def toggle_filter(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        await db.setting(message.chat.id)
        parts=(message.text or "").split()
        value=parts[1].lower() if len(parts)>1 else ""
        if value not in {"on","off"}:
            return await message.answer("Usage: /lockmedia on|off, /lockstickers on|off, /lockforwards on|off, /antiduplicate on|off")
        command=parts[0].split("@")[0].lstrip("/")
        column={"lockmedia":"media_enabled","lockstickers":"stickers_enabled","lockforwards":"forwards_enabled","antiduplicate":"duplicate_enabled"}[command]
        await db.execute(f"UPDATE chat_settings SET {column}=? WHERE chat_id=?",(int(value=="on"),message.chat.id))
        await message.answer(f"{command}: {value}")


    @router.message(Command("captcha"))
    async def captcha_toggle(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        await db.setting(message.chat.id)
        value=(message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on","off"}: return await message.answer("Usage: /captcha on|off")
        await db.execute("UPDATE chat_settings SET captcha_enabled=? WHERE chat_id=?",(int(value=="on"),message.chat.id))
        await message.answer(f"Join CAPTCHA: {value}")


    @router.message(Command("autoreply", "delreply"))
    async def auto_reply_command(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split(maxsplit=2)
        if len(parts)<2: return await message.answer("Usage: /autoreply keyword reply or /delreply keyword")
        keyword=parts[1].casefold()
        if parts[0].split("@")[0]=="/autoreply":
            if len(parts)<3: return await message.answer("Usage: /autoreply keyword reply")
            await db.execute("INSERT OR REPLACE INTO auto_replies(chat_id,keyword,reply) VALUES(?,?,?)",(message.chat.id,keyword,parts[2]))
            await message.answer("Auto-reply saved.")
        else:
            await db.execute("DELETE FROM auto_replies WHERE chat_id=? AND keyword=?",(message.chat.id,keyword))
            await message.answer("Auto-reply removed.")

    @router.message(Command("setforward"))
    async def set_forward(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split()
        if len(parts)!=2 or not parts[1].lstrip("-").isdigit():
            return await message.answer("Usage: /setforward DESTINATION_CHAT_ID")
        destination=int(parts[1])
        await db.execute("INSERT OR REPLACE INTO forward_rules(source_chat_id,destination_chat_id,enabled) VALUES(?,?,1)",(message.chat.id,destination))
        await message.answer("Auto-forward rule saved. Ensure the bot can post in the destination.")

    @router.message(Command("removeforward"))
    async def remove_forward(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split()
        if len(parts)!=2 or not parts[1].lstrip("-").isdigit():
            return await message.answer("Usage: /removeforward DESTINATION_CHAT_ID")
        await db.execute("DELETE FROM forward_rules WHERE source_chat_id=? AND destination_chat_id=?",(message.chat.id,int(parts[1])))
        await message.answer("Auto-forward rule removed.")

    @router.message(Command("joinrequests"))
    async def join_requests_mode(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        await db.setting(message.chat.id)
        mode=(message.text or "").partition(" ")[2].strip().lower()
        if mode not in {"auto","manual"}: return await message.answer("Usage: /joinrequests auto|manual")
        await db.execute("UPDATE chat_settings SET join_auto_approve=? WHERE chat_id=?",(int(mode=="auto"),message.chat.id))
        await message.answer(f"Join requests: {mode} approval.")

    @router.message(Command("antiraid"))
    async def anti_raid_toggle(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        await db.setting(message.chat.id)
        value=(message.text or "").partition(" ")[2].strip().lower()
        if value not in {"on","off"}: return await message.answer("Usage: /antiraid on|off")
        await db.execute("UPDATE chat_settings SET antiraid_enabled=? WHERE chat_id=?",(int(value=="on"),message.chat.id))
        await message.answer(f"Anti-raid: {value}")

    @router.chat_join_request()
    async def process_join_request(request: ChatJoinRequest, bot: Bot):
        row=await db.setting(request.chat.id)
        if row["join_auto_approve"]:
            try: await bot.approve_chat_join_request(request.chat.id,request.from_user.id)
            except Exception: pass

    @router.channel_post()
    async def forward_channel_post(message: Message, bot: Bot):
        rules=await db.fetchall("SELECT destination_chat_id FROM forward_rules WHERE source_chat_id=? AND enabled=1",(message.chat.id,))
        for rule in rules:
            try: await message.copy_to(rule["destination_chat_id"])
            except Exception: pass


    @router.message(Command("rules"))
    async def show_rules(message: Message):
        row=await db.setting(message.chat.id)
        await message.answer(row["rules"] or "No group rules have been set.")

    @router.message(Command("appeal"))
    async def appeal(message: Message):
        reason=(message.text or "").partition(" ")[2].strip() or "No appeal details"
        await db.execute("INSERT INTO reports(chat_id,reporter_id,message) VALUES(?,?,?)",(message.chat.id,message.from_user.id,"APPEAL: "+reason))
        await message.answer("Your appeal has been submitted to the moderators.")

    @router.message(Command("resetwarnings"))
    async def reset_warnings(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        target=await target_from_reply(message)
        if not target: return
        await db.execute("DELETE FROM warnings WHERE chat_id=? AND user_id=?",(message.chat.id,target.id))
        await db.log(message.chat.id,message.from_user.id,"reset_warnings",target.id)
        await message.answer(f"Warnings reset for {target.full_name}.")

    @router.message(Command("tempban"))
    async def tempban(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        target=await target_from_reply(message)
        if not target: return
        from datetime import datetime, timedelta, timezone
        parts=(message.text or "").split()
        try: minutes=max(1,min(int(parts[1]) if len(parts)>1 else 60,10080))
        except ValueError: return await message.answer("Usage: reply /tempban MINUTES")
        try:
            await bot.ban_chat_member(message.chat.id,target.id,until_date=datetime.now(timezone.utc)+timedelta(minutes=minutes))
            await db.log(message.chat.id,message.from_user.id,"tempban",target.id,f"{minutes} minutes")
            await message.answer(f"{target.full_name} banned for {minutes} minutes.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")

    @router.message(Command("unban"))
    async def unban(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split()
        if len(parts)<2 or not parts[1].lstrip("-").isdigit():
            return await message.answer("Usage: /unban USER_ID")
        uid=int(parts[1])
        try:
            await bot.unban_chat_member(message.chat.id,uid,only_if_banned=True)
            await db.log(message.chat.id,message.from_user.id,"unban",uid)
            await message.answer(f"User {uid} unbanned.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")


    @router.message(Command("reports"))
    async def list_reports(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        rows=await db.fetchall("SELECT id,reporter_id,message,status,created_at FROM reports WHERE chat_id=? ORDER BY id DESC LIMIT 10",(message.chat.id,))
        if not rows: return await message.answer("No reports.")
        text="\\n".join(f"#{r['id']} from {r['reporter_id']} [{r['status']}]: {r['message'][:180]}" for r in rows)
        await message.answer(text)

    @router.message(Command("resolve"))
    async def resolve_report(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        parts=(message.text or "").split()
        if len(parts)<2 or not parts[1].isdigit(): return await message.answer("Usage: /resolve REPORT_ID")
        await db.execute("UPDATE reports SET status='resolved' WHERE id=? AND chat_id=?",(int(parts[1]),message.chat.id))
        await db.log(message.chat.id,message.from_user.id,"resolve_report",None,parts[1])
        await message.answer("Report marked resolved.")

    @router.message(Command("exportstats"))
    async def export_stats(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        import csv, io
        rows=await db.fetchall("SELECT user_id,messages,last_seen FROM member_activity WHERE chat_id=? ORDER BY messages DESC",(message.chat.id,))
        stream=io.StringIO()
        writer=csv.writer(stream)
        writer.writerow(["user_id","messages","last_seen"])
        for row in rows: writer.writerow([row["user_id"],row["messages"],row["last_seen"]])
        document=BufferedInputFile(stream.getvalue().encode("utf-8"),filename="group-statistics.csv")
        await message.answer_document(document,caption="Group activity export")

    @router.message(Command("purge"))
    async def purge(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        if not message.reply_to_message: return await message.answer("Reply to the first message to delete, then use /purge.")
        start=message.reply_to_message.message_id
        deleted=0
        for mid in range(start,message.message_id+1):
            try:
                await bot.delete_message(message.chat.id,mid)
                deleted+=1
            except Exception:
                continue
        await message.answer(f"Deleted {deleted} messages.")

    @router.message(Command("lockdown"))
    async def lockdown(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        try:
            await bot.set_chat_permissions(message.chat.id,ChatPermissions(can_send_messages=False))
            await db.log(message.chat.id,message.from_user.id,"lockdown")
            await message.answer("Emergency lockdown enabled.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")

    @router.message(Command("unlockdown"))
    async def unlockdown(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        try:
            await bot.set_chat_permissions(message.chat.id,ChatPermissions(
                can_send_messages=True,can_send_audios=True,can_send_documents=True,can_send_photos=True,
                can_send_videos=True,can_send_video_notes=True,can_send_voice_notes=True,can_send_polls=True,
                can_send_other_messages=True,can_add_web_page_previews=True))
            await db.log(message.chat.id,message.from_user.id,"unlockdown")
            await message.answer("Emergency lockdown disabled.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")

    @router.message(Command("pin", "unpin"))
    async def pin_message(message: Message, bot: Bot):
        if not await moderation.is_admin(bot,message.chat.id,message.from_user.id): return
        if not message.reply_to_message: return await message.answer("Reply to a message and use /pin or /unpin.")
        try:
            command=(message.text or "").split()[0].split("@")[0].lstrip("/")
            if command=="pin": await bot.pin_chat_message(message.chat.id,message.reply_to_message.message_id)
            else: await bot.unpin_chat_message(message.chat.id,message.reply_to_message.message_id)
            await message.answer(f"Message {command}ned.")
        except Exception as exc:
            await message.answer(f"Telegram API error: {exc}")

    @router.message(F.text | F.caption)
    async def moderate_and_automate(message: Message, bot: Bot):
        rules=await db.fetchall("SELECT destination_chat_id FROM forward_rules WHERE source_chat_id=? AND enabled=1",(message.chat.id,))
        for rule in rules:
            try: await message.copy_to(rule["destination_chat_id"])
            except Exception: pass
        if not message.from_user or await moderation.is_admin(bot,message.chat.id,message.from_user.id):
            return
        reason = await moderation.inspect(message)
        if reason:
            await moderation.enforce(bot,message,reason)
            return
        body=(message.text or message.caption or "").lower()
        await db.execute("INSERT INTO member_activity(chat_id,user_id,messages,last_seen) VALUES(?,?,1,CURRENT_TIMESTAMP) ON CONFLICT(chat_id,user_id) DO UPDATE SET messages=messages+1,last_seen=CURRENT_TIMESTAMP",
                         (message.chat.id,message.from_user.id))
        # Match configured keywords anywhere in the message, not only when the
        # entire message is exactly equal to the keyword.
        for table in ("filters", "auto_replies"):
            rows = await db.fetchall(f"SELECT keyword,reply FROM {table} WHERE chat_id=? ORDER BY LENGTH(keyword) DESC", (message.chat.id,))
            matched = next((item for item in rows if item["keyword"] and item["keyword"].casefold() in body), None)
            if matched:
                await message.answer(matched["reply"])
                break



    @router.message()
    async def moderate_media_and_forward(message: Message, bot: Bot):
        rules=await db.fetchall("SELECT destination_chat_id FROM forward_rules WHERE source_chat_id=? AND enabled=1",(message.chat.id,))
        for rule in rules:
            try: await message.copy_to(rule["destination_chat_id"])
            except Exception: pass
        if not message.from_user or await moderation.is_admin(bot,message.chat.id,message.from_user.id):
            return
        reason=await moderation.inspect(message)
        if reason:
            await moderation.enforce(bot,message,reason)
            return
        await db.execute(
            "INSERT INTO member_activity(chat_id,user_id,messages,last_seen) VALUES(?,?,1,CURRENT_TIMESTAMP) ON CONFLICT(chat_id,user_id) DO UPDATE SET messages=messages+1,last_seen=CURRENT_TIMESTAMP",
            (message.chat.id,message.from_user.id),
        )

    return router

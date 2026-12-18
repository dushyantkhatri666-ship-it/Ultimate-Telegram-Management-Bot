from __future__ import annotations
import asyncio, logging
from pathlib import Path
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand
from bot.config import Settings
from bot.db import Database
from bot.services.moderation import ModerationService
from bot.services.backup import BackupService
from bot.services.scheduler import SchedulerService
from bot.handlers.group import build_group_router
from bot.handlers.admin import build_admin_router
from bot.handlers.story import build_story_router
from bot.handlers.buttons import build_button_router
from bot.dashboard import create_dashboard

async def main():
    settings=Settings.from_env()
    settings.validate_runtime()
    logging.basicConfig(level=getattr(logging,settings.log_level.upper(),logging.INFO))
    db=Database(settings.database_path)
    await db.connect()
    bot=Bot(settings.bot_token,default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp=Dispatcher()
    moderation=ModerationService(db)
    backup=BackupService(settings.database_path, str(Path(settings.database_path).parent / "backups"))
    scheduler=SchedulerService(db)
    dp.include_router(build_admin_router(db,moderation,backup,settings))
    dp.include_router(build_story_router(db,settings))
    dp.include_router(build_button_router(db,settings))
    dp.include_router(build_group_router(db,moderation))
    await bot.set_my_commands([
        BotCommand(command="start",description="Start / help"),
        BotCommand(command="help",description="Show commands"),
        BotCommand(command="id",description="Show IDs"),
        BotCommand(command="stats",description="Group statistics"),
        BotCommand(command="report",description="Report an issue"),
        BotCommand(command="stories",description="Search story audio library"),
        BotCommand(command="storyhelp",description="Story Library help"),
        BotCommand(command="myid",description="Check Telegram ID and owner access"),
        BotCommand(command="story",description="Owner: add/import a story"),
        BotCommand(command="storycard",description="Owner: enrich a forwarded channel photo post"),
        BotCommand(command="addstory",description="Owner: add a story"),
        BotCommand(command="addepisode",description="Owner: add an audio episode"),
        BotCommand(command="setcover",description="Owner: set story cover photo"),
        BotCommand(command="editstory",description="Owner: edit story details"),
        BotCommand(command="delstory",description="Owner: delete a story"),
        BotCommand(command="delep",description="Owner: delete an episode"),
        BotCommand(command="ownerhelp",description="Owner tools and help"),
        BotCommand(command="botstatus",description="Owner: bot status"),
        BotCommand(command="backup",description="Owner: create backup"),
        BotCommand(command="broadcast",description="Owner: broadcast message"),\n        BotCommand(command="setbutton",description="Owner: set button label"),\n        BotCommand(command="buttonqueue",description="Owner: count queued old posts"),\n        BotCommand(command="buttonizeall",description="Owner: add buttons to queued posts"),\n        BotCommand(command="buttonclear",description="Owner: clear bulk queue"),\n        BotCommand(command="buttonauto",description="Owner: toggle auto buttons"),
    ])
    import uvicorn
    app=create_dashboard(settings,db,backup)
    server=uvicorn.Server(uvicorn.Config(app,host=settings.dashboard_host,port=settings.dashboard_port,log_level="info"))
    dashboard_task=asyncio.create_task(server.serve())
    scheduler_task=asyncio.create_task(scheduler.run(bot))
    try:
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.stop()
        scheduler_task.cancel()
        await asyncio.gather(scheduler_task, return_exceptions=True)
        server.should_exit=True
        await dashboard_task
        await bot.session.close()
        await db.close()

if __name__=="__main__":
    asyncio.run(main())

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
from bot.handlers.group import build_group_router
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
    dp.include_router(build_group_router(db,moderation))
    await bot.set_my_commands([
        BotCommand(command="start",description="Start / help"),
        BotCommand(command="help",description="Show commands"),
        BotCommand(command="id",description="Show IDs"),
        BotCommand(command="stats",description="Group statistics"),
        BotCommand(command="report",description="Report an issue"),
    ])
    import uvicorn
    app=create_dashboard(settings,db)
    server=uvicorn.Server(uvicorn.Config(app,host=settings.dashboard_host,port=settings.dashboard_port,log_level="info"))
    dashboard_task=asyncio.create_task(server.serve())
    try:
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        server.should_exit=True
        await dashboard_task
        await bot.session.close()
        await db.close()

if __name__=="__main__":
    asyncio.run(main())

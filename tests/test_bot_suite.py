import pytest
import httpx
from bot.config import Settings
from bot.db import Database
from bot.i18n import tr
from bot.services.moderation import URL_RE, suspicious_url
from bot.services.backup import BackupService
from bot.dashboard import create_dashboard
from bot.services.moderation import ModerationService
from bot.services.scheduler import SchedulerService
from bot.handlers.group import build_group_router
from bot.handlers.admin import build_admin_router
from bot.handlers.story import build_story_router

def test_token_validation_rejects_missing():
    s=Settings("",set(),"x","127.0.0.1",8080,"admin","pass","x"*30,"en","INFO")
    with pytest.raises(ValueError):
        s.validate_runtime()

def test_url_detection():
    assert URL_RE.search("visit https://example.com")
    assert URL_RE.search("t.me/example")
    assert not URL_RE.search("hello world")
    assert suspicious_url("click https://bit.ly/example")
    assert not suspicious_url("https://example.com")

def test_hindi_translation():
    assert "स्वागत" in tr("hi","welcome",name="राम")

@pytest.mark.asyncio
async def test_database_schema_and_integrity(tmp_path):
    db=Database(str(tmp_path/"test.sqlite3"))
    await db.connect()
    await db.setting(-100123)
    story_id = await db.execute("INSERT INTO stories(title) VALUES(?)", ("Test Story",))
    await db.execute(
        "INSERT INTO story_episodes(story_id,episode_number,title,telegram_file_id) VALUES(?,?,?,?)",
        (story_id, 1, "Episode 1", "telegram-file-id"),
    )
    episode = await db.fetchone(
        "SELECT e.episode_number,e.telegram_file_id,s.title FROM story_episodes e JOIN stories s ON s.id=e.story_id WHERE e.story_id=?",
        (story_id,),
    )
    assert episode["title"] == "Test Story"
    assert episode["episode_number"] == 1
    assert episode["telegram_file_id"] == "telegram-file-id"
    with pytest.raises(Exception):
        await db.execute(
            "INSERT INTO story_episodes(story_id,episode_number,title,telegram_file_id) VALUES(?,?,?,?)",
            (story_id, 1, "Duplicate", "duplicate-file-id"),
        )
    row=await db.fetchone("SELECT chat_id,duplicate_enabled,antiscam_enabled FROM chat_settings WHERE chat_id=?",(-100123,))
    assert row["chat_id"]==-100123
    assert row["duplicate_enabled"]==1
    await db.execute("INSERT INTO word_filters(chat_id,word) VALUES(?,?)",(-100123,"blocked"))
    assert await db.fetchone("SELECT word FROM word_filters WHERE chat_id=?",(-100123,))
    integrity=await db.fetchone("PRAGMA integrity_check")
    assert integrity[0]=="ok"
    await db.close()

@pytest.mark.asyncio
async def test_backup_service_creates_valid_backup(tmp_path):
    path=tmp_path/"source.sqlite3"
    db=Database(str(path))
    await db.connect()
    await db.setting(-1005)
    await db.close()
    service=BackupService(str(path),str(tmp_path/"backups"))
    backup=await service.create()
    assert backup.exists() and backup.stat().st_size>0
    items=await service.list_backups()
    assert items[0]["name"]==backup.name

@pytest.mark.asyncio
async def test_dashboard_auth_and_overview(tmp_path):
    db=Database(str(tmp_path/"dashboard.sqlite3"))
    await db.connect()
    await db.setting(-1009)
    settings=Settings("123:token",set(),str(tmp_path/"dashboard.sqlite3"),"127.0.0.1",8080,"admin","strong-password","s"*32,"en","INFO")
    app=create_dashboard(settings,db,BackupService(str(tmp_path/"dashboard.sqlite3"),str(tmp_path/"backups")))
    transport=httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport,base_url="http://test") as client:
        unauthorized=await client.get("/api/overview")
        assert unauthorized.status_code==401
        login=await client.post("/login",data={"username":"admin","password":"strong-password"},follow_redirects=False)
        assert login.status_code==303
        overview=await client.get("/api/overview")
        assert overview.status_code==200
        assert overview.json()["groups"]==1
        backups=await client.get("/api/backups")
        assert backups.status_code==200
    await db.close()

def test_handler_routers_register():
    db=Database(":memory:")
    moderation=ModerationService(db)
    settings=Settings("123:token",set(),":memory:","127.0.0.1",8080,"admin","pw","s"*32,"en","INFO")
    backup=BackupService(":memory:")
    group=build_group_router(db,moderation)
    admin=build_admin_router(db,moderation,backup,settings)
    assert group.message.handlers
    assert group.callback_query.handlers
    assert admin.message.handlers
    story = build_story_router(db, settings)
    assert story.message.handlers
    assert story.callback_query.handlers

import pytest
from bot.config import Settings
from bot.db import Database
from bot.i18n import tr
from bot.services.moderation import URL_RE

def test_token_validation_rejects_missing():
    s=Settings("",set(),"x","127.0.0.1",8080,"admin","pass","x"*30,"en","INFO")
    with pytest.raises(ValueError): s.validate_runtime()

def test_url_detection():
    assert URL_RE.search("visit https://example.com")
    assert URL_RE.search("t.me/example")
    assert not URL_RE.search("hello world")

def test_hindi_translation():
    assert "स्वागत" in tr("hi","welcome",name="राम")

@pytest.mark.asyncio
async def test_database_schema_and_integrity(tmp_path):
    db=Database(str(tmp_path/"test.sqlite3"))
    await db.connect()
    await db.setting(-100123)
    row=await db.fetchone("SELECT chat_id FROM chat_settings WHERE chat_id=?",(-100123,))
    assert row["chat_id"]==-100123
    integrity=await db.fetchone("PRAGMA integrity_check")
    assert integrity[0]=="ok"
    await db.close()

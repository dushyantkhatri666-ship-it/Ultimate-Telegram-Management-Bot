from __future__ import annotations
import asyncio, sqlite3
from datetime import datetime, timezone
from pathlib import Path

class BackupService:
    def __init__(self, database_path: str, backup_dir: str = "./backups"):
        self.database_path=database_path
        self.backup_dir=Path(backup_dir)

    async def create(self) -> Path:
        return await asyncio.to_thread(self._create)

    def _create(self) -> Path:
        self.backup_dir.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        target=self.backup_dir/f"bot-{stamp}.sqlite3"
        with sqlite3.connect(self.database_path) as source, sqlite3.connect(target) as dest:
            source.backup(dest)
            result=dest.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0]!="ok":
                target.unlink(missing_ok=True)
                raise RuntimeError("Backup integrity check failed")
        return target

    async def list_backups(self) -> list[dict]:
        return await asyncio.to_thread(self._list)

    def _list(self) -> list[dict]:
        self.backup_dir.mkdir(parents=True,exist_ok=True)
        return [{"name":p.name,"bytes":p.stat().st_size} for p in sorted(self.backup_dir.glob("*.sqlite3"),reverse=True)]

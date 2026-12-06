import pytest

from app.config import Config
from app.db import Database, migrate

OWNER = 1234567
TOKEN = "1234567:" + "a" * 35


@pytest.fixture
def cfg(tmp_path):
    return Config(
        OWNER, TOKEN, tmp_path / "test.db", tmp_path / "files", tmp_path / "backups"
    )


@pytest.fixture
async def db(cfg):
    migrate(cfg.database, cfg.admin)
    store = Database(cfg.database)
    yield store
    await store.close()

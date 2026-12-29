import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import RouterAgent
from app.config import Settings
from app.llm import Tiers, OfflineSmall, OfflineLarge
from app.seed import seed
from app.store import MemoryStore
from app.tools import pointer


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    pointer(s)
    return s


@pytest.fixture
def tiers():
    return Tiers(OfflineSmall(), OfflineLarge())


@pytest.fixture
def agent(store, tiers, settings):
    return RouterAgent(store, tiers, settings)


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c

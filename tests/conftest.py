"""
tests/conftest.py  --  shared test setup.

These tests run against the database in your .env, using the real API code.
Every product they create has a product_code starting with "TST-", and all of
them are deleted when the test session ends. Your real products are never touched.

Run from the project root:
    pytest -v
"""

import os
os.environ["REQUIRE_LOGIN"] = "false"
import itertools
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.agent import tools
from backend.api.auth import is_admin
from backend.config import get_settings
from backend.main import app

TEST_PREFIX = "TST-"
_counter = itertools.count(1)


def _wipe_test_data() -> None:
    settings = get_settings()
    with psycopg.connect(settings.database_url.get_secret_value(), autocommit=True,
                         prepare_threshold=None) as conn:
        conn.execute("delete from public.products where product_code like %s", (TEST_PREFIX + "%",))
        # products the chatbot created during tests (their codes are PRD-<n>) are found through the change log
        conn.execute("""delete from public.products where id in (
                           select product_id from public.product_changes
                           where guest_id like %s and action = 'create')""", ("testguest%",))
        conn.execute("delete from public.product_changes where guest_id like %s or product_code like %s",
                     ("testguest%", TEST_PREFIX + "%"))
        conn.execute("delete from public.product_imports where file_name like 'test\\_%'")
        conn.execute("delete from public.chat_sessions where guest_id like 'testguest%'")


@pytest.fixture(autouse=True)
def _run_writes_directly(monkeypatch):
    monkeypatch.setattr(tools, "REQUIRE_CONFIRMATION", False)    # test_approvals turns it back on


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def _clean_before_and_after(settings):
    _wipe_test_data()
    yield
    _wipe_test_data()


@pytest.fixture(scope="session")
def client(settings):
    app.dependency_overrides[is_admin] = lambda: True      # tests act as admin unless they say otherwise
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db(settings):
    """A direct database connection, for checking what the API really stored."""
    with psycopg.connect(settings.database_url.get_secret_value(), autocommit=True,
                         prepare_threshold=None, row_factory=psycopg.rows.dict_row) as conn:
        yield conn


def make_payload(**overrides) -> dict:
    """A valid product body with unique code and SKU. Override any field."""
    n = next(_counter)
    unique = uuid.uuid4().hex[:8]
    payload = {
        "product_code": f"{TEST_PREFIX}{unique}",
        "sku": f"TSTSKU-{unique}",
        "product_name": f"Test Product {n}",
        "brand": "ZzTestBrand",
        "category": "Electronics",
        "description": "A product created by the automated tests.",
        "price": 100.00,
        "stock_quantity": 10,
        "specifications": {"color": "Black", "weight": "1 kg"},
        "image_url": "https://example.com/image.png",
        "is_active": True,
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def create_product(client):
    """Create a product through the real API and return the response body."""
    def _create(**overrides) -> dict:
        response = client.post("/products", json=make_payload(**overrides))
        assert response.status_code == 201, response.text
        return response.json()
    return _create


# ----------------------------------------------------------------------------
# Fake Gemini for the chat tests (the agent, tools and database are real)
# ----------------------------------------------------------------------------
from backend.agent.agent import ShopAgent  # noqa: E402
from backend.api import chat as chat_api  # noqa: E402
from backend.dependencies import get_agent  # noqa: E402
from tests.fakes import ScriptedModel  # noqa: E402


class Fakes:
    def __init__(self):
        self.model = ScriptedModel()

    def script(self, *replies) -> None:
        """Queue the replies the fake model will give, in order (see tests/fakes.py)."""
        self.model.script.extend(replies)


@pytest.fixture
def fakes(client):
    """Replace Gemini with a scripted fake for one test."""
    f = Fakes()
    app.dependency_overrides[get_agent] = lambda: ShopAgent(model=f.model)
    chat_api.reset_rate_limits()
    yield f
    app.dependency_overrides.pop(get_agent, None)
    chat_api.reset_rate_limits()


@pytest.fixture
def guest_id():
    return "testguest" + uuid.uuid4().hex[:20]

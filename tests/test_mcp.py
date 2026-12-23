"""The MCP server, tested with a real MCP client against the real database."""

import asyncio
import json

from mcp import Client

from backend.agent.tools import TOOL_NAMES
from mcp_server.server import server
from tests.fakes import say, tool_call


def call(name: str, admin: bool = True, **arguments):
    async def go():
        async with Client(server) as client:
            return await client.call_tool(name, arguments, meta={"shopmind/is_admin": admin})
    return asyncio.run(go())


def test_lists_the_same_seven_tools_as_the_agent():
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools
    tools = asyncio.run(go())
    assert [t.name for t in tools] == TOOL_NAMES
    update = next(t for t in tools if t.name == "update_product")
    assert update.input_schema["required"] == ["identifier"]
    assert "price" in update.input_schema["properties"]


def test_read_and_update_a_product(client, create_product, db):
    code = create_product(price=100)["product_code"]
    assert json.loads(call("get_product", identifier=code).content[0].text)["price_inr"] == 100

    result = call("update_product", identifier=code, price=150)
    assert not result.is_error
    assert client.get(f"/products/{code}").json()["price"] == 150
    row = db.execute("select guest_id from product_changes where product_code = %s", (code,)).fetchone()
    assert row["guest_id"] == "mcp-client"


def test_delete_only_hides(client, create_product):
    code = create_product()["product_code"]
    assert not call("delete_product", identifier=code).is_error
    assert client.get(f"/products/{code}").status_code == 404
    assert client.get(f"/products/{code}", params={"include_inactive": True}).status_code == 200


def test_problems_are_reported_as_errors(client):
    result = call("get_product", identifier="TST-does-not-exist")
    assert result.is_error and "not found" in result.content[0].text


def test_the_chatbot_calls_its_tools_through_mcp(client, fakes, guest_id, create_product, db, monkeypatch):
    seen = []
    original = server.call_tool

    async def spy(name, *args, **kwargs):
        seen.append(name)
        return await original(name, *args, **kwargs)

    monkeypatch.setattr(server, "call_tool", spy)
    code = create_product(price=100)["product_code"]
    fakes.script(tool_call("update_product", identifier=code, price=175), say("Done."))

    reply = client.post("/chat", json={"message": "yes", "guest_id": guest_id}).json()

    assert seen == ["update_product"]                                    # it went through the MCP server
    assert reply["changes"] == [f"Updated {code} (price)"]
    assert [p["product_code"] for p in reply["products"]] == [code]
    row = db.execute("select guest_id from product_changes where product_code = %s", (code,)).fetchone()
    assert row["guest_id"] == guest_id


def test_without_admin_the_server_refuses_writes():
    result = call("delete_product", admin=False, identifier="PRD-001")
    assert result.is_error and "only an admin" in result.content[0].text

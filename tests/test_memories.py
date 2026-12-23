import uuid

import pytest

from backend.agent import tools
from backend.exceptions import ConflictError
from backend.services import memory_service


def test_memories_are_private_and_safe(db):
    me = "user_" + uuid.uuid4().hex
    memory_service.save(db, me, "Prefers SonicWave. Pin code 411001")
    saved = memory_service.list_for(db, me)
    assert not memory_service.delete(db, "user_" + "0" * 32, saved[0]["id"])
    for bad in ["my password is abc", "card 4111 1111 1111 1111", "UPI PIN 1234"]:
        with pytest.raises(ConflictError):
            memory_service.save(db, me, bad)
    assert memory_service.delete(db, me, saved[0]["id"])


def test_remember_waits_for_confirm(db, monkeypatch):
    monkeypatch.setattr(tools, "REQUIRE_CONFIRMATION", True)
    me = "user_" + uuid.uuid4().hex
    remember = next(t for t in tools.build_tools(tools.ChatContext(guest_id=me)) if t.name == "remember")
    assert "NOT DONE" in remember.func(content="Likes blue")
    assert memory_service.list_for(db, me) == []
    db.execute("delete from pending_actions where owner = %s", (me,))

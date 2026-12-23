"""Proposals: saved by write tools, run only when their owner clicks Confirm (once)."""

from uuid import UUID

from psycopg.types.json import Jsonb

from backend.agent import tools
from backend.database.repositories import ChatRepository
from backend.exceptions import NotFoundError

LIVE = "owner = %s and status = 'pending' and expires_at > now()"


def pending(conn, owner: str, session_id: UUID) -> list[dict]:
    return conn.execute(f"select id, summary from public.pending_actions where {LIVE} and session_id = %s "
                        "order by created_at", (owner, session_id)).fetchall()


def decide(conn, action_id: UUID, owner: str, confirm: bool, admin: bool) -> str:
    # one UPDATE claims the proposal, so a double click cannot run it twice
    row = conn.execute(f"update public.pending_actions set status = %s where id = %s and {LIVE} returning *",
                       ("confirmed" if confirm else "discarded", action_id, owner)).fetchone()
    if row is None:
        raise NotFoundError("This request has expired or was already answered.")
    message, ok = f"Discarded: {row['summary']}", True
    if confirm:
        ctx = tools.ChatContext(guest_id=owner, is_admin=admin, confirmed=True)
        if row["before"] and tools.snapshot(row["args"]) != row["before"]:
            ok, message = False, "Not done: the price or product changed after this was proposed. Please ask again."
        else:
            tool = next(t for t in tools.build_tools(ctx) if t.name == row["action"])
            result = tool.func(**row["args"])
            ok = not result.startswith("ERROR:")
            message = f"Done: {row['summary']}" if ok else f"Not done. {result}"
        if not ok:
            conn.execute("update public.pending_actions set status = 'failed' where id = %s", (action_id,))
    if row["session_id"]:
        ChatRepository(conn).add_message(row["session_id"], "assistant", message, [], {})
    return message

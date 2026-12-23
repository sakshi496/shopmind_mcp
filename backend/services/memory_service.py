"""Long-term memory: things a user asked the bot to remember."""

import re

from backend.exceptions import ConflictError

SENSITIVE = re.compile(r"password|passcode|\botp\b|\bcvv\b|\bpin\b(?! ?code)|(credit|debit) card|(\d[ -]?){13,19}", re.I)


def check(content: str) -> None:
    if not content.strip() or len(content) > 300:
        raise ConflictError("A memory must be 1 to 300 characters.")
    if SENSITIVE.search(content):
        raise ConflictError("Passwords and payment details are never saved.")


def save(conn, owner: str, content: str) -> None:
    check(content)
    conn.execute("insert into public.user_memories (owner, content) values (%s, %s) on conflict do nothing",
                 (owner, content.strip()))


def list_for(conn, owner: str) -> list[dict]:
    return conn.execute("select id, content from public.user_memories where owner = %s "
                        "order by created_at desc limit 50", (owner,)).fetchall()


def delete(conn, owner: str, memory_id) -> bool:
    return conn.execute("delete from public.user_memories where id = %s and owner = %s",
                        (memory_id, owner)).rowcount == 1

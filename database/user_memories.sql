-- Run once in the Supabase SQL Editor.
create table if not exists public.user_memories (
    id uuid primary key default gen_random_uuid(),
    owner text not null, content text not null check (length(content) between 1 and 300),
    created_at timestamptz not null default now(), unique (owner, content)
);
alter table public.user_memories enable row level security;
revoke all on public.user_memories from anon, authenticated;
grant select, insert, update, delete on public.user_memories to service_role;

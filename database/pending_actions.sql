-- Run once in the Supabase SQL Editor.
create table if not exists public.pending_actions (
    id         uuid primary key default gen_random_uuid(),
    owner      text not null,
    session_id uuid references public.chat_sessions (id) on delete cascade,
    action     text not null,
    args       jsonb not null,
    before     jsonb,
    summary    text not null,
    status     text not null default 'pending'
               check (status in ('pending', 'confirmed', 'discarded', 'failed')),
    created_at timestamptz not null default now(),
    expires_at timestamptz not null default now() + interval '10 minutes'
);
alter table public.pending_actions enable row level security;
revoke all on public.pending_actions from anon, authenticated;
grant select, insert, update, delete on public.pending_actions to service_role;

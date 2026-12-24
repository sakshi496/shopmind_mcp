-- Run once in the Supabase SQL Editor.
create table if not exists public.llm_settings (
    id int primary key default 1 check (id = 1),
    provider text not null default 'gemini' check (provider in ('gemini', 'selfhosted')),
    base_url text not null default ''
);
insert into public.llm_settings (id) values (1) on conflict do nothing;
alter table public.llm_settings enable row level security;
revoke all on public.llm_settings from anon, authenticated;
grant select, insert, update on public.llm_settings to service_role;

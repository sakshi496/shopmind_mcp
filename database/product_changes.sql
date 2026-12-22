-- =============================================================================
-- product_changes  --  a log of every product change made through the chatbot
--
-- Run once in the Supabase SQL Editor. The chatbot lets anyone add, change or
-- hide products, so this table is how you see WHO (guest id) changed WHAT and
-- how to undo it: "before" holds the old values, "after" the new ones.
-- =============================================================================
create table if not exists public.product_changes (
    id           uuid primary key default gen_random_uuid(),
    guest_id     text not null,
    action       text not null,
    product_id   uuid,
    product_code text not null,
    before       jsonb,
    after        jsonb,
    created_at   timestamptz not null default now(),
    constraint product_changes_action_valid check (action in ('create', 'update', 'hide'))
);

create index if not exists product_changes_product_idx on public.product_changes (product_code, created_at desc);
create index if not exists product_changes_time_idx    on public.product_changes (created_at desc);

-- Same protection as the other tables: only the server (secret key) can read or write.
alter table public.product_changes enable row level security;

-- Table access is explicit on new Supabase projects (see schema.sql, section 11).
revoke all on public.product_changes from anon, authenticated;
grant select, insert, update, delete on public.product_changes to service_role;

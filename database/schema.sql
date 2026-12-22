-- =============================================================================
-- ShopMind AI  --  database/schema.sql   (Phase 3)
--
-- Run order in the Supabase SQL Editor:
--   1. database/schema.sql          (this file)
--   2. database/vector_search.sql
--   3. database/seed.sql
--
-- Safe to run more than once (idempotent).
--
-- SECURITY MODEL
--   * Only the FastAPI backend writes data. It connects with the database
--     connection string / secret key, which bypass Row Level Security (RLS).
--   * The browser-safe roles (anon, authenticated) get the bare minimum.
--     anon gets NO table access at all.
--   * Since May 2026 new Supabase projects no longer grant table access
--     automatically, so every grant below is explicit.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 0. Extensions
-- -----------------------------------------------------------------------------
create schema if not exists extensions;
create extension if not exists vector with schema extensions;


-- -----------------------------------------------------------------------------
-- 1. Shared helper: keep updated_at current
-- -----------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;


-- -----------------------------------------------------------------------------
-- 2. categories
-- -----------------------------------------------------------------------------
create table if not exists public.categories (
    id          uuid primary key default gen_random_uuid(),
    name        text not null unique,
    slug        text not null unique,
    description text,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    constraint categories_name_not_blank check (length(trim(name)) > 0),
    constraint categories_slug_format    check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$')
);


-- -----------------------------------------------------------------------------
-- 3. user_profiles  (one row per Supabase Auth user)
-- -----------------------------------------------------------------------------
create table if not exists public.user_profiles (
    id         uuid primary key references auth.users (id) on delete cascade,
    email      text,
    full_name  text,
    role       text not null default 'customer',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint user_profiles_role_valid check (role in ('customer', 'admin'))
);

-- Automatically create a profile whenever someone signs up. New users are
-- always 'customer'. Promote an admin manually (see seed.sql).
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.user_profiles (id, email, full_name)
    values (new.id, new.email, new.raw_user_meta_data ->> 'full_name')
    on conflict (id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();


-- -----------------------------------------------------------------------------
-- 4. products
--    product_code = the human-readable id from the CSV ("PRD-001").
--    id           = the database UUID.
-- -----------------------------------------------------------------------------
create table if not exists public.products (
    id             uuid primary key default gen_random_uuid(),
    product_code   text not null unique,
    sku            text not null unique,
    product_name   text not null,
    brand          text not null,
    category_id    uuid not null references public.categories (id) on delete restrict,
    description    text not null,
    price          numeric(10, 2) not null,
    stock_quantity integer not null default 0,
    specifications jsonb not null default '{}'::jsonb,
    image_url      text,
    is_active      boolean not null default true,
    -- Full-text search over name, brand and description (used in Phase 4).
    search_vector  tsvector generated always as (
        to_tsvector('english',
            coalesce(product_name, '') || ' ' || coalesce(brand, '') || ' ' || coalesce(description, ''))
    ) stored,
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now(),
    constraint products_name_not_blank   check (length(trim(product_name)) > 0),
    constraint products_price_positive   check (price > 0),
    constraint products_stock_non_neg    check (stock_quantity >= 0),
    constraint products_specs_is_object  check (jsonb_typeof(specifications) = 'object')
);

create index if not exists products_category_idx     on public.products (category_id);
create index if not exists products_brand_idx        on public.products (brand);
create index if not exists products_price_idx        on public.products (price);
create index if not exists products_active_idx       on public.products (is_active);
create index if not exists products_search_idx       on public.products using gin (search_vector);


-- -----------------------------------------------------------------------------
-- 5. documents  (one row per knowledge PDF)
-- -----------------------------------------------------------------------------
create table if not exists public.documents (
    id              uuid primary key default gen_random_uuid(),
    category_id     uuid references public.categories (id) on delete set null,
    title           text not null,
    file_name       text not null,
    storage_bucket  text not null default 'knowledge-documents',
    storage_path    text not null,
    mime_type       text not null default 'application/pdf',
    file_size_bytes bigint,
    content_hash    text,                      -- SHA-256, detects unchanged re-uploads
    status          text not null default 'pending',
    error_message   text,
    page_count      integer,
    chunk_count     integer not null default 0,
    version         integer not null default 1,
    is_active       boolean not null default true,
    metadata        jsonb not null default '{}'::jsonb,
    uploaded_by     uuid references public.user_profiles (id) on delete set null,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    processed_at    timestamptz,
    constraint documents_status_valid   check (status in ('pending', 'processing', 'processed', 'failed')),
    constraint documents_size_non_neg   check (file_size_bytes is null or file_size_bytes >= 0),
    constraint documents_chunks_non_neg check (chunk_count >= 0),
    constraint documents_version_pos    check (version >= 1),
    constraint documents_meta_is_object check (jsonb_typeof(metadata) = 'object'),
    -- Re-uploading the same file replaces it instead of creating a duplicate.
    constraint documents_storage_unique unique (storage_bucket, storage_path)
);

create index if not exists documents_category_idx on public.documents (category_id);
create index if not exists documents_status_idx   on public.documents (status);


-- -----------------------------------------------------------------------------
-- 6. document_chunks  (text pieces + their embeddings)
--
--    vector(768): we use Gemini embedding model `gemini-embedding-2` with
--    output_dimensionality = 768. If you ever change the dimension, you must
--    change this column AND re-embed every chunk.
-- -----------------------------------------------------------------------------
create table if not exists public.document_chunks (
    id          uuid primary key default gen_random_uuid(),
    document_id uuid not null references public.documents (id) on delete cascade,
    chunk_index integer not null,
    content     text not null,
    char_count  integer generated always as (length(content)) stored,
    embedding   extensions.vector(768) not null,
    metadata    jsonb not null default '{}'::jsonb,
    created_at  timestamptz not null default now(),
    constraint chunks_index_non_neg   check (chunk_index >= 0),
    constraint chunks_content_present check (length(trim(content)) > 0),
    constraint chunks_meta_is_object  check (jsonb_typeof(metadata) = 'object'),
    constraint chunks_unique_position unique (document_id, chunk_index)
);

-- HNSW index = fast approximate nearest-neighbour search using cosine distance.
create index if not exists document_chunks_embedding_hnsw
    on public.document_chunks using hnsw (embedding extensions.vector_cosine_ops);


-- -----------------------------------------------------------------------------
-- 7. chat_sessions / chat_messages
--    A session belongs to a signed-in user (user_id) or to a guest (guest_id).
-- -----------------------------------------------------------------------------
create table if not exists public.chat_sessions (
    id              uuid primary key default gen_random_uuid(),
    user_id         uuid references public.user_profiles (id) on delete cascade,
    guest_id        text,
    title           text not null default 'New conversation',
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    last_message_at timestamptz not null default now(),
    constraint chat_sessions_has_owner check (user_id is not null or guest_id is not null)
);

create index if not exists chat_sessions_user_idx  on public.chat_sessions (user_id, last_message_at desc);
create index if not exists chat_sessions_guest_idx on public.chat_sessions (guest_id, last_message_at desc);

create table if not exists public.chat_messages (
    id         uuid primary key default gen_random_uuid(),
    session_id uuid not null references public.chat_sessions (id) on delete cascade,
    role       text not null,
    content    text not null,
    sources    jsonb not null default '[]'::jsonb,   -- document sources shown to the user
    metadata   jsonb not null default '{}'::jsonb,   -- routing decision, product ids, etc.
    created_at timestamptz not null default now(),
    constraint chat_messages_role_valid     check (role in ('user', 'assistant', 'system')),
    constraint chat_messages_sources_array  check (jsonb_typeof(sources) = 'array'),
    constraint chat_messages_meta_is_object check (jsonb_typeof(metadata) = 'object')
);

create index if not exists chat_messages_session_idx on public.chat_messages (session_id, created_at);

-- Keep the session's last_message_at in sync whenever a message is added.
create or replace function public.touch_chat_session()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    update public.chat_sessions
       set last_message_at = new.created_at
     where id = new.session_id;
    return new;
end;
$$;

drop trigger if exists chat_messages_touch_session on public.chat_messages;
create trigger chat_messages_touch_session
    after insert on public.chat_messages
    for each row execute function public.touch_chat_session();


-- -----------------------------------------------------------------------------
-- 8. product_imports  (audit trail of CSV imports)
-- -----------------------------------------------------------------------------
create table if not exists public.product_imports (
    id            uuid primary key default gen_random_uuid(),
    file_name     text not null,
    status        text not null default 'pending',
    total_rows    integer not null default 0,
    success_count integer not null default 0,
    failed_count  integer not null default 0,
    errors        jsonb not null default '[]'::jsonb,
    imported_by   uuid references public.user_profiles (id) on delete set null,
    created_at    timestamptz not null default now(),
    completed_at  timestamptz,
    constraint product_imports_status_valid check (
        status in ('pending', 'processing', 'completed', 'completed_with_errors', 'failed')),
    constraint product_imports_counts_non_neg check (
        total_rows >= 0 and success_count >= 0 and failed_count >= 0),
    constraint product_imports_errors_array check (jsonb_typeof(errors) = 'array')
);

create index if not exists product_imports_created_idx on public.product_imports (created_at desc);


-- -----------------------------------------------------------------------------
-- 9. updated_at triggers
-- -----------------------------------------------------------------------------
do $$
declare
    t text;
begin
    foreach t in array array['categories', 'user_profiles', 'products', 'documents', 'chat_sessions']
    loop
        execute format('drop trigger if exists %I_set_updated_at on public.%I', t, t);
        execute format(
            'create trigger %I_set_updated_at before update on public.%I '
            'for each row execute function public.set_updated_at()', t, t);
    end loop;
end;
$$;


-- -----------------------------------------------------------------------------
-- 10. Row Level Security
--     Enabled on every table. A table with RLS on and no policy is invisible to
--     anon/authenticated, which is exactly what we want for documents,
--     document_chunks and product_imports (backend only).
-- -----------------------------------------------------------------------------
alter table public.categories      enable row level security;
alter table public.user_profiles   enable row level security;
alter table public.products        enable row level security;
alter table public.documents       enable row level security;
alter table public.document_chunks enable row level security;
alter table public.chat_sessions   enable row level security;
alter table public.chat_messages   enable row level security;
alter table public.product_imports enable row level security;

-- Signed-in users may read the public catalog.
drop policy if exists "categories readable by signed-in users" on public.categories;
create policy "categories readable by signed-in users"
    on public.categories for select to authenticated
    using (true);

drop policy if exists "active products readable by signed-in users" on public.products;
create policy "active products readable by signed-in users"
    on public.products for select to authenticated
    using (is_active);

-- Users can read their own profile and change their own name (not their role).
drop policy if exists "users read own profile" on public.user_profiles;
create policy "users read own profile"
    on public.user_profiles for select to authenticated
    using (id = (select auth.uid()));

drop policy if exists "users update own profile" on public.user_profiles;
create policy "users update own profile"
    on public.user_profiles for update to authenticated
    using (id = (select auth.uid()))
    with check (id = (select auth.uid()));

-- Users can read and manage only their own conversations.
drop policy if exists "users read own sessions" on public.chat_sessions;
create policy "users read own sessions"
    on public.chat_sessions for select to authenticated
    using (user_id = (select auth.uid()));

drop policy if exists "users update own sessions" on public.chat_sessions;
create policy "users update own sessions"
    on public.chat_sessions for update to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists "users delete own sessions" on public.chat_sessions;
create policy "users delete own sessions"
    on public.chat_sessions for delete to authenticated
    using (user_id = (select auth.uid()));

drop policy if exists "users read own messages" on public.chat_messages;
create policy "users read own messages"
    on public.chat_messages for select to authenticated
    using (exists (
        select 1 from public.chat_sessions s
        where s.id = chat_messages.session_id
          and s.user_id = (select auth.uid())
    ));


-- -----------------------------------------------------------------------------
-- 11. Explicit grants (grants decide WHICH tables a role can touch,
--     RLS decides WHICH ROWS).
-- -----------------------------------------------------------------------------
-- Start from a clean slate for the browser-facing roles.
revoke all on all tables in schema public from anon, authenticated;

-- The backend (secret key / service_role) has full access.
grant select, insert, update, delete on all tables in schema public to service_role;

-- Signed-in users: minimal, read-mostly access.
grant select on public.categories      to authenticated;
grant select on public.products        to authenticated;
grant select on public.user_profiles   to authenticated;
grant update (full_name) on public.user_profiles to authenticated;   -- role is NOT updatable
grant select, delete on public.chat_sessions to authenticated;
grant update (title)  on public.chat_sessions to authenticated;
grant select on public.chat_messages   to authenticated;

-- Internal helper functions must not be callable from the browser.
revoke execute on function public.set_updated_at()    from public, anon, authenticated;
revoke execute on function public.handle_new_user()   from public, anon, authenticated;
revoke execute on function public.touch_chat_session() from public, anon, authenticated;

-- Schema-level comments (visible in the Supabase dashboard).
comment on table public.products        is 'Live product catalogue. Source of truth for price and stock.';
comment on table public.documents       is 'Knowledge PDFs stored in the private knowledge-documents bucket.';
comment on table public.document_chunks is 'Chunked PDF text with 768-dim Gemini embeddings for RAG retrieval.';
comment on table public.chat_messages   is 'Conversation history. Kept separate from the trusted RAG knowledge base.';

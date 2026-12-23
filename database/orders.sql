-- Run once in the Supabase SQL Editor.
create table if not exists public.orders (
    id uuid primary key default gen_random_uuid(),
    owner text not null, status text not null default 'pending'
      check (status in ('pending','approved','delivered','rejected','cancelled')),
    name text not null, phone text not null, address text not null,
    total numeric(10,2) not null, created_at timestamptz not null default now()
);
create table if not exists public.order_items (
    order_id uuid not null references public.orders (id) on delete cascade,
    product_id uuid not null references public.products (id) on delete restrict,
    product_name text not null, price numeric(10,2) not null, quantity int not null check (quantity > 0)
);
alter table public.orders enable row level security;
alter table public.order_items enable row level security;
revoke all on public.orders, public.order_items from anon, authenticated;
grant select, insert, update, delete on public.orders, public.order_items to service_role;

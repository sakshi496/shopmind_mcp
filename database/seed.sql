-- =============================================================================
-- ShopMind AI  --  database/seed.sql   (Phase 3)
-- Run AFTER schema.sql and vector_search.sql. Safe to run more than once.
--
-- Products are NOT seeded here. They are imported from products.csv through the
-- FastAPI backend in Phase 4, so the import path gets tested properly.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. Categories (names must match the "category" column in products.csv)
-- -----------------------------------------------------------------------------
insert into public.categories (name, slug, description) values
    ('Electronics',            'electronics',            'Audio, computing, displays, cameras, networking and smart-home devices.'),
    ('Clothing',               'clothing',               'Everyday and occasion wear for men, women, kids and unisex use.'),
    ('Home & Kitchen',         'home-kitchen',           'Cookware, appliances, bedding, storage, cleaning, lighting and cooling.'),
    ('Beauty & Personal Care', 'beauty-personal-care',   'Skincare, haircare, makeup, grooming devices and oral care.'),
    ('Sports & Fitness',       'sports-fitness',         'Workout equipment, sports gear, running footwear and outdoor products.'),
    ('Accessories',            'accessories',            'Bags, wallets, eyewear, watches, jewellery and travel accessories.')
on conflict (name) do update
    set slug        = excluded.slug,
        description = excluded.description;


-- -----------------------------------------------------------------------------
-- 2. Private storage bucket for the knowledge PDFs
--    public = false  -> files are never reachable through a public URL.
--    No storage policies are created, so only the backend (secret key) can
--    read or write objects in this bucket.
-- -----------------------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('knowledge-documents', 'knowledge-documents', false, 10485760, array['application/pdf'])
on conflict (id) do update
    set public             = false,
        file_size_limit    = 10485760,
        allowed_mime_types = array['application/pdf'];


-- -----------------------------------------------------------------------------
-- 3. Promoting your first admin (do this AFTER the user has signed up once).
--    Replace the email, remove the leading "--" and run it by hand:
-- -----------------------------------------------------------------------------
-- update public.user_profiles set role = 'admin' where email = 'you@example.com';

"""
verify_supabase.py  --  ShopMind AI

Checks that your Supabase database is set up correctly. Read-only: it changes nothing.

Run from the project root (after filling in .env and running the SQL files):
    python data/scripts/verify_supabase.py
"""

import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import get_settings  # noqa: E402

REQUIRED_TABLES = ["categories", "products", "chat_sessions", "chat_messages", "product_imports", "product_changes"]
BACKEND_ONLY_TABLES = ["product_imports", "product_changes"]        # the browser-safe roles must get no access
EXPECTED_CATEGORIES = {
    "Electronics", "Clothing", "Home & Kitchen", "Beauty & Personal Care", "Sports & Fitness", "Accessories",
}
failures = 0
warnings = 0


def report(status: str, label: str, detail: str = "") -> None:
    global failures, warnings
    failures += status == "FAIL"
    warnings += status == "WARN"
    print(f"  {status:<5} {label}" + (f"  ({detail})" if detail else ""))


def check(label: str, ok: bool, detail: str = "") -> None:
    report("PASS" if ok else "FAIL", label, detail)


def ref_from_supabase_url(url: str):
    match = re.match(r"^([a-z0-9]{20})\.supabase\.co$", urlparse(url).hostname or "")
    return match.group(1) if match else None


def ref_from_database_url(url: str):
    parsed = urlparse(url)
    if parsed.username and "." in parsed.username:                      # pooler: postgres.<ref>
        return parsed.username.split(".", 1)[1]
    match = re.match(r"^db\.([a-z0-9]{20})\.supabase\.co$", parsed.hostname or "")   # direct connection
    return match.group(1) if match else None


def main() -> int:
    settings = get_settings()
    print("ShopMind AI: Supabase check")
    print("=" * 60)

    print("\n[0] Do your settings point to the same Supabase project?")
    url_ref, db_ref = ref_from_supabase_url(settings.supabase_url), ref_from_database_url(settings.database_url.get_secret_value())
    if url_ref and db_ref:
        check("SUPABASE_URL and DATABASE_URL use the same project", url_ref == db_ref, f"ref {url_ref}")
    else:
        report("WARN", "could not compare project references", "unusual URL format (fine for a local database)")

    print("\n[1] Database connection")
    try:
        conn = psycopg.connect(settings.database_url.get_secret_value(), autocommit=True, connect_timeout=15,
                               prepare_threshold=None)
    except Exception as error:  # noqa: BLE001
        report("FAIL", "could not connect to the database", str(error).splitlines()[0])
        print("\n  Check DATABASE_URL in .env (use the Session pooler string, URL-encode special characters in the password).")
        return 1
    cur = conn.cursor()
    report("PASS", "connected to PostgreSQL", f"version {cur.execute('show server_version').fetchone()[0]}")

    print("\n[2] Tables")
    present = {t for t in REQUIRED_TABLES if cur.execute("select to_regclass(%s)", (f'public.{t}',)).fetchone()[0]}
    for table in REQUIRED_TABLES:
        check(f"table {table}", table in present,
              "" if table in present else
              "run database/product_changes.sql" if table == "product_changes" else "run database/schema.sql")
    missing_access = [f"{p.upper()} on {t}" for t in present for p in ("select", "insert", "update", "delete")
                      if not cur.execute("select has_table_privilege(current_user, %s, %s)", (f"public.{t}", p)).fetchone()[0]]
    check("the backend's database role has full access to them", not missing_access, ", ".join(missing_access[:3]))

    print("\n[3] Row Level Security")
    for table in sorted(present):
        enabled = cur.execute("select relrowsecurity from pg_class where oid = to_regclass(%s)", (f"public.{table}",)).fetchone()[0]
        check(f"RLS enabled on {table}", bool(enabled))
    for table in BACKEND_ONLY_TABLES:
        if table not in present:
            continue
        leaks = [r for r in ("anon", "authenticated") if cur.execute(
            "select exists (select 1 from pg_roles where rolname = %s) and has_table_privilege(%s, %s, 'select')",
            (r, r, f"public.{table}")).fetchone()[0]]
        check(f"{table} is not readable by the browser roles", not leaks, ", ".join(leaks))

    print("\n[4] Data")
    if "categories" in present:
        names = {r[0] for r in cur.execute("select name from public.categories").fetchall()}
        check("6 categories seeded", names == EXPECTED_CATEGORIES, f"found {sorted(names)}")
    if "products" in present:
        count = cur.execute("select count(*) from public.products").fetchone()[0]
        report("PASS" if count else "WARN", f"{count} products in the database",
               "" if count else "import data/raw/products.csv from the Product management page")

    print("\n" + "=" * 60)
    print("Supabase looks ready." if not failures else f"{failures} check(s) failed. Read the FAIL lines above.")
    conn.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

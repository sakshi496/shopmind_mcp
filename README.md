# ShopMind AI
A shopping assistant for an online store. Customers chat in plain language. The assistant can:

- **look up products** (price, stock, specs) from the live database,
- **answer policy questions** (returns, delivery, warranty, payments) from `config/policies.json`,
- **add, change and hide products** when you ask it to.

Only admins can change the store (see **Admin access** below). The chatbot calls all its tools through an **MCP server**, which other MCP clients can use too. See [ARCHITECTURE.md](ARCHITECTURE.md).

```
Streamlit  ──HTTP──▶  FastAPI  ──▶  LangChain agent (Gemini) ──MCP──▶ 12 tools ──▶ PostgreSQL (Supabase)
```

There is no RAG, no embeddings and no vector search. One LangChain agent decides which tool to call.

## The 12 tools (`backend/agent/tools.py`)

| Tool | Does |
|---|---|
| `search_products` | find products by words, category, brand, price, stock; sort (cheapest first, etc.) |
| `get_product` | full live details of one product by code (e.g. `PRD-001`) |
| `list_categories` | the store's categories |
| `get_policy` | reads a section of `policies.json`: returns, shipping, warranty, payments, contact |
| `create_product` | adds one product (code and SKU are generated) |
| `update_product` | changes one product: price, stock, name, description, ... or restores a hidden one |
| `delete_product` | **hides** one product (`is_active = false`). Nothing is ever erased through chat |

The tools wrap the code that already existed (`product_service`, `ProductRepository`), so the same
validation applies as in the product API (no negative prices, known categories only, unique codes, ...).

## Changing the store by chatting

Changes are only proposed. Nothing happens until you click **Confirm** (typing "yes" is not enough).

### Admin access

Sign up once, then run this in the Supabase SQL Editor, and log in again:

```sql
update public.user_profiles set role = 'admin' where email = 'you@example.com';
```

Only admins can add, change, hide or import products. MCP apps outside this project are read-only.
Keep `MCP_SERVER_URL` empty: a separately started MCP server is read-only too.

- The server runs a change only after Confirm.
- It changes **one product per request**, and deleting only **hides** a product (restore with "show PRD-001 again").
- Every change is saved to the `product_changes` table (guest id, time, old values, new values), in the same
  database transaction as the change. To undo a mistake, read the row and set the old values back.
- The chat is rate limited per visitor (`CHAT_RATE_LIMIT_PER_MINUTE`, default 20).

Look at recent changes in the Supabase SQL Editor:

```sql
select created_at, guest_id, action, product_code, before, after
from public.product_changes order by created_at desc limit 50;
```

## Changing a policy

Edit `config/policies.json` and restart the API. Keep the section names (`return_refund`, `shipping`,
`warranty`, `payment_faqs`, `company`) because `backend/agent/policies.py` maps topics to them.

## Project layout

| Folder | Contents |
|---|---|
| `backend/agent/` | **the chatbot**: `agent.py` (LangChain agent), `tools.py` (12 tools), `prompts.py`, `policies.py` |
| `backend/services/` | `chat_service.py` (one chat turn), product and import services |
| `backend/api/` | FastAPI routes: `chat`, `products`, `imports` |
| `backend/database/` | connection pool and SQL repositories |
| `frontend/` | Streamlit app: Shopping assistant page, Product management page |
| `mcp_server/` | MCP server: the 12 tools for Claude Desktop and other MCP clients |
| `database/` | `schema.sql`, `seed.sql`, `product_changes.sql` (new), `drop_rag_tables.sql` (optional) |
| `config/policies.json` | the store policies |
| `tests/` | pytest suite |

## Setup

Requires Python 3.11+, a free [Supabase](https://supabase.com) project and a
[Google AI Studio](https://aistudio.google.com/apikey) key.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then fill in the values
```

### Database

In the Supabase **SQL Editor** run, in order: `database/schema.sql` → `database/seed.sql` →
`database/product_changes.sql`. Then check it:

```bash
python data/scripts/verify_supabase.py
```

Use the **Session pooler** connection string for `DATABASE_URL` and URL-encode special characters in the password.

Already have the old setup? Just run `database/product_changes.sql`. The old document tables are now unused;
`database/drop_rag_tables.sql` removes them if you want.

### Check Gemini, load products, check the chat

```bash
python data/scripts/verify_gemini.py          # key works and the model can call tools
uvicorn backend.main:app --port 8000          # leave running; import data/raw/products.csv from Product management
python data/scripts/verify_chat.py            # real end-to-end check, including add / change / hide by chat
```

## Run

```bash
uvicorn backend.main:app --port 8000          # terminal 1
streamlit run frontend/app.py                 # terminal 2
```

Open `http://localhost:8501`. FastAPI docs: `http://127.0.0.1:8000/docs`. If the API is not on port 8000,
set `SHOPMIND_API_URL` before starting Streamlit.

| Page | Who | What |
|---|---|---|
| Shopping assistant | everyone | chat, product cards, change confirmations, earlier conversations |
| Product management | everyone | search, edit, hide/delete, add, CSV import |

## MCP server

```bash
python mcp_server/server.py            # stdio: the MCP client starts it for you
python mcp_server/server.py --http     # http://127.0.0.1:8001/mcp
```

The chatbot runs this server inside the API, so you don't need to start it. To run the chatbot against a separately
started one, use `--http` and set `MCP_SERVER_URL=http://127.0.0.1:8001/mcp` in `.env`.

On its own it needs only the database settings in `.env` (no FastAPI server, no Gemini key). For Claude Desktop, add this to
`claude_desktop_config.json` (Settings -> Developer -> Edit Config), using your own full paths, then restart it:

```json
{
  "mcpServers": {
    "shopmind": {
      "command": "C:\\path\\to\\project\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\project\\mcp_server\\server.py"]
    }
  }
}
```

On macOS or Linux the command is `/path/to/project/.venv/bin/python`.

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | API and database status |
| POST | `/chat` | send a message; the answer may include product cards and `changes` |
| GET | `/chat/history` | a guest's conversations, or one conversation |
| GET | `/products`, `/products/{id}` | search / read (`?include_inactive=true` shows hidden ones) |
| POST / PUT / DELETE | `/products`, `/products/{id}` | add, change, hide (`?permanent=true` erases) |
| POST | `/imports/products` | CSV import with a per-row report |

## Tests

```bash
pytest -q
```

The tests use your real database from `.env` (use a development database) and a **scripted fake Gemini**
(`tests/fakes.py`): the agent, tools and SQL are real; only the model's replies are scripted. Test data is
prefixed (`TST-`, `testguest...`) and cleaned up afterwards.

## Troubleshooting

| Message | Fix |
|---|---|
| "Cannot reach the ShopMind server" | start `uvicorn`, or set `SHOPMIND_API_URL` |
| `relation "product_changes" does not exist` | run `database/product_changes.sql` |
| "The configured Gemini model was not found" | set `GEMINI_CHAT_MODEL` to a model your key can use; run `verify_gemini.py` |
| "The AI service is busy" | rate limit on your Gemini key; wait a few seconds |
| "That request needed too many steps" | ask for one thing at a time |
| The bot changed something by mistake | read `product_changes` and set the old values back (or restore with "show PRD-xxx again") |

## Orders, memory and deleting chats

- Customers place, view and cancel their own orders in chat (Cash on Delivery). Admins approve, reject and deliver on the Orders page.
- Pending -> Approved -> Delivered; Pending -> Rejected; Pending or Approved -> Cancelled. Rejecting or cancelling restores stock.
- Writes are saved as proposals in `pending_actions` (10 minutes, owner only, once).
- "My memories" shows what was saved, with delete buttons. A filter blocks obvious passwords and payment details; it cannot catch everything.
- Users can delete their own conversations.

The 12 tools: search_products, get_product, list_categories, get_policy, create_product, update_product, delete_product, place_order, view_orders, cancel_order, remember, forget.

Run once in the Supabase SQL Editor, in order: `product_changes.sql`, `pending_actions.sql`, `orders.sql`, `user_memories.sql`.
For CLOUD hosting we have used kaggle refer to ipynb file
for this we have use llama.cpp server and Qwen 3B LLM used LLM_API_KEY saved in .env file 
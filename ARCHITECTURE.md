# ShopMind AI: how it works

## The big picture

```
Browser ─▶ Streamlit (frontend/)  ──HTTP──▶  FastAPI (backend/api/)
                                               │
                       ┌───────────────────────┼──────────────────────┐
                    POST /chat            /products              /imports
                       │                       │                      │
              LangChain agent (Gemini)         │                      │
                  MCP client                   │                      │
                       │                       │                      │
other MCP apps ─▶ MCP server ─▶ 12 tools ──▶ services/ ◀───────────────┘
                                               │
                                      database/repositories.py
                                               │
                                     PostgreSQL (Supabase)
```

The chatbot gets and calls all its tools through the MCP server, the same one outside apps use. The tool
code itself stays in `backend/agent/tools.py`.

## Working: one chat message

1. The Shopping assistant page sends `POST /chat` with the message and a random guest id.
2. `api/chat.py` applies the rate limit (20 per minute per guest by default).
3. `services/chat_service.py` loads the recent conversation.
4. `agent/agent.py` asks the MCP server for its tools (`agent/mcp_tools.py`) and gives them to Gemini through LangChain.
5. Gemini picks a tool. LangChain sends an MCP request, the server runs the tool, and the result goes back to Gemini.
   Product cards, changes and the guest id travel in the request's and result's `_meta`, which Gemini never sees.
6. The question and answer are saved, and the page shows the answer, product cards and any changes.

A change is only proposed; it runs after the user clicks Confirm. Product changes are logged in `product_changes`.

## Working: Product management page

It calls `/products` and `/imports` directly, with no AI involved:
page → `frontend/api_client.py` → FastAPI route → service → repository → database.

## Working: a request from another MCP app

1. The MCP client (for example Claude Desktop) starts `mcp_server/server.py`.
2. It asks for the tool list and receives the 12 tools.
3. Its own AI model picks a tool and the server runs it.
4. The result goes back to the client. Changes are logged with the guest id `mcp-client`.

Gemini, LangChain's agent loop and FastAPI are not involved. Asking for confirmation is only an
instruction to the client's model, so also keep the client's tool approval prompts on.

## File architecture

```
backend/
  main.py                 starts FastAPI, health check, error handling
  config.py               settings from .env
  dependencies.py         creates the shared agent
  exceptions.py           clean error messages
  api/                    chat.py, products.py, imports.py   (HTTP routes)
  agent/
    agent.py              LangChain agent + Gemini
    mcp_tools.py          loads and calls the tools through MCP
    tools.py              the 12 tools (served by the MCP server)
    prompts.py            system prompt
    policies.py           reads config/policies.json
  services/               chat_service.py, product_service.py, import_service.py
  database/               connection.py, repositories.py (SQL), models.py
  schemas/                product.py, chat.py (input validation)
mcp_server/
  server.py               MCP server: used by the chatbot and other apps
frontend/
  app.py                  Streamlit entry point
  api_client.py           the only code that calls the API
  state.py, config.py
  pages/                  shopping_assistant.py, product_management.py
  components/             ui.py, forms.py
config/policies.json      store policies
database/                 SQL scripts
data/                     product CSVs, generate / validate / verify scripts
tests/                    pytest suite (test_mcp.py is new)
```

## The 12 tools

| Tool | Type | Does |
|---|---|---|
| `search_products` | read | search by words, category, brand, price, stock |
| `get_product` | read | one product's details |
| `list_categories` | read | categories |
| `get_policy` | read | returns, shipping, warranty, payments, contact |
| `create_product` | write | adds a product |
| `update_product` | write | changes or restores a product |
| `delete_product` | write | hides a product (does not erase it) |

## Orders, memory and deleting chats

- Customers place, view and cancel their own orders in chat (Cash on Delivery). Admins approve, reject and deliver on the Orders page.
- Pending -> Approved -> Delivered; Pending -> Rejected; Pending or Approved -> Cancelled. Rejecting or cancelling restores stock.
- Writes are saved as proposals in `pending_actions` (10 minutes, owner only, once).
- "My memories" shows what was saved, with delete buttons. A filter blocks obvious passwords and payment details; it cannot catch everything.
- Users can delete their own conversations.

The 12 tools: search_products, get_product, list_categories, get_policy, create_product, update_product, delete_product, place_order, view_orders, cancel_order, remember, forget.

Run once in the Supabase SQL Editor, in order: `product_changes.sql`, `pending_actions.sql`, `orders.sql`, `user_memories.sql`.

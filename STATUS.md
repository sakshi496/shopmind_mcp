# ShopMind AI - build status

The chatbot is now ONE LangChain agent with 7 tools (see README). RAG, embeddings and PDFs are gone.
The admin key is removed, and the chatbot calls its 7 tools through an MCP server.

| Part | State |
|---|---|
| Dataset, product API, CSV import, Product management page | open, no key |
| MCP server (`mcp_server/server.py`) | DONE |
| LangChain agent + 7 tools (search, details, categories, policy, add, change, hide) | DONE |
| Policies from `config/policies.json` | DONE |
| Change log (`product_changes`) | DONE. Run `database/product_changes.sql` once |
| Automated tests | 177 pass (real PostgreSQL, scripted fake Gemini) |
| Real Gemini | NOT yet run by the builder. Run `verify_gemini.py`, then `verify_chat.py` |

Suggested order:
1. `pip install -r requirements.txt`
2. Supabase SQL Editor: run `database/product_changes.sql`
3. `python data/scripts/verify_supabase.py`
4. `python data/scripts/verify_gemini.py`
5. `python data/scripts/verify_chat.py`   (needs the API's database; it cleans up after itself)
6. `uvicorn backend.main:app --port 8000`, then `streamlit run frontend/app.py`

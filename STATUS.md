# ShopMind AI - build status

Admin access, Confirm step, orders, delete conversations and memory are built.
Tests run on a local PostgreSQL with a fake Gemini. Not yet checked: real Supabase, real Gemini, clicking through the new screens.

## Orders, memory and deleting chats

- Customers place, view and cancel their own orders in chat (Cash on Delivery). Admins approve, reject and deliver on the Orders page.
- Pending -> Approved -> Delivered; Pending -> Rejected; Pending or Approved -> Cancelled. Rejecting or cancelling restores stock.
- Writes are saved as proposals in `pending_actions` (10 minutes, owner only, once).
- "My memories" shows what was saved, with delete buttons. A filter blocks obvious passwords and payment details; it cannot catch everything.
- Users can delete their own conversations.

The 12 tools: search_products, get_product, list_categories, get_policy, create_product, update_product, delete_product, place_order, view_orders, cancel_order, remember, forget.

Run once in the Supabase SQL Editor, in order: `product_changes.sql`, `pending_actions.sql`, `orders.sql`, `user_memories.sql`.

"""
frontend/config.py  --  ShopMind AI (Phase 8)

The frontend knows only WHERE the API is. It never sees the Supabase or Gemini
keys.
"""

import os

BACKEND_URL = os.environ.get("SHOPMIND_API_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT_SECONDS = 60          # chat answers can take a while
CHAT_TIMEOUT_SECONDS = 90

# Same names as database/seed.sql. Used for dropdowns.
CATEGORIES = [
    "Electronics", "Clothing", "Home & Kitchen",
    "Beauty & Personal Care", "Sports & Fitness", "Accessories",
]

STARTER_QUESTIONS = [
    "Show me headphones under ₹3000",
    "What is your return policy?",
    "Set the price of PRD-001 to ₹2499",
    "Add a new product to the store",
]

"""
backend/dependencies.py  --  ShopMind AI

Creates the shared agent once. Routes receive it through FastAPI's Depends(), so
tests can swap in a fake model with app.dependency_overrides and never call Gemini.
"""

from functools import lru_cache

from backend.agent.agent import ShopAgent


@lru_cache
def get_agent() -> ShopAgent:
    return ShopAgent()

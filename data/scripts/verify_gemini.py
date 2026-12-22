"""
verify_gemini.py  --  ShopMind AI

Checks your REAL Gemini setup through LangChain. Makes 2 small API calls.

Run from the project root (after adding GEMINI_API_KEY to .env):
    python data/scripts/verify_gemini.py
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from langchain_core.tools import tool  # noqa: E402

from backend.agent.agent import _build_model, _translate_error  # noqa: E402
from backend.config import get_settings  # noqa: E402

failures = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"  {'PASS' if ok else 'FAIL':<5} {label}" + (f"  ({detail})" if detail else ""))


@tool
def get_policy(topic: str) -> str:
    """Read the store policy for a topic such as returns or shipping."""
    return "policy text"


def main() -> int:
    settings = get_settings()
    print("ShopMind AI: Gemini check")
    print("=" * 60)
    check("GEMINI_API_KEY is set", settings.gemini_api_key is not None, "add it to .env" if settings.gemini_api_key is None else "")
    if settings.gemini_api_key is None:
        return 1
    print(f"        chat model : {settings.gemini_chat_model}")

    try:
        model = _build_model()
        reply = model.invoke("Reply with exactly one word: OK")
        check("the model answers", bool(reply.text.strip()), reply.text.strip()[:40])
    except Exception as exc:  # noqa: BLE001
        problem = _translate_error(exc).message
        check("the model answers", False, problem)
        print(f"        raw error: {str(exc)[:200]}")
        print("        Check GEMINI_API_KEY and GEMINI_CHAT_MODEL in .env (your key's models are listed at https://aistudio.google.com).")
        return 1

    try:
        asked = model.bind_tools([get_policy]).invoke("What is the return policy? Use the tool.")
        calls = asked.tool_calls
        check("the model can call tools (needed for the chatbot)", bool(calls) and calls[0]["name"] == "get_policy",
              f"called {[c['name'] for c in calls]}")
    except Exception as exc:  # noqa: BLE001
        check("the model can call tools (needed for the chatbot)", False, str(exc)[:120])

    print("=" * 60)
    print("Gemini is ready." if not failures else f"{failures} check(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

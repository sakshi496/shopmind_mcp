"""
backend/agent/policies.py  --  ShopMind AI

Store policies come from ONE file: config/policies.json. No embeddings, no
vector search. The file is small, so the assistant reads the whole section it
needs and answers from it. To change a policy, edit the file and restart.
"""

import json
from functools import lru_cache
from typing import Any

from backend.config import PROJECT_ROOT

POLICY_FILE = PROJECT_ROOT / "config" / "policies.json"

# what the assistant may ask for  ->  key inside policies.json
TOPICS: dict[str, str] = {
    "returns": "return_refund",
    "shipping": "shipping",
    "warranty": "warranty",
    "payments": "payment_faqs",
    "contact": "company",
}


@lru_cache
def load_policies() -> dict[str, Any]:
    with POLICY_FILE.open(encoding="utf-8") as handle:
        return json.load(handle)


def _lines(value: Any, indent: str = "") -> list[str]:
    """Turn any JSON piece (text, list, question/answer pair, nested object) into plain lines."""
    if isinstance(value, str):
        return [f"{indent}{value}"]
    if isinstance(value, list):
        lines: list[str] = []
        for item in value:
            if isinstance(item, dict) and {"question", "answer"} <= item.keys():
                lines.append(f"{indent}Q: {item['question']}")
                lines.append(f"{indent}A: {item['answer']}")
            elif isinstance(item, str):
                lines.append(f"{indent}- {item}")
            else:
                lines.extend(_lines(item, indent))
        return lines
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            if key in {"title", "heading"}:
                continue
            if isinstance(item, (str, int, float)):
                lines.append(f"{indent}{key.replace('_', ' ')}: {item}")
            else:
                lines.append(f"{indent}{key.replace('_', ' ')}:")
                lines.extend(_lines(item, indent + "  "))
        return lines
    return [f"{indent}{value}"]


def get_policy_text(topic: str) -> str:
    """The full text of one policy section, or a helpful message if the topic is unknown."""
    key = TOPICS.get((topic or "").strip().lower())
    if key is None:
        return f"Unknown policy topic. Choose one of: {', '.join(TOPICS)}."
    section = load_policies().get(key)
    if not section:
        return "That policy section is not available."

    title = section.get("title") if isinstance(section, dict) else None
    lines = [title or key.replace("_", " ").title()]
    if isinstance(section, dict):
        if section.get("summary"):
            lines.append(section["summary"])
        for sub in section.get("subsections", []):
            lines.append("")
            lines.append(f"## {sub.get('heading', '')}")
            lines.extend(_lines(sub["items"] if "items" in sub else {k: v for k, v in sub.items() if k != "heading"}))
        if "faqs" in section:
            lines.append("")
            lines.extend(_lines(section["faqs"]))
        if key == "company":
            lines = ["Store contact details"] + _lines(section)
    return "\n".join(lines)

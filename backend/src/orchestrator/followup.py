"""
Follow-up questions: "and in 2023?" means nothing to a search index.

Before routing, a question that leans on the conversation is rewritten so it stands on
its own. Without a model the last question is searched together with the new one.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from src.core.logger import get_logger

logger = get_logger(__name__)

_LEANS = re.compile(
    r"^\s*(?:and|but|so|also|then|or|what about|how about|same|why|how so|which one|who|when|where|really|ok(?:ay)?,?|what if)\b"
    r"|\b(?:it|its|they|them|their|this|that|these|those|he|she|his|her|one|ones|there|the (?:same|other|second|first|last|latter|former|above|previous)|instead|else)\b", re.I)

PROMPT = """Rewrite the last question so it can be understood without the conversation. Keep its meaning, its language and every specific term.
Fill in what "it", "they", "that year" and the like refer to. If it already stands on its own, return it unchanged.
Return ONLY the question.

Conversation:
{history}

Last question: {query}"""


def leans_on_history(query: str, history: Optional[List[Dict[str, str]]]) -> bool:
    if not any(m.get("role") == "user" for m in history or []):
        return False
    return len(query.split()) <= 4 or bool(_LEANS.search(query))


async def standalone(query: str, history: Optional[List[Dict[str, str]]], llm: Any = None, usage=None) -> str:
    if not leans_on_history(query, history):
        return query
    last = next(str(m["content"]) for m in reversed(history or []) if m.get("role") == "user")
    if llm is not None:
        lines = [f"{'User' if m.get('role') == 'user' else 'Assistant'}: {str(m.get('content', ''))[:500]}" for m in (history or [])[-6:]]
        try:
            out = await llm.generate(PROMPT.replace("{query}", query).replace("{history}", "\n".join(lines)),
                                     max_tokens=160, temperature=0.0, fast=True, usage=usage)
            out = re.sub(r"\s+", " ", out).strip().strip('"')
            # A usable rewrite is one line, a sane length, and shares a word with what was asked before or now.
            words = set(re.findall(r"[a-z0-9]{3,}", out.lower()))
            if 0 < len(out) <= 400 and words & set(re.findall(r"[a-z0-9]{3,}", (last + " " + query).lower())):
                return out
        except Exception as exc:
            logger.warning("Follow-up rewrite failed; searching with the last question added", error=str(exc)[:200])
    return f"{last.rstrip('?. ')}: {query}"

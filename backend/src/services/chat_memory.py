"""Database-backed chat sessions and messages."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, desc, select

from src.infrastructure.database import ChatMessage, ChatSession, session_scope


def _uuid_or_none(value: Optional[str]) -> Optional[uuid.UUID]:
    try:
        return uuid.UUID(value) if value else None
    except (ValueError, TypeError):
        return None


class ChatMemory:
    async def ensure_session(self, session_id: str, user_id: Optional[str] = None, tenant_id: Optional[str] = None,
                             title: Optional[str] = None) -> None:
        async with session_scope() as db:
            existing = await db.get(ChatSession, session_id)
            if existing is None:
                db.add(ChatSession(id=session_id, user_id=_uuid_or_none(user_id), tenant_id=tenant_id, title=title))

    async def add_message(self, session_id: str, role: str, content: str, user_id: Optional[str] = None,
                          metadata: Optional[Dict[str, Any]] = None) -> str:
        await self.ensure_session(session_id, user_id, title=content[:80] if role == "user" else None)
        message_id = uuid.uuid4()
        async with session_scope() as db:
            db.add(ChatMessage(id=message_id, session_id=session_id, role=role, content=content,
                               message_metadata=metadata or {}))
            session = await db.get(ChatSession, session_id)
            if session is not None and not session.title and role == "user":
                session.title = content[:80]
        return str(message_id)

    async def get_history(self, session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        async with session_scope() as db:
            rows = (await db.execute(
                select(ChatMessage).where(ChatMessage.session_id == session_id)
                .order_by(desc(ChatMessage.created_at)).limit(limit)
            )).scalars().all()
        rows = list(reversed(rows))
        return [{
            "id": str(m.id), "role": m.role, "content": m.content,
            "timestamp": m.created_at.isoformat() if m.created_at else None, "metadata": m.message_metadata or {},
        } for m in rows]

    async def get_context_messages(self, session_id: str, limit: int = 10) -> List[Dict[str, str]]:
        history = await self.get_history(session_id, limit=limit)
        return [{"role": m["role"], "content": m["content"]} for m in history]

    async def revise(self, session_id: str, message_id: str, content: str, claims: List[Dict[str, Any]], summary: Dict[str, Any]) -> bool:
        """Save a corrected answer. What the model first wrote is kept beside it."""
        async with session_scope() as db:
            msg = await db.get(ChatMessage, _uuid_or_none(message_id)) if _uuid_or_none(message_id) else None
            if msg is None or msg.session_id != session_id or msg.role != "assistant":
                return False
            meta = dict(msg.message_metadata or {})
            meta.setdefault("first_text", msg.content)
            meta.update(claims=claims, summary=summary)
            msg.content, msg.message_metadata = content, meta
        return True

    async def owns(self, session_id: str, user_id: Optional[str]) -> bool:
        """True when this person may read, continue or clear the session. A new session belongs to whoever starts it."""
        async with session_scope() as db:
            session = await db.get(ChatSession, session_id)
        return session is None or self.session_owner_ok(session, user_id)

    async def clear(self, session_id: str) -> None:
        async with session_scope() as db:
            await db.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))

    async def list_sessions(self, user_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        async with session_scope() as db:
            q = select(ChatSession).order_by(desc(ChatSession.updated_at)).limit(limit)
            uid = _uuid_or_none(user_id)
            q = q.where(ChatSession.user_id == uid) if uid is not None else q.where(ChatSession.user_id.is_(None))
            rows = (await db.execute(q)).scalars().all()
            ids = [s.id for s in rows]
            last: Dict[str, Any] = {}
            if ids:
                for sid, meta in (await db.execute(
                    select(ChatMessage.session_id, ChatMessage.message_metadata)
                    .where(ChatMessage.session_id.in_(ids), ChatMessage.role == "assistant").order_by(ChatMessage.created_at)
                )).all():
                    last[sid] = (meta or {}).get("summary")
        return [{"id": s.id, "title": s.title, "summary": last.get(s.id), "created_at": s.created_at.isoformat() if s.created_at else None,
                 "updated_at": s.updated_at.isoformat() if s.updated_at else None} for s in rows]

    def session_owner_ok(self, session: ChatSession, user_id: Optional[str]) -> bool:
        if session.user_id is None:
            return True
        return str(session.user_id) == (user_id or "")


_default: Optional[ChatMemory] = None


def get_chat_memory() -> ChatMemory:
    global _default
    if _default is None:
        _default = ChatMemory()
    return _default

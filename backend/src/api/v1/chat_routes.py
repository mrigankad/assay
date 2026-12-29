"""
Chat endpoints.

POST /chat            – SSE stream (default) or JSON answer
GET  /chat/sessions   – list sessions
GET  /chat/history/{session_id}
DELETE /chat/history/{session_id}
POST /chat/check           – check a draft against the documents (SSE)
PUT  /chat/history/{session_id}/{message_id} – save a corrected answer
POST /chat/feedback
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.contracts import Answer, ErrorEvent, RetrievalFilters, StreamEvent
from src.core.config import settings
from src.core.dependency_injection import ChatUser, RateLimited
from src.core.logger import get_logger
from src.infrastructure.database import Feedback, session_scope
from src.orchestrator import get_engine
from src.orchestrator.claims import summarize
from src.services.chat_memory import get_chat_memory

router = APIRouter()
logger = get_logger(__name__)


class ChatMessageIn(BaseModel):
    role: str
    content: str
    timestamp: Optional[datetime] = None


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=10000)
    session_id: Optional[str] = None
    chat_history: Optional[List[ChatMessageIn]] = Field(default=None, description="Overrides stored history when given")
    stream: bool = True
    use_rag: bool = True
    document_ids: Optional[List[str]] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    reasoning_effort: str = Field(default="low", pattern="^(minimal|low|medium)$")
    careful: Optional[bool] = Field(default=None, description="True: careful reading. False: one quick search. Empty: the server default")
    backend: Optional[str] = Field(default=None, description="Override KNOWLEDGE_BACKEND for this request")
    use_web: bool = Field(default=False, description="Also search the web for this question (needs WEB_MODE=ask or auto)")


class CheckRequest(BaseModel):
    text: str = Field(..., min_length=12, max_length=20000)
    session_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    backend: Optional[str] = None


class ReviseRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=60000)
    claims: List[dict] = Field(default_factory=list, max_length=60)


class ChatResponse(BaseModel):
    response: str
    session_id: str
    sources: List[dict] = []
    evidence: List[dict] = []
    citations: List[dict] = []
    claims: List[dict] = []
    usage: dict = {}
    route: str = "rag_pipeline"
    intent: str = "KNOWLEDGE"
    confidence: str = "medium"
    answer_id: Optional[str] = None
    trace_id: Optional[str] = None
    latency_ms: float = 0.0
    warnings: List[str] = []


class FeedbackRequest(BaseModel):
    trace_id: Optional[str] = None
    message_id: Optional[str] = None
    rating: int = Field(..., ge=-1, le=1)
    comment: Optional[str] = Field(default=None, max_length=2000)


_engines: Dict[str, Any] = {}


def _engine_for(backend: Optional[str]):
    """Engine bound to a non-default backend (cached per backend name)."""
    if backend and backend != settings.knowledge_backend:
        if backend not in _engines:
            from src.knowledge import get_knowledge_adapter
            from src.orchestrator.engine import RetrievalEngine
            from src.services.traces import persist_trace
            _engines[backend] = RetrievalEngine(adapter=get_knowledge_adapter(backend), trace_sink=persist_trace)
        return _engines[backend]
    return get_engine()


def reset_engine_cache() -> None:
    _engines.clear()


async def _has_documents() -> bool:
    if settings.knowledge_backend != "local":
        return True
    try:
        from src.infrastructure.vector_store import get_qdrant_store
        return (await get_qdrant_store().count_all_modes()) > 0
    except Exception:
        return True


async def _require_owner(session_id: str, user) -> None:
    # 404, not 403: do not confirm that someone else's session exists
    if not await get_chat_memory().owns(session_id, user.user_id if user else None):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")


async def _run(request: ChatRequest, user, session_id: str,
               on_answer: Optional[Callable[[Answer], None]] = None) -> AsyncGenerator[StreamEvent, None]:
    memory = get_chat_memory()
    user_id = user.user_id if user else None
    history: List[Dict[str, str]]
    if request.chat_history is not None:
        history = [{"role": m.role, "content": m.content} for m in request.chat_history]
    else:
        history = await memory.get_context_messages(session_id, limit=10)
    await memory.add_message(session_id, "user", request.query, user_id)

    from src.core.access import access_filters_for
    filters = access_filters_for(user)                 # derived from the verified token, never from the client
    filters.document_ids = request.document_ids or None
    engine = _engine_for(request.backend)
    got: List[Answer] = []
    yield StreamEvent(event="start", data=session_id)
    async for event in engine.answer_stream(
        request.query, session_id=session_id, user_id=user_id, tenant_id=user.tenant_id if user else None,
        chat_history=history, filters=filters,
        use_rag=request.use_rag, top_k=request.top_k, reasoning_effort=request.reasoning_effort,
        has_documents=await _has_documents(), use_web=bool(request.use_web and user is not None),  # no web for anonymous chat
        on_answer=got.append, careful=request.careful,
    ):
        yield event
    answer: Optional[Answer] = got[0] if got else None
    if answer is not None:
        if on_answer is not None:
            on_answer(answer)
        message_id = await _remember(session_id, answer, user_id)
        yield StreamEvent(event="metadata", data={"message_id": message_id, "session_id": session_id,
                                                  "route": answer.route, "trace_id": answer.trace_id,
                                                  "intent": answer.intent.value, "confidence": answer.confidence.value})


async def _remember(session_id: str, answer: Answer, user_id: Optional[str]) -> str:
    return await get_chat_memory().add_message(
        session_id, "assistant", answer.text, user_id,
        metadata={"sources": [e.to_legacy_source() for e in answer.evidence], "evidence": [e.model_dump(mode="json") for e in answer.evidence],
                  "trace_id": answer.trace_id, "intent": answer.intent.value, "confidence": answer.confidence.value,
                  "citations": [c.model_dump() for c in answer.citations], "answer_id": answer.answer_id,
                  "claims": answer.claims, "summary": summarize(answer.claims) if answer.claims else None,
                  "warnings": answer.warnings, "latency_ms": answer.latency_ms, "kind": "draft" if answer.route == "draft" else "answer"},
    )


async def _check(request: CheckRequest, user, session_id: str) -> AsyncGenerator[StreamEvent, None]:
    from src.core.access import access_filters_for
    filters = access_filters_for(user)
    filters.document_ids = request.document_ids or None
    user_id = user.user_id if user else None
    first = " ".join(request.text.split())
    await get_chat_memory().add_message(session_id, "user", f"Check: {first[:70]}{'...' if len(first) > 70 else ''}", user_id)
    yield StreamEvent(event="start", data=session_id)
    got: List[Answer] = []
    async for event in _engine_for(request.backend).check_stream(request.text, filters=filters, session_id=session_id, user_id=user_id,
                                                                 tenant_id=user.tenant_id if user else None, on_answer=got.append):
        yield event
    if got:
        message_id = await _remember(session_id, got[0], user_id)
        yield StreamEvent(event="metadata", data={"message_id": message_id, "session_id": session_id, "route": "draft",
                                                  "trace_id": got[0].trace_id, "confidence": got[0].confidence.value})


async def _sse(events: AsyncGenerator[StreamEvent, None]) -> AsyncGenerator[str, None]:
    try:
        async for event in events:
            yield event.to_sse()
    except Exception as exc:
        logger.exception("Streaming failure", error=str(exc))
        yield ErrorEvent(message=str(exc)).to_stream().to_sse()


def _sse_headers(session_id: str) -> Dict[str, str]:
    return {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no", "X-Session-ID": session_id}


@router.post("/check")
async def check(request: CheckRequest, user: ChatUser, _: RateLimited = None):
    """Paste a text and have every sentence checked against the documents."""
    session_id = request.session_id or f"session_{uuid.uuid4().hex[:16]}"
    await _require_owner(session_id, user)
    return StreamingResponse(_sse(_check(request, user, session_id)), media_type="text/event-stream", headers=_sse_headers(session_id))


@router.post("")
async def chat(request: ChatRequest, http_request: Request, user: ChatUser, _: RateLimited = None):
    session_id = request.session_id or f"session_{uuid.uuid4().hex[:16]}"
    await _require_owner(session_id, user)
    logger.info("Chat request", session_id=session_id, stream=request.stream, use_rag=request.use_rag,
                user_id=user.user_id if user else "anonymous", query_len=len(request.query))
    if request.stream:
        return StreamingResponse(
            _sse(_run(request, user, session_id)), media_type="text/event-stream", headers=_sse_headers(session_id))
    error: Optional[str] = None
    got: List[Answer] = []
    async for event in _run(request, user, session_id, on_answer=got.append):
        if event.event == "error":
            error = str(event.data)
    final = got[0] if got else None
    if final is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, error or "No answer produced")
    return ChatResponse(
        response=final.text, session_id=session_id, sources=[e.to_legacy_source() for e in final.evidence],
        evidence=[e.model_dump() for e in final.evidence], citations=[c.model_dump() for c in final.citations], claims=final.claims,
        usage=final.usage, route=final.route, intent=final.intent.value, confidence=final.confidence.value,
        answer_id=final.answer_id, trace_id=final.trace_id, latency_ms=final.latency_ms, warnings=final.warnings,
    )


@router.get("/sessions")
async def list_sessions(user: ChatUser, limit: int = 50):
    return {"sessions": await get_chat_memory().list_sessions(user.user_id if user else None, limit=limit)}


@router.get("/history/{session_id}")
async def get_history(session_id: str, user: ChatUser, limit: int = 100):
    await _require_owner(session_id, user)
    return {"session_id": session_id, "messages": await get_chat_memory().get_history(session_id, limit=limit)}


@router.put("/history/{session_id}/{message_id}")
async def revise(session_id: str, message_id: str, request: ReviseRequest, user: ChatUser):
    """Save an answer after sentences were corrected, so follow-up questions build on the corrected text."""
    await _require_owner(session_id, user)
    known = {"supported", "partial", "uncited", "overstated", "unsupported", "contradicted"}
    if any(c.get("status") not in known for c in request.claims):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown claim status")
    summary = summarize(request.claims)
    if not await get_chat_memory().revise(session_id, message_id, request.text, request.claims, summary):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return {"status": "saved", "summary": summary}


@router.delete("/history/{session_id}")
async def clear_history(session_id: str, user: ChatUser):
    await _require_owner(session_id, user)
    await get_chat_memory().clear(session_id)
    return {"status": "cleared", "session_id": session_id}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def feedback(request: FeedbackRequest, user: ChatUser):
    async with session_scope() as db:
        row = Feedback(trace_id=request.trace_id, message_id=request.message_id,
                       user_id=user.user_id if user else None, rating=request.rating, comment=request.comment)
        db.add(row)
        await db.flush()
        fid = str(row.id)
    return {"status": "recorded", "feedback_id": fid}

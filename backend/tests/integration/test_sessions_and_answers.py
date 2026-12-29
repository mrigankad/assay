"""One person must never get another person's answer, or read their session."""

import asyncio

import pytest


@pytest.mark.asyncio
async def test_two_people_asking_at_once_get_their_own_answers(services):
    from src.contracts import Answer, Intent
    from src.orchestrator import RetrievalEngine
    from src.orchestrator.engine import set_engine
    from src.api.v1.chat_routes import ChatRequest, _run

    class Slow(RetrievalEngine):
        async def answer_stream(self, query, on_answer=None, **_):
            await asyncio.sleep(0.05 if "ANNA" in query else 0.01)
            on_answer(Answer(answer_id=query, text=f"answer for {query}", intent=Intent.CHAT))
            await asyncio.sleep(0.05)
            return
            yield

    set_engine(Slow())

    async def ask(name):
        got = []
        async for _ in _run(ChatRequest(query=name), None, f"s_{name}", on_answer=got.append):
            pass
        return got[0].text
    assert await asyncio.gather(ask("ANNA"), ask("BEN")) == ["answer for ANNA", "answer for BEN"]


@pytest.mark.asyncio
async def test_sessions_belong_to_their_owner(services):
    import uuid
    from src.services.chat_memory import get_chat_memory
    m, anna, ben = get_chat_memory(), str(uuid.uuid4()), str(uuid.uuid4())
    await m.ensure_session("s_anna", anna, title="Anna's")
    await m.ensure_session("s_open", None, title="Open")
    assert await m.owns("s_anna", anna) and not await m.owns("s_anna", ben) and not await m.owns("s_anna", None)
    assert await m.owns("brand_new", ben)
    assert "s_anna" not in {s["id"] for s in await m.list_sessions(None)}

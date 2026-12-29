"""
RetrievalEngine: the one entry point the API uses.

    route → plan → execute (parallel retrieval) → evidence → synthesize once → trace

``answer_stream`` yields ``StreamEvent`` objects (progress / evidence / answer_delta / done / error)
and ``answer`` collects the same into an ``Answer``.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from src.contracts import (
    Answer, AnswerBlock, AnswerDeltaEvent, Confidence, DoneEvent, ErrorEvent, EvidenceEvent, Intent, ProgressEvent,
    QueryPlan, RetrievalFilters, RetrievalRequest, StreamEvent, TraceRecord, WarningEvent,
)
from src.core.config import settings
from src.core.logger import get_logger
from src.core.telemetry import set_span_attributes, trace_span
from src.knowledge import KnowledgeAdapter, get_knowledge_adapter
from src.services.llm.llm_service import LLMUsage, LLMService, get_llm_service

from .executor import ExecutionResult, PlanExecutor
from .planner import QueryPlanner
from .router import QueryRouter, RouteDecision
from .claims import check_claims, summarize
from .followup import standalone
from .second_reader import second_reading
from .synthesizer import Synthesizer, assess_confidence, resolve_citations

logger = get_logger(__name__)


class RetrievalEngine:
    def __init__(
        self,
        llm: Optional[LLMService] = None,
        adapter: Optional[KnowledgeAdapter] = None,
        router: Optional[QueryRouter] = None,
        planner: Optional[QueryPlanner] = None,
        executor: Optional[PlanExecutor] = None,
        synthesizer: Optional[Synthesizer] = None,
        trace_sink=None,
        verifier: Any = None,
    ):
        self._verifier = verifier or llm      # None: the "verifier" role decides
        self._llm = llm
        self._adapter = adapter
        self.router = router or QueryRouter(llm=llm)
        self.planner = planner or QueryPlanner(llm=llm)
        self.executor = executor or PlanExecutor(adapter=adapter)
        self.synthesizer = synthesizer or Synthesizer(llm=llm)
        self.trace_sink = trace_sink   # async callable(TraceRecord) → None
        self._guardrails = None

    @property
    def llm(self) -> LLMService:
        if self._llm is None:
            self._llm = get_llm_service()
        return self._llm

    @property
    def verifier(self) -> Any:
        """The second reader's model."""
        if self._verifier is None:
            from src.services.llm.llm_service import get_role_llm
            self._verifier = get_role_llm("verifier")
        return self._verifier

    @property
    def adapter(self) -> KnowledgeAdapter:
        if self._adapter is None:
            self._adapter = get_knowledge_adapter()
        return self._adapter

    # ── guardrails ─────────────────────────────────────────────────────

    async def _check_input(self, query: str) -> Optional[str]:
        if not settings.guardrails_enabled or not settings.input_guardrails:
            return None
        try:
            if self._guardrails is None:
                from src.services.llm.guardrails_service import GuardrailsService
                self._guardrails = GuardrailsService()
            result = await self._guardrails.check_input(query)
            if getattr(result, "result", None) and str(result.result).lower().endswith("blocked"):
                return getattr(result, "message", None) or "Request blocked by input guardrails"
        except Exception as exc:  # guardrails must never break answering
            logger.debug("Guardrail check skipped", error=str(exc))
        return None

    # ── main streaming flow ────────────────────────────────────────────

    async def answer_stream(
        self,
        query: str,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
        filters: Optional[RetrievalFilters] = None,
        use_rag: bool = True,
        top_k: Optional[int] = None,
        reasoning_effort: str = "low",
        has_documents: bool = True,
        use_web: bool = False,
        on_answer: Optional[Callable[[Answer], None]] = None,
        careful: Optional[bool] = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Streams events. ``on_answer`` receives the finished Answer. The engine is shared by everyone who is
        asking, so the answer is handed to the caller and never kept on the engine."""
        started = time.perf_counter()
        trace_id = f"tr_{uuid.uuid4().hex[:12]}"
        answer_id = f"a_{uuid.uuid4().hex[:12]}"
        usage = LLMUsage()
        filters = filters or RetrievalFilters()
        if tenant_id and not filters.tenant_id and not filters.principals and settings.acl_tenant_scoping:
            filters.tenant_id = tenant_id
        text_parts: List[str] = []
        execution: Optional[ExecutionResult] = None
        plan: Optional[QueryPlan] = None
        decision: Optional[RouteDecision] = None
        intent = Intent.KNOWLEDGE
        confidence = Confidence.LOW
        warnings: List[str] = []
        citations = []
        claims: List[dict] = []
        blocks: List[AnswerBlock] = []

        with trace_span("assay.answer", {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "assay",
                                           "assay.trace_id": trace_id, "assay.session_id": session_id or "",
                                           "assay.backend": self.adapter.name}) as root_span:
          try:
            yield ProgressEvent(stage="understanding", label="Understanding question").to_stream()
            blocked = await self._check_input(query)
            if blocked:
                yield ErrorEvent(message=blocked, code="guardrail_blocked").to_stream()
                return

            asked = query
            if use_rag and chat_history:
                query = await standalone(asked, chat_history, self.llm, usage=usage)
                if query != asked:
                    yield ProgressEvent(stage="understanding", label=f"Searching for: {query}", detail={"rewritten": query}).to_stream()

            # 1. Route
            data_available = False
            try:
                data_available = self.executor.data_service.available
            except Exception:
                data_available = False
            with trace_span("assay.route") as route_span:
                if use_rag:
                    decision = await self.router.route(query, has_documents=has_documents, usage=usage, data_available=data_available)
                else:
                    decision = RouteDecision(Intent.CHAT, 1.0, "RAG disabled by request", "chat")
                set_span_attributes(route_span, {"assay.intent": decision.intent.value, "assay.route_method": decision.method,
                                                 "assay.query_type": decision.query_type, "assay.route_confidence": decision.confidence})
            intent = decision.intent
            yield ProgressEvent(stage="routing", label=f"Route: {intent.value.lower()}",
                                detail={"confidence": decision.confidence, "reason": decision.reason}).to_stream()

            if intent == Intent.ACTION:
                msg = "I can't perform actions such as sending, deleting or scheduling. I can answer questions from your documents."
                text_parts.append(msg)
                yield AnswerDeltaEvent(text=msg).to_stream()
                confidence = Confidence.HIGH
            elif intent == Intent.CLARIFICATION:
                plan = await self.planner.plan(query, decision, usage=usage)
                msg = plan.clarification_question or "Could you give me a bit more detail?"
                text_parts.append(msg)
                yield AnswerDeltaEvent(text=msg).to_stream()
                confidence = Confidence.MEDIUM
            elif intent == Intent.CHAT:
                plan = QueryPlan(intent=Intent.CHAT, query_type="chat", synthesis_strategy="direct", reasoning=decision.reason)
                yield ProgressEvent(stage="synthesizing", label="Replying").to_stream()
                async for token in self.synthesizer.chat_stream(query, chat_history, usage=usage):
                    text_parts.append(token)
                    yield AnswerDeltaEvent(text=token).to_stream()
                confidence = Confidence.HIGH
            elif not has_documents and not use_web and self.adapter.name == "local" and intent == Intent.KNOWLEDGE:
                msg = ("No documents have been indexed yet, so I can't answer this from your knowledge base. "
                       "Upload a document first (Documents page) and ask again once it shows as completed.")
                text_parts.append(msg)
                yield AnswerDeltaEvent(text=msg).to_stream()
                confidence = Confidence.LOW
            else:
                # 2. Plan
                caps = self.adapter.capabilities()
                # Careful reading finds its own way to every figure it needs, so the question is not split up first.
                go_careful = (settings.careful_reading if careful is None else careful) and intent == Intent.KNOWLEDGE and not caps.query_planning
                plan = await self.planner.plan(query, decision, backend_plans_itself=caps.query_planning or go_careful, usage=usage)
                if plan.needs_clarification and plan.clarification_question:
                    text_parts.append(plan.clarification_question)
                    yield AnswerDeltaEvent(text=plan.clarification_question).to_stream()
                    confidence = Confidence.MEDIUM
                else:
                    if plan.is_multi_hop:
                        yield ProgressEvent(stage="planning", label=f"Breaking the question into {len(plan.steps)} parts",
                                            detail={"sub_questions": [s.goal for s in plan.steps]}).to_stream()
                    # 3. Execute
                    if any(s.tool == "data.query" for s in plan.steps):
                        yield ProgressEvent(stage="querying_data", label="Querying live data").to_stream()
                    if any(s.tool == "knowledge.retrieve" for s in plan.steps):
                        yield ProgressEvent(stage="retrieving", label="Finding the right pages" if go_careful else "Searching your documents").to_stream()
                    with trace_span("assay.retrieve", {"gen_ai.operation.name": "retrieval", "assay.steps": len(plan.steps),
                                                        "assay.multi_hop": plan.is_multi_hop}) as retrieve_span:
                        if use_web:
                            yield ProgressEvent(stage="retrieving", label="Searching the web").to_stream()
                        if go_careful:
                            execution = await self.executor.execute_careful(query, self.llm, filters=filters, usage=usage, use_web=use_web)
                        else:
                            execution = await self.executor.execute(
                                plan, filters=filters, top_k=top_k, reasoning_effort=reasoning_effort, usage=usage,
                                use_web=use_web, query=query,
                            )
                        set_span_attributes(retrieve_span, {
                            "assay.evidence_count": len(execution.evidence), "assay.data_results": len(execution.data_results),
                            "assay.tool_calls": [f"{t.tool}:{t.status}:{t.latency_ms}" for t in execution.tool_calls],
                            "assay.chunk_ids": [c.id for c in execution.chunks],
                            "assay.rerank_scores": [round(c.rerank_score, 3) for c in execution.chunks if c.rerank_score is not None],
                        })
                    warnings.extend(execution.warnings)
                    for w in execution.warnings:
                        yield WarningEvent(message=w).to_stream()
                    for block in execution.blocks:
                        blocks.append(AnswerBlock(type=block["type"], data=block["data"]))
                        yield StreamEvent(event=block["type"], data=block["data"])

                    if execution.is_empty and execution.clarification:
                        msg = execution.clarification
                        text_parts.append(msg)
                        yield AnswerDeltaEvent(text=msg).to_stream()
                        confidence = Confidence.MEDIUM
                    elif execution.is_empty:
                        yield ProgressEvent(stage="found_sources", label="No relevant sources found").to_stream()
                        msg = ("I couldn't find anything in the indexed documents that answers this. "
                               "Try rephrasing, or check that the relevant document has been uploaded and processed.")
                        text_parts.append(msg)
                        yield AnswerDeltaEvent(text=msg).to_stream()
                        confidence = Confidence.LOW
                    else:
                        yield ProgressEvent(stage="found_sources", label=f"Looked over {execution.seen} passages, read {len(execution.evidence)}" if execution.seen
                                            else f"Found {len(execution.evidence)} relevant passages",
                                            detail={"count": len(execution.evidence), "seen": execution.seen, "searches": execution.searches}).to_stream()
                        yield EvidenceEvent(evidence=[e.model_dump() for e in execution.evidence]).to_stream()
                        # legacy event for the existing UI
                        yield StreamEvent(event="sources", data=[e.to_legacy_source() for e in execution.evidence])

                        # 4. Synthesize once
                        yield ProgressEvent(stage="synthesizing", label="Writing answer").to_stream()
                        with trace_span("assay.synthesize", {"gen_ai.operation.name": "chat", "gen_ai.request.model": self.llm.model,
                                                              "assay.strategy": plan.synthesis_strategy}) as synth_span:
                            async for token in self.synthesizer.stream(query, execution.context, plan.synthesis_strategy,
                                                                       chat_history, usage=usage):
                                text_parts.append(token)
                                yield AnswerDeltaEvent(text=token).to_stream()
                            set_span_attributes(synth_span, {"gen_ai.usage.input_tokens": usage.prompt_tokens,
                                                             "gen_ai.usage.output_tokens": usage.completion_tokens})
                        raw = "".join(text_parts)
                        cleaned, citations = resolve_citations(raw, execution.evidence)
                        claims = check_claims(cleaned, execution.evidence, execution.context)
                        if claims:
                            yield StreamEvent(event="claims", data={"claims": claims, "summary": summarize(claims), "final": not settings.second_reader,
                                                                    **({"text": cleaned} if cleaned != raw else {})})
                            if settings.second_reader:
                                yield ProgressEvent(stage="verifying", label="Second reader is checking each sentence").to_stream()
                                with trace_span("assay.verify", {"assay.claims": len(claims)}):
                                    claims = await second_reading(claims, execution.evidence, execution.context, self.verifier, usage=usage)
                                yield StreamEvent(event="claims", data={"claims": claims, "summary": summarize(claims), "final": True})
                        confidence = assess_confidence(execution.evidence, citations, cleaned, claims)
                        if cleaned != raw:
                            text_parts = [cleaned]
                            warnings.append("Removed citations that did not match any evidence")

            final_text = "".join(text_parts)
            latency = round((time.perf_counter() - started) * 1000, 1)
            trace = TraceRecord(
                trace_id=trace_id, session_id=session_id, user_id=user_id, tenant_id=tenant_id, query=asked,
                intent=intent, plan=plan, tool_calls=execution.tool_calls if execution else [],
                evidence_count=len(execution.evidence) if execution else 0, total_latency_ms=latency,
                prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens, confidence=confidence,
                model=self.llm.model, extra={"route_method": decision.method if decision else None,
                                             "backend": self.adapter.name, "warnings": warnings, "answer_id": answer_id,
                                             "citations": [c.model_dump() for c in citations], "claims": claims,
                                             "searched_for": query if query != asked else None,
                                             "searches": execution.searches if execution else []},
            )
            await self._emit_trace(trace)
            set_span_attributes(root_span, {"assay.intent": intent.value, "assay.confidence": confidence.value,
                                            "assay.latency_ms": latency, "assay.evidence_count": trace.evidence_count,
                                            "gen_ai.usage.input_tokens": usage.prompt_tokens, "gen_ai.usage.output_tokens": usage.completion_tokens})
            answer = Answer(
                answer_id=answer_id, session_id=session_id, text=final_text, intent=intent, confidence=confidence,
                blocks=blocks, evidence=execution.evidence if execution else [], citations=citations, claims=claims, latency_ms=latency,
                trace_id=trace_id, route="rag_pipeline" if execution else intent.value.lower(), usage=usage.to_dict(),
                warnings=warnings,
            )
            if on_answer is not None:
                on_answer(answer)
            yield DoneEvent(answer_id=answer_id, confidence=confidence.value, latency_ms=latency, trace_id=trace_id,
                            session_id=session_id, citations=[c.model_dump() for c in citations], claims=claims,
                            usage=usage.to_dict()).to_stream()
          except Exception as exc:
            logger.exception("Engine failure", error=str(exc), trace_id=trace_id)
            yield ErrorEvent(message=f"{type(exc).__name__}: {exc}").to_stream()

    async def check_stream(self, text: str, filters: Optional[RetrievalFilters] = None, session_id: Optional[str] = None,
                           user_id: Optional[str] = None, tenant_id: Optional[str] = None,
                           on_answer: Optional[Callable[[Answer], None]] = None) -> AsyncGenerator[StreamEvent, None]:
        """Check a draft the person wrote. Same events as an answer, so the same screen shows both."""
        from . import draft
        from .claims import sources_by_marker
        started = time.perf_counter()
        trace_id, answer_id = f"tr_{uuid.uuid4().hex[:12]}", f"a_{uuid.uuid4().hex[:12]}"
        usage = LLMUsage()
        filters = filters or RetrievalFilters()
        if tenant_id and not filters.tenant_id and not filters.principals and settings.acl_tenant_scoping:
            filters.tenant_id = tenant_id
        try:
            yield AnswerDeltaEvent(text=text).to_stream()
            yield ProgressEvent(stage="retrieving", label="Looking up each sentence").to_stream()
            failed: List[str] = []

            async def search(q: str):
                res, rec = await self.executor._run_step("check", RetrievalRequest(query=q, top_k=8, filters=filters, rerank=False))
                if res is None:
                    failed.append(rec.error or "search failed")
                return res.chunks if res else []

            found = await draft.find_passages(text, search, self.llm, usage=usage)
            if failed and not found.chunks:
                yield ErrorEvent(message=f"The search did not work: {failed[0]}").to_stream()
                return
            if not found.sentences:
                yield ErrorEvent(message="There is no statement to check in this text. Paste at least one full sentence.").to_stream()
                return
            built = self.executor.context_builder.build(found.chunks, max_tokens=400_000)     # read a few passages at a time, never all at once
            yield EvidenceEvent(evidence=[e.model_dump() for e in built.evidence]).to_stream()
            yield ProgressEvent(stage="found_sources", label=f"Found {len(built.evidence)} passages for {len(found.sentences)} sentences",
                                detail={"count": len(built.evidence)}).to_stream()
            sources = sources_by_marker(built.evidence, built.text)
            claims = draft.first_reading(found, built.chunks, sources)
            warnings = []
            if found.skipped:
                warnings.append(f"Only the first {draft.MAX_SENTENCES} sentences were checked. {found.skipped} were not.")
            if failed:
                warnings.append(f"{len(failed)} searches failed, so some sentences may be marked as not found by mistake.")
            for w in warnings:
                yield WarningEvent(message=w).to_stream()
            if settings.second_reader:
                yield StreamEvent(event="claims", data={"claims": claims, "summary": summarize(claims), "final": False})
                yield ProgressEvent(stage="verifying", label="Second reader is checking each sentence").to_stream()
                claims = await second_reading(claims, built.evidence, built.text, self.verifier, usage=usage)
            claims = draft.settle(claims, sources)
            marked = draft.place_markers(text, claims)
            yield StreamEvent(event="claims", data={"claims": claims, "summary": summarize(claims), "final": True, "text": marked})
            _, citations = resolve_citations(marked, built.evidence)
            confidence = assess_confidence(built.evidence, citations, marked, claims)
            latency = round((time.perf_counter() - started) * 1000, 1)
            await self._emit_trace(TraceRecord(
                trace_id=trace_id, session_id=session_id, user_id=user_id, tenant_id=tenant_id, query=f"Check a draft: {text[:200]}",
                intent=Intent.KNOWLEDGE, plan=None, tool_calls=[], evidence_count=len(built.evidence), total_latency_ms=latency,
                prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens, confidence=confidence, model=self.llm.model,
                extra={"backend": self.adapter.name, "answer_id": answer_id, "claims": claims, "warnings": warnings, "kind": "draft",
                       "citations": [c.model_dump() for c in citations]}))
            if on_answer is not None:
                on_answer(Answer(answer_id=answer_id, session_id=session_id, text=marked, intent=Intent.KNOWLEDGE, confidence=confidence,
                                 evidence=built.evidence, citations=citations, claims=claims, latency_ms=latency, trace_id=trace_id,
                                 route="draft", usage=usage.to_dict(), warnings=warnings))
            yield DoneEvent(answer_id=answer_id, confidence=confidence.value, latency_ms=latency, trace_id=trace_id, session_id=session_id,
                            citations=[c.model_dump() for c in citations], claims=claims, usage=usage.to_dict()).to_stream()
        except Exception as exc:
            logger.exception("Draft check failed", error=str(exc), trace_id=trace_id)
            yield ErrorEvent(message=f"{type(exc).__name__}: {exc}").to_stream()

    async def answer(self, query: str, **kwargs) -> Answer:
        """Non-streaming convenience wrapper."""
        error: Optional[str] = None
        got: List[Answer] = []
        async for event in self.answer_stream(query, on_answer=got.append, **kwargs):
            if event.event == "error":
                error = str(event.data)
        if not got:
            return Answer(answer_id=f"a_{uuid.uuid4().hex[:12]}", text=error or "", intent=Intent.KNOWLEDGE,
                          confidence=Confidence.LOW, route="error", warnings=[error] if error else [])
        return got[0]

    async def _emit_trace(self, trace: TraceRecord) -> None:
        if self.trace_sink is None:
            return
        try:
            await self.trace_sink(trace)
        except Exception as exc:
            logger.warning("Trace persistence failed", error=str(exc))


_default: Optional[RetrievalEngine] = None


def get_engine() -> RetrievalEngine:
    global _default
    if _default is None:
        from src.services.traces import persist_trace
        _default = RetrievalEngine(trace_sink=persist_trace)
    return _default


def set_engine(engine: Optional[RetrievalEngine]) -> None:
    global _default
    _default = engine

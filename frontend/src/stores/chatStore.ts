/**
 * One conversation at a time. The server keeps every conversation; this store holds the open one.
 */

import { create } from 'zustand';
import { streamChat, type CheckPayload, type StreamChatPayload } from '@/api/chatStream';
import { rewrite } from '@/lib/marks';
import { chatService } from '@/services';
import type { AnswerBlock, Claim, Evidence, Message, ProgressEventData } from '@/types';

// Earlier versions kept answers in the browser, where they outlived signing out.
try { localStorage.removeItem('rag-chat-history'); } catch { /* storage blocked */ }

let counter = 0;
const newId = () => `m_${Date.now()}_${++counter}`;

interface ChatState {
    messages: Message[];
    sessionId: string | null;
    isStreaming: boolean;
    isLoading: boolean;
    careful: boolean;
    useWeb: boolean;
    documentIds: string[];
    controller: AbortController | null;

    ask: (question: string) => void;
    checkDraft: (text: string) => void;
    stop: () => void;
    retry: (id: string) => void;
    open: (sessionId: string) => Promise<boolean>;
    reset: () => void;
    settle: (id: string, claim: number, how: 'correct' | 'accept' | 'remove') => void;
    undo: (id: string) => void;
    setCareful: (v: boolean) => void;
    setUseWeb: (v: boolean) => void;
    setDocumentIds: (ids: string[]) => void;
}

export const useChatStore = create<ChatState>((set, get) => {
    const patch = (id: string, change: Partial<Message> | ((m: Message) => Partial<Message>)) =>
        set((s) => ({ messages: s.messages.map((m) => (m.id === id ? { ...m, ...(typeof change === 'function' ? change(m) : change) } : m)) }));

    const save = (id: string) => {
        const { messages, sessionId } = get();
        const m = messages.find((x) => x.id === id);
        if (m?.backend_id && sessionId) chatService.revise(sessionId, m.backend_id, m.content, m.claims ?? []).catch(() => patch(id, { saveFailed: true }));
    };

    const run = (id: string, payload: StreamChatPayload | CheckPayload) => {
        const end = (change: Partial<Message>) => {
            patch(id, (m) => (m.status === 'error' ? {} : change));
            set({ isStreaming: false, controller: null });
        };
        const controller = streamChat(payload, {
            onStart: (sessionId) => { if (sessionId) set({ sessionId }); },
            onToken: (t) => patch(id, (m) => ({ content: m.content + t, status: 'streaming' })),
            onSources: () => { /* the evidence event carries the same passages, in more detail */ },
            onProgress: (stage: ProgressEventData) => patch(id, (m) => ({
                stage,
                rewritten: (stage.detail?.rewritten as string) ?? m.rewritten,
                searches: (stage.detail?.searches as string[]) ?? m.searches,
                seen: (stage.detail?.seen as number) || m.seen,
            })),
            onEvidence: (evidence: Evidence[]) => patch(id, { evidence }),
            onClaims: (d) => patch(id, (m) => ({ claims: d.claims, checked: d.final, content: d.text ?? m.content })),
            onBlock: (b: AnswerBlock) => patch(id, (m) => ({ blocks: [...(m.blocks ?? []), b] })),
            onWarning: (w) => patch(id, (m) => ({ warnings: [...(m.warnings ?? []), w] })),
            onMetadata: (d) => patch(id, { backend_id: d.message_id }),
            onComplete: (d) => patch(id, { confidence: d.confidence, trace_id: d.trace_id ?? undefined, latency_ms: d.latency_ms, citations: d.citations }),
            onError: (error) => { patch(id, { status: 'error', error }); set({ isStreaming: false, controller: null }); },
            onDone: () => end({ status: 'done', checked: true }),
        });
        set({ controller, isStreaming: true });
    };

    const begin = (content: string, kind: 'answer' | 'draft') => {
        get().controller?.abort();
        const id = newId();
        set((s) => ({
            messages: [...s.messages,
                { id: newId(), role: 'user', content, timestamp: new Date(), status: 'done', kind },
                { id, role: 'assistant', content: '', timestamp: new Date(), status: 'thinking', kind }],
        }));
        return id;
    };

    const payloadFor = (question: string): StreamChatPayload => {
        const s = get();
        return {
            query: question, stream: true, use_rag: true, use_web: s.useWeb, careful: s.careful,
            session_id: s.sessionId ?? undefined, document_ids: s.documentIds.length ? s.documentIds : undefined,
        };
    };

    return {
        messages: [], sessionId: null, isStreaming: false, isLoading: false, careful: true, useWeb: false, documentIds: [], controller: null,

        ask: (question) => { const q = question.trim(); run(begin(q, 'answer'), payloadFor(q)); },

        checkDraft: (text) => {
            get().reset();
            const t = text.trim();
            const ids = get().documentIds;
            run(begin(t, 'draft'), { text: t, document_ids: ids.length ? ids : undefined });
        },

        stop: () => {
            get().controller?.abort();
            set((s) => ({
                isStreaming: false, controller: null,
                messages: s.messages.map((m) => (m.status === 'streaming' || m.status === 'thinking'
                    ? { ...m, status: 'done', checked: true, warnings: [...(m.warnings ?? []), 'You stopped this before it was finished.'] } : m)),
            }));
        },

        retry: (id) => {
            const { messages } = get();
            const i = messages.findIndex((m) => m.id === id);
            const q = messages[i - 1];
            if (!q || q.role !== 'user') return;
            patch(id, { content: '', status: 'thinking', error: undefined, claims: undefined, evidence: undefined, warnings: undefined, blocks: undefined, stage: undefined });
            const ids = get().documentIds;
            run(id, q.kind === 'draft' ? { text: q.content, document_ids: ids.length ? ids : undefined } : payloadFor(q.content));
        },

        open: async (sessionId) => {
            if (get().sessionId === sessionId && get().messages.length) return true;
            get().controller?.abort();
            set({ isLoading: true, messages: [], sessionId, isStreaming: false, controller: null });
            try {
                const messages = await chatService.getMessages(sessionId);
                if (get().sessionId === sessionId) set({ messages });
                return messages.length > 0;
            } catch {
                return false;
            } finally {
                set({ isLoading: false });
            }
        },

        reset: () => {
            get().controller?.abort();
            set({ messages: [], sessionId: null, isStreaming: false, controller: null });
        },

        settle: (id, index, how) => {
            const m = get().messages.find((x) => x.id === id);
            const claims = m?.claims;
            if (!m || !claims?.[index]) return;
            const before = { content: m.content, claims };
            const c = claims[index];
            const done = (change: Partial<Claim>) => claims.map((x, i) => (i === index ? { ...x, status: 'supported' as const, issues: [], ...change } : x));
            if (how === 'accept') patch(id, { before, claims: done({ settled: 'accepted' }) });
            else {
                const content = rewrite(m.content, claims, index, how === 'correct' ? c.fix ?? null : null);
                if (content === null) return;
                patch(id, { before, content, claims: how === 'correct' ? done({ text: c.fix, settled: 'corrected', fix: undefined }) : claims.filter((_, i) => i !== index) });
            }
            save(id);
        },

        undo: (id) => {
            patch(id, (m) => (m.before ? { ...m.before, before: undefined } : {}));
            save(id);
        },

        setCareful: (careful) => set({ careful }),
        setUseWeb: (useWeb) => set({ useWeb }),
        setDocumentIds: (documentIds) => set({ documentIds }),
    };
});

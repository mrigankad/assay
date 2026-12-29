import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import clsx from 'clsx';
import api from '@/services/api';
import { chatService } from '@/services';
import { useAuthStore } from '@/stores/authStore';
import { useChatStore } from '@/stores/chatStore';
import { useDocumentStore } from '@/stores/documentStore';
import { AnswerText } from '@/components/ask/AnswerText';
import { CheckLine } from '@/components/ask/CheckLine';
import { Composer } from '@/components/ask/Composer';
import { Margin } from '@/components/ask/Margin';
import { Note } from '@/components/ask/Note';
import { HowPane, SourcePane } from '@/components/ask/SourcePane';
import { DataBlocks } from '@/components/DataBlocks';
import { TONE, needsFix } from '@/lib/marks';
import type { ClaimSummary, Message, SessionInfo } from '@/types';

/** What the right side shows: a sentence with its source, a passage on its own, or how the answer was found. */
interface Selected { msg: string; claim: number | null; n: number | null; how?: boolean }

const WIDE = '(min-width: 1180px)';
function useWide() {
    const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
    useEffect(() => {
        const q = window.matchMedia(WIDE);
        const on = () => setWide(q.matches);
        q.addEventListener('change', on);
        return () => q.removeEventListener('change', on);
    }, []);
    return wide;
}

export function AskPage() {
    const { sid } = useParams();
    const navigate = useNavigate();
    const { messages, sessionId, isLoading, ask, checkDraft, open, reset, settle } = useChatStore();
    const signedIn = useAuthStore((s) => s.isAuthenticated);
    const fetchDocuments = useDocumentStore((s) => s.fetchDocuments);
    const [webReady, setWebReady] = useState(false);
    const [missing, setMissing] = useState(false);
    const [selected, setSelected] = useState<Selected | null>(null);
    const [sheet, setSheet] = useState(false);
    const wide = useWide();
    const scroller = useRef<HTMLDivElement>(null);
    const lastTurn = useRef<HTMLElement>(null);

    useEffect(() => {
        if (signedIn) fetchDocuments();
        api.get('/providers/runtime').then((r) => setWebReady(!!r.data.web?.ready)).catch(() => setWebReady(false));
    }, [signedIn, fetchDocuments]);

    // The address and the open conversation follow each other.
    useEffect(() => {
        setMissing(false);
        if (sid && sid !== useChatStore.getState().sessionId) open(sid).then((ok) => setMissing(!ok));
        if (!sid && useChatStore.getState().messages.length && !useChatStore.getState().isStreaming) reset();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [sid]);
    useEffect(() => {
        if (sessionId && messages.length && sessionId !== sid) navigate(`/q/${sessionId}`, { replace: !sid });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [sessionId, messages.length > 0]);

    const turns = useMemo(() => {
        const out: { q: Message; a?: Message }[] = [];
        messages.forEach((m) => { if (m.role === 'user') out.push({ q: m }); else if (out.length) out[out.length - 1].a = m; });
        return out;
    }, [messages]);
    const last = turns[turns.length - 1]?.a;

    useEffect(() => { lastTurn.current?.scrollIntoView({ block: 'start', behavior: turns.length > 1 ? 'smooth' : 'auto' }); }, [turns.length]);
    useEffect(() => { setSelected(null); setSheet(false); }, [sid, last?.id]);

    // Once the check is finished, open the worst problem, or the first source when there is none.
    const settledId = last?.checked && last.status === 'done' ? last.id : null;
    useEffect(() => {
        if (!settledId || !last || selected) return;
        const claims = last.claims ?? [];
        const first = [claims.findIndex((c) => TONE[c.status] === 'wrong'), claims.findIndex(needsFix), claims.findIndex((c) => c.status === 'partial'), claims.findIndex((c) => c.markers.length)].find((i) => i >= 0);
        if (first !== undefined) setSelected({ msg: last.id, claim: first, n: claims[first].line_marker ?? claims[first].markers[0] ?? null });
        else if (last.evidence?.length) setSelected({ msg: last.id, claim: null, n: null, how: true });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [settledId]);

    const pickClaim = (m: Message, i: number) => {
        const c = m.claims?.[i];
        setSelected({ msg: m.id, claim: i, n: c?.line_marker ?? c?.markers[0] ?? null });
        setSheet(true);
    };
    const pickSource = (m: Message, n: number, claim: number | null) => { setSelected({ msg: m.id, claim, n }); setSheet(true); };
    const settleAndMove = (m: Message, i: number, how: 'correct' | 'accept' | 'remove') => {
        settle(m.id, i, how);
        const claims = useChatStore.getState().messages.find((x) => x.id === m.id)?.claims ?? [];
        const next = [...claims.keys()].map((k) => (k + i) % claims.length).find((k) => claims[k].status !== 'supported');
        if (next !== undefined) setSelected({ msg: m.id, claim: next, n: claims[next].line_marker ?? claims[next].markers[0] ?? null });
        else { setSheet(false); if (how === 'remove') setSelected({ msg: m.id, claim: null, n: null, how: true }); }
    };

    const selMsg = selected ? messages.find((m) => m.id === selected.msg) : undefined;
    const selClaim = selMsg && selected?.claim != null ? selMsg.claims?.[selected.claim] ?? null : null;
    const selEv = selected?.n ? selMsg?.evidence?.[selected.n - 1] : undefined;
    const working = last && last.status !== 'done' && last.status !== 'error';

    const pane = selected && !selected.how && selEv ? <SourcePane e={selEv} claim={selClaim} />
        : selected && !selected.how && selClaim ? (
            <div className="pt-2">
                <p className="mb-7 text-sm leading-[21px]">{selMsg?.kind === 'draft' ? 'No passage in your documents says this, so there is no page to show.' : 'This sentence names no source, so there is no page to show.'}</p>
                {!!selMsg?.evidence?.length && selMsg.kind !== 'draft' && <HowPane m={selMsg} onSource={(n) => pickSource(selMsg, n, null)} />}
            </div>
        )
        : (selMsg ?? last)?.evidence?.length ? <HowPane m={(selMsg ?? last)!} onSource={(n) => pickSource((selMsg ?? last)!, n, null)} />
        : <p className="pt-2 text-sm text-body">{working ? 'The page behind each sentence will open here.' : 'No documents were used for this answer.'}</p>;

    if (!sid && !turns.length) return <Start webReady={webReady} onAsk={ask} onDraft={checkDraft} />;

    return (
        <div className="flex h-full bg-paper">
            <div className="flex min-w-0 flex-1 flex-col wide:w-[58%] wide:flex-none">
                <div ref={scroller} className="flex-1 overflow-y-auto">
                    <div className="mx-auto flex max-w-[860px] flex-col px-[18px] pb-16 sm:px-10 wide:mx-0 wide:ml-auto wide:pl-14 wide:pr-7">
                        {isLoading && <p className="pt-10 text-sm text-body">Opening the conversation</p>}
                        {missing && !isLoading && !turns.length && (
                            <div className="pt-10"><h1 className="font-display text-[28px] font-semibold">This conversation is not here</h1>
                                <p className="mt-2 text-sm text-body">It was removed, or it belongs to someone else. <Link to="/" className="font-medium text-assay">Ask something new</Link></p></div>
                        )}
                        {turns.map(({ q, a }, i) => (
                            <Turn key={q.id} q={q} a={a} wide={wide} innerRef={i === turns.length - 1 ? lastTurn : undefined}
                                active={selected?.msg === a?.id ? selected?.claim ?? null : null} tall={i === turns.length - 1 && turns.length > 1}
                                onClaim={(k) => a && pickClaim(a, k)} onSource={(n, c) => a && pickSource(a, n, c)}
                                onSettle={(k, how) => a && settleAndMove(a, k, how)}
                                onHow={() => { if (a) { setSelected({ msg: a.id, claim: null, n: null, how: true }); setSheet(true); } }} />
                        ))}
                    </div>
                </div>
                {!missing && (
                    <div className="mx-auto w-full max-w-[860px] px-[18px] pb-4 sm:px-10 wide:mx-0 wide:ml-auto wide:pl-14 wide:pr-7">
                        <Composer mode="ask" webReady={webReady} onSend={ask} />
                    </div>
                )}
            </div>

            {wide && <aside className="min-w-0 flex-1 overflow-y-auto bg-desk px-7 py-4" aria-label="Source"><div className="max-w-[760px]">{pane}</div></aside>}

            {!wide && sheet && selected && (
                <Sheet onClose={() => setSheet(false)} title={selClaim && selClaim.status !== 'supported' ? 'Check this sentence' : selected.how ? '' : 'Source'}>
                    {selClaim && selClaim.status !== 'supported' && selMsg && selected.claim !== null && (
                        <div className="mb-4 rounded-xl bg-paper p-1.5">
                            <p className="px-4 pb-2 pt-3 font-prose text-[19px] leading-7">{selClaim.text}</p>
                            <Note big open claim={selClaim} draft={selMsg.kind === 'draft'} onOpen={() => {}} onSettle={(how) => settleAndMove(selMsg, selected.claim!, how)} />
                        </div>
                    )}
                    {pane}
                </Sheet>
            )}
        </div>
    );
}

interface TurnProps {
    q: Message; a?: Message; wide: boolean; active: number | null; tall: boolean; innerRef?: React.RefObject<HTMLElement>;
    onClaim: (i: number) => void; onSource: (n: number, claim: number | null) => void;
    onSettle: (i: number, how: 'correct' | 'accept' | 'remove') => void; onHow: () => void;
}

function Turn({ q, a, wide, active, tall, innerRef, onClaim, onSource, onSettle, onHow }: TurnProps) {
    const { retry, undo } = useChatStore();
    const text = useRef<HTMLDivElement>(null);
    const [copied, setCopied] = useState(false);
    const draft = q.kind === 'draft' || a?.kind === 'draft';
    const claims = a?.claims ?? [];
    const marked = claims.some((c) => c.status !== 'supported');
    async function copy() {
        if (!a) return;
        const used = [...new Set([...a.content.matchAll(/\[(\d{1,3})\]/g)].map((m) => Number(m[1])))].sort((x, y) => x - y);
        const list = used.map((n) => { const e = a.evidence?.[n - 1]; return e ? `[${n}] ${e.source_name}${e.locator.page ? `, page ${e.locator.page}` : ''}` : ''; }).filter(Boolean).join('\n');
        await navigator.clipboard.writeText(a.content + (list ? `\n\nSources\n${list}` : ''));
        setCopied(true);
        setTimeout(() => setCopied(false), 1800);
    }
    return (
        <section ref={innerRef} className={clsx('scroll-mt-2 pt-8 sm:pt-9', tall && 'min-h-[70vh]')}>
            <h2 className={clsx('max-w-[640px] whitespace-pre-line font-display font-semibold tracking-[-0.02em]',
                !draft && q.content.length > 160 ? 'text-[21px] leading-7' : 'text-[25px] leading-[30px] sm:text-[32px] sm:leading-[38px]')}>
                {draft ? 'Your draft, checked' : q.content}
            </h2>
            {a?.rewritten && <p className="mt-2.5 text-sm text-body">Read as: {a.rewritten}</p>}
            {a && (
                <>
                    <div className="mb-6 mt-4"><CheckLine m={a} onClaim={onClaim} onUndo={() => undo(a.id)} /></div>
                    {a.status === 'error' && (
                        <div className="mb-5 max-w-[560px] rounded-xl bg-wrong-wash px-4 py-3 text-sm leading-[21px]">
                            <p>{a.error || 'Something went wrong.'}</p>
                            <button type="button" onClick={() => retry(a.id)} className="mt-2 h-8 rounded-lg bg-ink px-3 text-[13px] font-medium text-white">Try again</button>
                        </div>
                    )}
                    <div className={clsx(wide && 'grid grid-cols-[minmax(0,1fr)_228px] gap-7')}>
                        <div ref={text} className="min-w-0 max-w-[600px]">
                            {!!a.blocks?.length && <div className="mb-5"><DataBlocks blocks={a.blocks} /></div>}
                            <AnswerText text={a.content} claims={a.claims} active={active} onClaim={onClaim} onSource={onSource} />
                        </div>
                        {wide && marked && <Margin text={text} claims={claims} active={active} draft={draft} onOpen={onClaim} onSettle={onSettle} />}
                    </div>
                    {!!a.warnings?.length && <ul className="mt-2 max-w-[600px] text-[13px] leading-5 text-over">{[...new Set(a.warnings)].map((w) => <li key={w}>{w}</li>)}</ul>}
                    {a.status === 'done' && a.content && (
                        <div className="-ml-2 mt-3 flex flex-wrap items-center text-[13px] font-medium text-assay">
                            <button type="button" onClick={copy} className="h-9 rounded-lg px-2 hover:bg-desk">{copied ? 'Copied with its sources' : 'Copy'}</button>
                            {!!a.evidence?.length && <button type="button" onClick={onHow} className="h-9 rounded-lg px-2 hover:bg-desk">How it was found</button>}
                        </div>
                    )}
                </>
            )}
        </section>
    );
}

function Sheet({ title, children, onClose }: { title: string; children: React.ReactNode; onClose: () => void }) {
    const box = useRef<HTMLDivElement>(null);
    useEffect(() => {
        const before = document.activeElement as HTMLElement | null;
        box.current?.focus();
        const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
        document.addEventListener('keydown', key);
        return () => { document.removeEventListener('keydown', key); before?.focus?.(); };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    return (
        <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label={title || 'How it was found'}>
            <div className="absolute inset-0 bg-ink/40" onClick={onClose} />
            <div ref={box} tabIndex={-1} className="absolute inset-x-0 bottom-0 flex max-h-[90dvh] flex-col rounded-t-2xl bg-desk outline-none sm:inset-y-0 sm:left-auto sm:right-0 sm:max-h-none sm:w-[560px] sm:rounded-none">
                <div className="flex h-14 shrink-0 items-center px-[18px]"><p className="flex-1 text-[15px] font-semibold">{title}</p>
                    <button type="button" onClick={onClose} className="-mr-2 h-11 px-2 text-[15px] font-medium text-assay">Done</button></div>
                <div className="overflow-y-auto px-[18px] pb-8">{children}</div>
            </div>
        </div>
    );
}

function Outcome({ s }: { s?: ClaimSummary | null }) {
    if (!s?.sentences) return null;
    if (s.wrong) return <span className="text-wrong">{s.wrong} to fix</span>;
    if (s.look) return <span className="text-over">{s.look} worth a look</span>;
    return <span className="text-assay">{s.sentences === 1 ? 'Holds up' : `All ${s.sentences} hold up`}</span>;
}

function Start({ webReady, onAsk, onDraft }: { webReady: boolean; onAsk: (q: string) => void; onDraft: (t: string) => void }) {
    const [mode, setMode] = useState<'ask' | 'draft'>('ask');
    const [earlier, setEarlier] = useState<SessionInfo[]>([]);
    const [all, setAll] = useState(false);
    const signedIn = useAuthStore((s) => s.isAuthenticated);
    const { documents, isLoading } = useDocumentStore();
    useEffect(() => { chatService.sessions(100).then((s) => setEarlier(s.filter((x) => x.title))).catch(() => setEarlier([])); }, []);
    const empty = signedIn && !isLoading && !documents.length;
    return (
        <div className="h-full overflow-y-auto bg-paper">
            <div className="mx-auto max-w-[796px] px-[18px] pb-16 pt-12 sm:pt-[14vh]">
                <h1 className="font-display text-[32px] font-semibold leading-[37px] tracking-[-0.025em] sm:text-[44px] sm:leading-[50px]">Ask your documents, then see which sentences hold up.</h1>
                <div className="mb-3 mt-8 flex gap-5 text-[15px]" role="tablist">
                    {([['ask', 'Ask a question'], ['draft', 'Check a draft']] as const).map(([k, label]) => (
                        <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => setMode(k)}
                            className={clsx('h-9 border-b-2', mode === k ? 'border-ink font-semibold' : 'border-transparent text-body hover:text-ink')}>{label}</button>
                    ))}
                </div>
                <Composer key={mode} mode={mode} large webReady={webReady} onSend={mode === 'ask' ? onAsk : onDraft} />
                {mode === 'draft' && <p className="mt-3 text-sm leading-[21px] text-body">Each sentence is looked up in your documents and marked if they say something else, or nothing at all.</p>}
                {empty && <p className="mt-4 text-sm">You have no documents yet. <Link to="/documents" className="font-medium text-assay hover:underline">Add your first files</Link></p>}
                {!!earlier.length && (
                    <section className="mt-11">
                        <h2 className="mb-2 text-sm font-semibold">Earlier questions</h2>
                        <ul className="border-t border-rule">
                            {earlier.slice(0, all ? undefined : 6).map((s) => (
                                <li key={s.id} className="border-b border-rule">
                                    <Link to={`/q/${s.id}`} className="flex min-h-11 items-center gap-4 py-2 hover:bg-desk">
                                        <span className="min-w-0 flex-1 truncate font-prose text-[17px]">{s.title}</span>
                                        <span className="shrink-0 text-[13px] font-medium"><Outcome s={s.summary} /></span>
                                    </Link>
                                </li>
                            ))}
                        </ul>
                        {earlier.length > 6 && !all && <button type="button" onClick={() => setAll(true)} className="mt-2 h-9 text-sm font-medium text-assay">Show all {earlier.length}</button>}
                    </section>
                )}
            </div>
        </div>
    );
}

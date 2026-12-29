import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { Menu, MenuItem } from '@/components/Menu';
import { useChatStore } from '@/stores/chatStore';
import { useDocumentStore } from '@/stores/documentStore';

interface Props { mode: 'ask' | 'draft'; large?: boolean; webReady: boolean; onSend: (text: string) => void }

export function Composer({ mode, large, webReady, onSend }: Props) {
    const { isStreaming, stop, careful, setCareful, useWeb, setUseWeb, documentIds, setDocumentIds } = useChatStore();
    const documents = useDocumentStore((s) => s.documents);
    const ready = documents.filter((d) => d.status === 'completed');
    const [text, setText] = useState('');
    const [find, setFind] = useState('');
    const input = useRef<HTMLTextAreaElement>(null);
    const draft = mode === 'draft';

    useLayoutEffect(() => {
        const el = input.current;
        if (!el) return;
        el.style.height = 'auto';
        el.style.height = `${Math.min(el.scrollHeight, draft ? 360 : 180)}px`;
    }, [text, draft]);
    useEffect(() => { if (large && window.matchMedia('(min-width: 1024px)').matches) input.current?.focus(); }, [large, mode]);

    const tooShort = draft ? text.trim().length < 12 : !text.trim();
    function send() {
        if (tooShort || isStreaming) return;
        onSend(text.trim());
        setText('');
    }
    const picked = ready.filter((d) => documentIds.includes(d.id));
    const scope = picked.length === 0 ? (ready.length === 1 ? 'Your 1 document' : `All ${ready.length} documents`) : picked.length === 1 ? picked[0].filename : `${picked.length} documents`;
    const shown = ready.filter((d) => d.filename.toLowerCase().includes(find.toLowerCase()));

    const send_ = isStreaming
        ? <button type="button" onClick={stop} className="h-9 rounded-[9px] bg-desk px-3 text-sm font-medium">Stop</button>
        : (
            <button type="submit" disabled={tooShort} aria-label={draft ? 'Check this text' : 'Ask'} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[9px] bg-lime disabled:bg-desk disabled:text-muted">
                <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round"><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" /></svg>
            </button>
        );

    return (
        <form onSubmit={(e) => { e.preventDefault(); send(); }}
            className={clsx('flex flex-col rounded-[14px] border bg-paper p-2', large ? 'border-[1.5px] border-ink' : 'border-[#C9D0C4] focus-within:border-ink')}>
            <textarea ref={input} value={text} onChange={(e) => setText(e.target.value)} rows={draft ? 6 : large ? 2 : 1} maxLength={draft ? 20000 : 10000}
                aria-label={draft ? 'Text to check' : 'Question'}
                onKeyDown={(e) => { if (!draft && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
                placeholder={draft ? 'Paste a paragraph, a report section or an email' : large ? 'What do you want to know?' : 'Ask a follow-up'}
                className={clsx('w-full resize-none bg-transparent px-2.5 pt-2 outline-none placeholder:text-muted', draft ? 'font-prose text-[18px] leading-7' : large ? 'text-[17px] leading-6' : 'text-base leading-6')} />
            <div className="flex items-center gap-0.5 pt-1">
                {ready.length > 0 && (
                    <Menu label={scope} up={!large} wide>
                        {() => (
                            <>
                                {ready.length > 7 && <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a file" aria-label="Find a file" className="mb-1 h-9 w-full rounded-lg bg-desk px-3 text-sm outline-none" />}
                                <MenuItem on={!picked.length} title="All documents" onClick={() => setDocumentIds([])} />
                                <div className="max-h-[260px] overflow-y-auto">
                                    {shown.map((d) => (
                                        <MenuItem key={d.id} on={documentIds.includes(d.id)} title={d.filename}
                                            onClick={() => setDocumentIds(documentIds.includes(d.id) ? documentIds.filter((x) => x !== d.id) : [...documentIds, d.id])} />
                                    ))}
                                </div>
                            </>
                        )}
                    </Menu>
                )}
                {!draft && (
                    <Menu label={careful ? 'Careful reading' : 'Quick search'} up={!large}>
                        {(close) => (
                            <>
                                <MenuItem on={careful} title="Careful reading" hint="Searches several ways and picks what to read. A few seconds slower." onClick={() => { setCareful(true); close(); }} />
                                <MenuItem on={!careful} title="Quick search" hint="One search. Good for simple look-ups." onClick={() => { setCareful(false); close(); }} />
                                {webReady && <div className="mt-1 border-t border-rule pt-1"><MenuItem on={useWeb} title="Also search the web" onClick={() => setUseWeb(!useWeb)} /></div>}
                            </>
                        )}
                    </Menu>
                )}
                <span className="flex-1" />
                {send_}
            </div>
        </form>
    );
}

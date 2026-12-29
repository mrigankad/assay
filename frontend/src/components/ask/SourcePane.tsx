import { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Icon } from '@/components/Icon';
import { PageHighlight } from '@/components/PageHighlight';
import { rehypeMarks, withMarks } from '@/lib/marks';
import type { Claim, Evidence, Message } from '@/types';

const isPdf = (e: Evidence) => /\.pdf$/i.test(e.source_name) && !!e.locator.document_id && !!e.locator.page;

/** The page a sentence rests on, with the line marked. */
export function SourcePane({ e, claim }: { e: Evidence; claim: Claim | null }) {
    const home = e.locator.page ?? 1;
    const total = e.locator.total_pages ?? home;
    const [page, setPage] = useState(home);
    const [missing, setMissing] = useState(false);
    useEffect(() => { setPage(home); setMissing(false); }, [home, e.id, e.locator.document_id]);
    const line = claim?.line && (claim.line_marker == null || claim.markers.includes(claim.line_marker)) ? claim.line : '';
    const step = 'flex h-9 w-9 items-center justify-center rounded-lg bg-paper disabled:opacity-40';
    return (
        <div className="flex flex-col gap-3.5">
            <div className="flex min-h-9 items-center gap-2.5">
                <div className="min-w-0 flex-1 text-sm">
                    <p className="truncate font-semibold" title={e.source_name}>{e.type === 'web' ? e.title || e.source_name : e.source_name}</p>
                    <p className="truncate text-[13px] text-body">
                        {e.type === 'web' ? 'Web page, less trusted than your documents' : `Page ${page} of ${total}`}
                        {page === home && e.locator.section ? `, ${e.locator.section.split(' > ').pop()}` : ''}
                    </p>
                </div>
                {isPdf(e) && total > 1 && (
                    <>
                        {page !== home && <button type="button" onClick={() => setPage(home)} className="h-9 px-2 text-[13px] font-medium text-assay">Back to page {home}</button>}
                        <button type="button" className={step} disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><Icon name="chevron" className="h-4 w-4 rotate-90" strokeWidth={2} /></button>
                        <button type="button" className={step} disabled={page >= total} onClick={() => setPage(page + 1)} aria-label="Next page"><Icon name="chevron" className="h-4 w-4 -rotate-90" strokeWidth={2} /></button>
                    </>
                )}
            </div>
            {isPdf(e) ? (
                <>
                    <PageHighlight documentId={e.locator.document_id!} page={page} find={page === home ? [line, e.snippet].filter(Boolean) : []} onMissing={setMissing} />
                    {missing && page === home && <Passage e={e} line={line} note="The exact place could not be marked on the page. This is the text that was read:" />}
                </>
            ) : <Passage e={e} line={line} />}
            {e.locator.url && /^https?:\/\//i.test(e.locator.url) && (
                <a href={e.locator.url} target="_blank" rel="noreferrer" className="text-sm font-medium text-assay hover:underline">Open the original</a>
            )}
        </div>
    );
}

function Passage({ e, line, note }: { e: Evidence; line: string; note?: string }) {
    return (
        <div className="bg-paper px-6 py-8 shadow-[0_1px_2px_rgba(14,21,16,0.08),0_8px_24px_rgba(14,21,16,0.06)] sm:px-10">
            {note && <p className="mb-4 text-[13px] text-body">{note}</p>}
            <div className="answer passage font-prose text-[16px] leading-[25px] text-[#2B332D]">
                <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeMarks]} components={{
                    mark: ({ children }) => <mark className="bg-lime text-ink">{children}</mark>,
                    cite: ({ children }) => <>{children}</>,
                    table: ({ children }) => <div className="my-3 overflow-x-auto font-sans text-[13px] leading-5"><table className="w-full border-collapse">{children}</table></div>,
                }}>{line ? withMarks(e.snippet, [line]) : e.snippet}</ReactMarkdown>
            </div>
        </div>
    );
}

/** What was searched, what was read, and who checked it. */
export function HowPane({ m, onSource }: { m: Message; onSource: (n: number) => void }) {
    const ev = m.evidence ?? [];
    const second = m.claims?.some((c) => c.readers?.includes('model'));
    return (
        <div className="flex flex-col gap-6 text-sm leading-[21px]">
            <h3 className="font-display text-xl font-semibold leading-[26px]">How it was found</h3>
            {!!m.searches?.length && (
                <section>
                    <h4 className="mb-1.5 font-semibold">Searched for</h4>
                    <ul className="text-body">{m.searches.map((s) => <li key={s} className="py-0.5">{s}</li>)}</ul>
                </section>
            )}
            <section>
                <h4 className="mb-1.5 font-semibold">{m.seen ? `Read ${ev.length} of ${m.seen} passages` : `Read ${ev.length} ${ev.length === 1 ? 'passage' : 'passages'}`}</h4>
                <ul className="border-t border-rule">
                    {ev.map((e, i) => (
                        <li key={e.id} className="border-b border-rule">
                            <button type="button" onClick={() => onSource(i + 1)} className="flex min-h-10 w-full items-center gap-3 py-1.5 text-left hover:bg-paper">
                                <span className="w-5 shrink-0 text-[13px] font-semibold text-assay">{i + 1}</span>
                                <span className="min-w-0 flex-1 truncate">{e.source_name}{e.locator.section ? `, ${e.locator.section.split(' > ').pop()}` : ''}</span>
                                <span className="shrink-0 text-[13px] text-body">{e.locator.page ? `page ${e.locator.page}` : e.type}</span>
                            </button>
                        </li>
                    ))}
                </ul>
            </section>
            {!!m.claims?.length && (
                <section>
                    <h4 className="mb-1.5 font-semibold">{second ? 'Checked twice' : 'Checked by rules'}</h4>
                    <p className="text-body">
                        Rules compare every figure, date and "not" with the source line.
                        {second ? ' A second model then read each sentence against its passage alone. Both can be wrong, so open the source for anything that matters.' : ' No second model read this one.'}
                    </p>
                </section>
            )}
            {m.latency_ms ? <p className="text-[13px] text-body">Took {(m.latency_ms / 1000).toFixed(0)} seconds.</p> : null}
        </div>
    );
}

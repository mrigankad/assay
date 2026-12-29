import { memo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import clsx from 'clsx';
import { TONE, rehypeMarks, withMarks, type Tone } from '@/lib/marks';
import type { Claim } from '@/types';

const LINE: Record<Tone, string> = {
    good: '', look: 'decoration-[#E0A100]/55', over: 'decoration-[#E0A100]', wrong: 'decoration-wrong',
};
const NUMBER: Record<Tone, string> = { good: 'text-assay', look: 'text-over', over: 'text-over', wrong: 'text-wrong' };

interface Props {
    text: string;
    claims?: Claim[];
    active: number | null;
    onClaim: (index: number) => void;
    onSource: (n: number, claim: number | null) => void;
}

/** The answer, with each problem sentence underlined and each [n] turned into a button. */
export const AnswerText = memo(function AnswerText({ text, claims, active, onClaim, onSource }: Props) {
    const tone = (i: number) => (claims?.[i] ? TONE[claims[i].status] : 'good');
    return (
        <div className="answer font-prose text-[19px] leading-[30px] text-ink sm:text-[20px] sm:leading-[32px]">
            <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeMarks]} components={{
                mark: ({ node, children }) => {
                    const i = Number(node?.properties?.dataClaim);
                    const t = tone(i);
                    if (t === 'good') return <span data-claim={i} className={clsx(active === i && 'bg-lime-wash')}>{children}</span>;
                    return (
                        <mark data-claim={i} role="button" tabIndex={0} onClick={() => onClaim(i)}
                            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClaim(i); } }}
                            className={clsx('cursor-pointer bg-transparent text-inherit underline decoration-2 underline-offset-[5px]', LINE[t],
                                active === i && (t === 'wrong' ? 'bg-wrong-wash' : 'bg-over-wash'))}>
                            {children}
                        </mark>
                    );
                },
                cite: ({ node, children }) => {
                    const n = Number(node?.properties?.dataN);
                    const c = node?.properties?.dataClaim === '' ? null : Number(node?.properties?.dataClaim);
                    return (
                        <button type="button" onClick={() => onSource(n, c)} aria-label={`Source ${n}`}
                            className={clsx('rounded px-[3px] font-sans text-[13px] font-semibold leading-5 hover:bg-desk', NUMBER[c === null ? 'good' : tone(c)])}>
                            {String(children).replace(/[[\]]/g, '')}
                        </button>
                    );
                },
                a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer" className="text-assay underline underline-offset-4">{children}</a>,
                table: ({ children }) => <div className="my-4 overflow-x-auto font-sans text-sm leading-5"><table className="w-full border-collapse">{children}</table></div>,
            }}>{claims ? withMarks(text, claims.map((c) => c.text)) : text}</ReactMarkdown>
        </div>
    );
});

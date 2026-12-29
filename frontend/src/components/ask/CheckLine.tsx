import clsx from 'clsx';
import { TONE, tally } from '@/lib/marks';
import type { Message } from '@/types';

const FILL = { good: 'bg-lime', look: 'bg-[#F0CF7A]', over: 'bg-[#E0A100]', wrong: 'bg-wrong' };

/** One line over the answer: a bar with a piece for every sentence, and what it adds up to. */
export function CheckLine({ m, onClaim, onUndo }: { m: Message; onClaim: (i: number) => void; onUndo: () => void }) {
    const claims = m.claims ?? [];
    const busy = m.status === 'thinking' || m.status === 'streaming';
    if (!claims.length) {
        if (!busy) return null;
        return (
            <div className="flex items-center gap-3 text-sm" role="status">
                <span className="h-2 w-20 overflow-hidden rounded-[2px] bg-rule"><span className="working block h-full w-1/3 bg-lime" /></span>
                <span className="font-semibold">{m.stage?.label ?? 'Reading the question'}</span>
            </div>
        );
    }
    const t = tally(claims);
    const reading = busy && !m.checked;
    const rest = [t.wrong && `${t.wrong} to fix`, t.look && `${t.look} worth a look`, t.fixed && `${t.fixed} corrected`, t.accepted && `${t.accepted} accepted by you`].filter(Boolean).join(', ');
    return (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm" role="status">
            <span className="flex w-full gap-[3px] sm:w-auto">
                {claims.map((c, i) => (
                    <button key={i} type="button" onClick={() => onClaim(i)} aria-label={`Sentence ${i + 1}: ${c.text}`} title={c.text}
                        className="group flex h-5 flex-1 items-center sm:flex-none" style={{ width: claims.length > 14 ? 14 : 26 }}>
                        <span className={clsx('h-2 w-full rounded-[2px] transition-[height] group-hover:h-3', FILL[TONE[c.status]], reading && 'opacity-50')} />
                    </button>
                ))}
            </span>
            <span className="font-semibold">{reading ? 'Second reader is checking' : t.line}</span>
            {rest && !reading && <span className="text-body">{rest}</span>}
            {m.before && <button type="button" onClick={onUndo} className="font-medium text-assay hover:underline">Undo</button>}
            {m.saveFailed && <span className="text-wrong">Your change could not be saved on the server.</span>}
        </div>
    );
}

import clsx from 'clsx';
import { TONE, titleOf } from '@/lib/marks';
import type { Claim } from '@/types';

interface Props {
    claim: Claim;
    open: boolean;
    draft?: boolean;
    big?: boolean;
    onOpen: () => void;
    onSettle: (how: 'correct' | 'accept' | 'remove') => void;
}

/** One note in the margin: what is wrong, and the one click that puts it right. */
export function Note({ claim, open, draft, big, onOpen, onSettle }: Props) {
    const wrong = TONE[claim.status] === 'wrong';
    const button = clsx('rounded-lg font-medium', big ? 'h-11 px-4 text-[15px]' : 'h-8 px-2.5 text-[13px]');
    const issue = claim.issues?.[0];
    return (
        <div className={clsx('rounded-[10px] px-3 transition-colors', open ? (wrong ? 'bg-wrong-wash py-3' : 'bg-over-wash py-3') : 'py-1.5 hover:bg-desk', big && 'px-4')}>
            <button type="button" onClick={onOpen} aria-expanded={open} className={clsx('block w-full text-left', big ? 'text-sm leading-5' : 'text-[13px] leading-[18px]')}>
                <span className={clsx('block font-semibold', wrong ? 'text-wrong' : 'text-over')}>{titleOf(claim, draft)}</span>
                {issue && <span className={clsx('mt-1 block break-words leading-[1.45]', open ? 'text-ink' : 'line-clamp-2 text-body')}>{issue.say}</span>}
            </button>
            {open && (
                <>
                    {claim.fix && (
                        <p className="mt-2.5 font-prose text-[16px] leading-[23px] text-ink">
                            <span className="sr-only">Suggested wording: </span>{claim.fix}
                        </p>
                    )}
                    <div className="-ml-0.5 mt-2.5 flex flex-wrap gap-1">
                        {claim.fix
                            ? <button type="button" onClick={() => onSettle('correct')} className={clsx(button, 'bg-ink text-white')}>Use this wording</button>
                            : <button type="button" onClick={() => onSettle('remove')} className={clsx(button, 'bg-ink text-white')}>Take it out</button>}
                        <button type="button" onClick={() => onSettle('accept')} className={clsx(button, 'text-body hover:text-ink')}>It is fine</button>
                    </div>
                </>
            )}
        </div>
    );
}

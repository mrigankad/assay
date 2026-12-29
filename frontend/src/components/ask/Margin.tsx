import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import clsx from 'clsx';
import { needsFix } from '@/lib/marks';
import type { Claim } from '@/types';
import { Note } from './Note';

interface Props {
    text: RefObject<HTMLDivElement>;
    claims: Claim[];
    active: number | null;
    draft?: boolean;
    onOpen: (index: number) => void;
    onSettle: (index: number, how: 'correct' | 'accept' | 'remove') => void;
}

const GAP = 8;

/** Notes level with their sentences. They push each other down, and the open one keeps its place. */
export function Margin({ text, claims, active, draft, onOpen, onSettle }: Props) {
    const box = useRef<HTMLDivElement>(null);
    const [tops, setTops] = useState<Record<number, number>>({});
    const [height, setHeight] = useState(0);
    const [moves, setMoves] = useState(false);      // notes appear in place; only later changes slide
    const shown = claims.map((c, i) => ({ c, i })).filter(({ c }) => needsFix(c) || c.status === 'partial');
    const key = shown.map((s) => s.i).join() + active;

    useLayoutEffect(() => {
        const place = () => {
            const root = text.current, notes = box.current;
            if (!root || !notes) return;
            const zero = notes.getBoundingClientRect().top;
            const rows = [...notes.querySelectorAll<HTMLElement>('[data-note]')].map((el) => {
                const i = Number(el.dataset.note);
                const mark = root.querySelector(`[data-claim="${i}"]`)?.getClientRects()[0];
                return { i, want: mark ? mark.top - zero - 4 : 0, h: el.offsetHeight };
            }).sort((a, b) => a.want - b.want || a.i - b.i);
            const next: Record<number, number> = {};
            const pin = Math.max(0, rows.findIndex((r) => r.i === active));
            let y = -Infinity;
            rows.slice(pin).forEach((r) => { next[r.i] = Math.max(r.want, y); y = next[r.i] + r.h + GAP; });
            const bottom = y;
            y = next[rows[pin]?.i] ?? 0;
            rows.slice(0, pin).reverse().forEach((r) => { next[r.i] = Math.min(r.want, y - r.h - GAP); y = next[r.i]; });
            // never above the first line of the answer
            const over = Math.min(0, ...Object.values(next));
            if (over < 0) Object.keys(next).forEach((k) => { next[+k] -= over; });
            setTops((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
            setHeight(Math.max(0, bottom - over));
        };
        place();
        const ro = new ResizeObserver(place);
        if (text.current) ro.observe(text.current);
        box.current?.querySelectorAll('[data-note]').forEach((el) => ro.observe(el));
        document.fonts?.ready.then(place);
        return () => ro.disconnect();
    }, [key, claims, active, text]);

    const placed = Object.keys(tops).length > 0;
    useEffect(() => {
        if (!placed) return;
        const t = setTimeout(() => setMoves(true), 120);
        return () => clearTimeout(t);
    }, [placed]);

    return (
        <div ref={box} className="relative" style={{ minHeight: height }}>
            {shown.map(({ c, i }) => (
                <div key={i} data-note={i} className={clsx('absolute inset-x-0', moves && 'transition-[top] duration-200 motion-reduce:transition-none')} style={{ top: tops[i] ?? 0 }}>
                    <Note claim={c} open={active === i} draft={draft} onOpen={() => onOpen(i)} onSettle={(how) => onSettle(i, how)} />
                </div>
            ))}
        </div>
    );
}

import { useEffect, useRef, useState, type ReactNode } from 'react';
import clsx from 'clsx';
import { Icon } from './Icon';

/** A button that opens a small panel. Closes on a click outside or Escape. */
export function Menu({ label, children, up, align = 'left', wide }: { label: ReactNode; children: (close: () => void) => ReactNode; up?: boolean; align?: 'left' | 'right'; wide?: boolean }) {
    const [open, setOpen] = useState(false);
    const box = useRef<HTMLDivElement>(null);
    const button = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        if (!open) return;
        const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
        const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); button.current?.focus(); } };
        document.addEventListener('mousedown', away);
        document.addEventListener('keydown', key);
        return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', key); };
    }, [open]);
    return (
        <div ref={box} className="relative">
            <button ref={button} type="button" aria-expanded={open} onClick={() => setOpen(!open)}
                className="flex h-9 max-w-[46vw] items-center gap-1 rounded-lg px-2 text-[13px] font-medium text-body hover:bg-desk hover:text-ink sm:max-w-none">
                <span className="truncate">{label}</span><Icon name="chevron" className={clsx('h-3.5 w-3.5 shrink-0', open && 'rotate-180')} strokeWidth={2} />
            </button>
            {open && (
                <div className={clsx('absolute z-30 max-w-[calc(100vw-36px)] rounded-xl border border-rule bg-paper p-1.5 shadow-[0_12px_32px_rgba(14,21,16,0.14)]',
                    wide ? 'w-[340px]' : 'w-[290px]', up ? 'bottom-full mb-1.5' : 'top-full mt-1.5', align === 'right' ? 'right-0' : 'left-0')}>
                    {children(() => { setOpen(false); button.current?.focus(); })}
                </div>
            )}
        </div>
    );
}

export function MenuItem({ on, title, hint, onClick }: { on: boolean; title: string; hint?: string; onClick: () => void }) {
    return (
        <button type="button" onClick={onClick} aria-pressed={on} className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-desk">
            <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">{on && <Icon name="check" className="h-4 w-4 text-assay" strokeWidth={2.4} />}</span>
            <span className="min-w-0"><span className="block truncate text-sm font-medium">{title}</span>{hint && <span className="block text-[13px] leading-[18px] text-body">{hint}</span>}</span>
        </button>
    );
}

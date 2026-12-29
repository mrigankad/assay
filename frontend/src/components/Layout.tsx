import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import clsx from 'clsx';
import { useAuthStore } from '@/stores/authStore';
import { useChatStore } from '@/stores/chatStore';
import { healthService } from '@/services';
import { Icon } from '@/components/Icon';

export function AssayMark({ className = 'h-[22px] w-[22px]' }: { className?: string }) {
    return (
        <svg viewBox="0 0 32 32" className={className} aria-hidden>
            <path d="M16 3 L28 26 H4 Z" fill="#0E1510" />
            <rect x="7" y="17" width="18" height="4" rx="1" fill="#C6F432" />
        </svg>
    );
}

const NAV = [
    { to: '/', label: 'Ask' },
    { to: '/documents', label: 'Documents' },
    { to: '/matrix', label: 'Matrix' },
    { to: '/audit', label: 'History' },
    { to: '/evals', label: 'Tests' },
    { to: '/models', label: 'Models' },
    { to: '/settings', label: 'Settings' },
];

export function Layout() {
    const { isAuthenticated, user, logout } = useAuthStore();
    const reset = useChatStore((s) => s.reset);
    const navigate = useNavigate();
    const { pathname } = useLocation();
    const [open, setOpen] = useState(false);
    const [person, setPerson] = useState(false);
    const [down, setDown] = useState(false);
    const box = useRef<HTMLDivElement>(null);

    useEffect(() => { healthService.check().then(() => setDown(false)).catch(() => setDown(true)); }, [pathname]);
    useEffect(() => { setOpen(false); setPerson(false); }, [pathname]);
    useEffect(() => {
        if (!person && !open) return;
        const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setPerson(false); };
        const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setPerson(false); setOpen(false); } };
        document.addEventListener('mousedown', away);
        document.addEventListener('keydown', key);
        return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', key); };
    }, [person, open]);

    const isOn = (to: string) => (to === '/' ? pathname === '/' || pathname.startsWith('/q/') : pathname.startsWith(to));
    const fresh = () => { reset(); setOpen(false); navigate('/'); };
    const signOut = () => { reset(); logout(); navigate('/login'); };

    return (
        <div className="flex h-dvh flex-col bg-paper text-ink">
            <header className="relative z-40 flex h-[52px] shrink-0 items-center gap-7 border-b border-rule bg-paper pl-[18px] pr-3 sm:pl-6 sm:pr-5">
                <Link to="/" onClick={fresh} className="flex items-center gap-2" aria-label="Assay, new question">
                    <AssayMark /><span className="font-display text-[19px] font-extrabold tracking-[-0.03em]">assay</span>
                </Link>
                <nav className="hidden flex-1 items-center gap-0.5 lg:flex" aria-label="Main">
                    {NAV.map((n) => (
                        <NavLink key={n.to} to={n.to} className={clsx('flex h-8 items-center rounded-lg px-3 text-sm', isOn(n.to) ? 'bg-desk font-semibold' : 'text-body hover:text-ink')}
                            aria-current={isOn(n.to) ? 'page' : undefined} onClick={n.to === '/' ? fresh : undefined}>{n.label}</NavLink>
                    ))}
                </nav>
                <span className="flex-1 lg:hidden" />
                {pathname !== '/' && (
                    <button type="button" onClick={fresh} className="-mr-3 hidden h-[34px] items-center gap-2 rounded-lg bg-ink pl-2.5 pr-3.5 text-sm font-medium text-white sm:flex">
                        <Icon name="plus" className="h-[15px] w-[15px] text-lime" strokeWidth={2.2} />New question
                    </button>
                )}
                {isAuthenticated && user ? (
                    <div ref={box} className="relative hidden lg:block">
                        <button type="button" onClick={() => setPerson(!person)} aria-expanded={person} aria-label="Your account"
                            className="flex h-8 w-8 items-center justify-center rounded-full bg-lime text-[13px] font-semibold">{user.username.charAt(0).toUpperCase()}</button>
                        {person && (
                            <div className="absolute right-0 top-full mt-2 w-60 rounded-xl border border-rule bg-paper p-1.5 shadow-[0_12px_32px_rgba(14,21,16,0.14)]">
                                <div className="px-2.5 py-2"><p className="truncate text-sm font-semibold">{user.username}</p><p className="truncate text-[13px] text-body">{user.email}</p></div>
                                <button type="button" onClick={signOut} className="h-9 w-full rounded-lg px-2.5 text-left text-sm hover:bg-desk">Sign out</button>
                            </div>
                        )}
                    </div>
                ) : <Link to="/login" className="hidden h-8 items-center text-sm font-medium text-assay lg:flex">Sign in</Link>}
                <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={open ? 'Close menu' : 'Open menu'} className="-ml-5 flex h-11 w-11 items-center justify-center lg:hidden">
                    <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round"><path d={open ? 'M6 6l12 12M18 6 6 18' : 'M4 8h16M4 16h16'} /></svg>
                </button>
            </header>

            {open && (
                <div className="fixed inset-x-0 bottom-0 top-[52px] z-30 flex flex-col overflow-y-auto bg-paper px-[18px] pb-6 pt-2 lg:hidden">
                    <nav aria-label="Main">
                        {NAV.map((n) => (
                            <NavLink key={n.to} to={n.to} onClick={n.to === '/' ? fresh : () => setOpen(false)}
                                className={clsx('flex h-[52px] items-center border-b border-rule text-lg', isOn(n.to) ? 'font-semibold' : 'text-body')}>{n.label}</NavLink>
                        ))}
                    </nav>
                    <span className="flex-1" />
                    {isAuthenticated && user
                        ? <div className="flex items-center gap-3 pt-6"><p className="min-w-0 flex-1 truncate text-sm text-body">{user.username}</p><button type="button" onClick={signOut} className="h-11 text-[15px] font-medium text-assay">Sign out</button></div>
                        : <Link to="/login" className="pt-6 text-[15px] font-medium text-assay">Sign in</Link>}
                </div>
            )}

            {down && <p role="alert" className="shrink-0 bg-wrong-wash px-6 py-2 text-sm text-wrong">The Assay server is not answering. Check that it is running, then reload this page.</p>}
            <main className="min-h-0 flex-1"><Outlet /></main>
        </div>
    );
}

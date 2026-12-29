import { useEffect, useMemo, useState } from 'react';
import clsx from 'clsx';
import { Icon } from '@/components/Icon';
import {
    providerService, providerLogo, providerIdFromModel, ROLE_ORDER,
    type CatalogProvider, type DetectedProvider, type RoleAssignment,
} from '@/services/providers';

const ROLE_META: Record<string, { label: string; hint: string }> = {
    synthesis: { label: 'Writer', hint: 'Writes the answer' },
    planner: { label: 'Page finder', hint: 'Plans searches and picks the pages to read' },
    verifier: { label: 'Second reader', hint: 'Checks each sentence against its page' },
    embed: { label: 'Search by meaning', hint: 'Finds passages that use other words' },
    rerank: { label: 'Reranker', hint: 'Puts the best passages first' },
};

const KIND_LABEL: Record<string, string> = {
    hyperscaler: 'Clouds', lab: 'Model labs', inference: 'Inference APIs',
    aggregator: 'Gateways', local: 'Local runtimes', cli: 'CLI logins',
};

function Logo({ id, size = 34, dark = false }: { id: string | null; size?: number; dark?: boolean }) {
    return (
        <span className={clsx('flex shrink-0 items-center justify-center rounded-[9px]', dark ? 'bg-ink' : 'bg-bench')}
            style={{ width: size, height: size }}>
            {id && <img src={providerLogo(id)} alt="" className={clsx(dark && 'invert')}
                style={{ width: size * 0.55, height: size * 0.55 }} />}
        </span>
    );
}

const CLI_NAMES: Record<string, string> = { claude_code: 'Claude Code', codex_cli: 'Codex CLI', gemini_cli: 'Gemini CLI' };

/** "claude_code/" -> "Claude Code · default model", "ollama_chat/gpt-oss:20b-cloud" -> "gpt-oss:20b-cloud" */
function modelLabel(model: string) {
    const [prefix, ...rest] = model.split('/');
    const name = rest.join('/');
    if (CLI_NAMES[prefix]) return `${CLI_NAMES[prefix]} · ${name || 'default model'}`;
    return name || model;
}

const MISSING_HINT: Record<string, string> = {
    embed: 'None. Search goes by keywords.',
    rerank: 'None. This one is optional.',
};

function viaLabel(via: string) {
    if (via.startsWith('env:')) return via.slice(4).split('+')[0];
    if (via.startsWith('file:')) return via.slice(5);
    if (via.startsWith('port:')) return `localhost:${via.slice(5)}`;
    if (via.startsWith('cli:')) return `${via.slice(4)} on PATH`;
    return via;
}

export function ModelsPage() {
    const [found, setFound] = useState<DetectedProvider[]>([]);
    const [catalog, setCatalog] = useState<CatalogProvider[]>([]);
    const [roles, setRoles] = useState<Record<string, RoleAssignment>>({});
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [tests, setTests] = useState<Record<string, string>>({});
    const [showAll, setShowAll] = useState(false);

    async function load(refresh = false) {
        setLoading(true);
        setError(null);
        try {
            const [d, c, r] = await Promise.all([providerService.detected(refresh), providerService.catalog(), providerService.roles()]);
            setFound(d); setCatalog(c); setRoles(r);
        } catch (e) {
            setError(e instanceof Error ? e.message : 'Could not reach the Assay API');
        } finally {
            setLoading(false);
        }
    }

    useEffect(() => { load(); }, []);

    async function test(role: string) {
        setTests((t) => ({ ...t, [role]: 'Testing…' }));
        try {
            const r = await providerService.test(role);
            setTests((t) => ({ ...t, [role]: r.dimension ? `${r.dimension}-d · ${r.latency_ms} ms` : `${r.latency_ms} ms` }));
        } catch {
            setTests((t) => ({ ...t, [role]: 'Failed' }));
        }
    }

    const foundIds = useMemo(() => new Set(found.map((f) => f.id)), [found]);
    const notFound = useMemo(() => catalog.filter((c) => !foundIds.has(c.id)), [catalog, foundIds]);
    const grouped = useMemo(() => {
        const g: Record<string, CatalogProvider[]> = {};
        notFound.forEach((p) => { (g[p.kind] ??= []).push(p); });
        return g;
    }, [notFound]);

    return (
        <div className="h-full overflow-y-auto bg-paper">
            <div className="mx-auto flex max-w-[1180px] flex-col gap-8 px-6 py-9 lg:px-12">
                <header className="flex flex-wrap items-end justify-between gap-4">
                    <div className="flex flex-col gap-2">
                        <h1 className="font-display text-[34px] font-semibold leading-none text-ink">Models</h1>
                    </div>
                    <button onClick={() => load(true)} disabled={loading}
                        className="flex h-9 items-center gap-2 rounded-[10px] bg-ink px-3.5 text-sm font-medium text-white disabled:opacity-60">
                        <Icon name="refresh" className={clsx('h-4 w-4 text-lime', loading && 'animate-spin')} />
                        Scan again
                    </button>
                </header>

                {error && (
                    <div className="rounded-xl border border-dropped/30 bg-dropped/5 px-4 py-3 text-sm text-dropped">{error}</div>
                )}

                <div className="grid gap-7 lg:grid-cols-[400px_1fr]">
                    {/* Connections found on this machine */}
                    <section className="flex flex-col gap-2">
                        <span className="pb-1 text-xs font-semibold text-body">
                            Found on this machine · {found.filter((f) => f.enabled).length} ready
                        </span>
                        {found.map((p) => (
                            <div key={p.id} className="flex items-center gap-3 rounded-xl border border-rule px-4 py-3.5">
                                <Logo id={p.id} dark={p.kind === 'local'} />
                                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                                    <span className="truncate text-sm font-semibold text-ink">{p.name}</span>
                                    <span className="truncate text-xs text-body">
                                        {viaLabel(p.via)}{p.models.length ? ` · ${p.models.length} model${p.models.length > 1 ? 's' : ''}` : ''}
                                    </span>
                                </div>
                                {p.enabled
                                    ? <span className="flex items-center gap-1 text-xs font-semibold text-assay"><Icon name="check" className="h-3.5 w-3.5" />Ready</span>
                                    : <span className="flex items-center gap-1 text-xs font-semibold text-conflict" title={p.risk ?? ''}><Icon name="lock" className="h-3.5 w-3.5" />Off</span>}
                            </div>
                        ))}
                        {!loading && found.length <= 1 && (
                            <p className="rounded-xl bg-bench px-4 py-3 text-sm text-body">
                                Nothing found yet. Set an API key such as <b>OPENAI_API_KEY</b>, sign in to a cloud
                                (<b>aws sso login</b>, <b>az login</b>, <b>gcloud auth application-default login</b>), or start Ollama, LM Studio or vLLM, then scan again.
                            </p>
                        )}
                        <button onClick={() => setShowAll((v) => !v)}
                            className="flex h-11 items-center justify-center gap-2 rounded-xl border border-dashed border-[#C9D0C4] text-[13px] text-body">
                            <Icon name="plus" className="h-4 w-4" />
                            {showAll ? 'Hide' : `Connect one of ${notFound.length} more providers`}
                        </button>
                    </section>

                    {/* Which model does which job */}
                    <section className="min-w-0 text-sm">
                        <div className="border-b border-ink pb-2.5 text-[13px] font-semibold">Which model does what</div>
                        {ROLE_ORDER.map((role) => {
                            const meta = ROLE_META[role];
                            const a = roles[role];
                            return (
                                <div key={role} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-rule py-3">
                                    <span className="w-full sm:w-[210px]"><b className="block font-semibold">{meta.label}</b><span className="text-[13px] text-body">{meta.hint}</span></span>
                                    <span className={clsx('flex min-w-0 flex-1 items-center gap-2', !a?.model && 'text-body')} title={a?.error ?? a?.model ?? ''}>
                                        {a?.model && <Logo id={providerIdFromModel(a.model)} size={22} />}
                                        <span className="truncate">{a?.model ? modelLabel(a.model) : loading ? 'Looking' : (MISSING_HINT[role] ?? 'No model found')}</span>
                                    </span>
                                    {a?.model && <button type="button" onClick={() => test(role)} className="shrink-0 text-[13px] font-semibold text-assay hover:underline">{tests[role] ?? 'Test'}</button>}
                                </div>
                            );
                        })}
                        <p className="pt-3 text-[13px] leading-5 text-body">Chosen for you. To pin one, set <b className="font-semibold">ASSAY_MODEL_VERIFIER</b> (also _SYNTHESIS, _PLANNER, _EMBED, _RERANK). A second reader from another maker than the writer is less likely to share its mistakes.</p>
                    </section>
                </div>

                {showAll && (
                    <section className="flex flex-col gap-6">
                        {Object.entries(grouped).map(([kind, items]) => (
                            <div key={kind} className="flex flex-col gap-3 border-t border-ink pt-4">
                                <div className="flex items-baseline gap-2">
                                    <h2 className="font-display text-xl font-bold text-ink">{KIND_LABEL[kind] ?? kind}</h2>
                                    <span className="text-xs text-body">{items.length}</span>
                                </div>
                                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                                    {items.map((p) => (
                                        <div key={p.id} className="flex items-start gap-3 rounded-xl border border-rule p-3.5">
                                            <Logo id={p.id} size={30} />
                                            <div className="flex min-w-0 flex-col gap-1">
                                                <span className="text-sm font-semibold text-ink">{p.name}</span>
                                                <span className="text-xs leading-[17px] text-body">
                                                    {p.port && !p.env.length ? `Start it on localhost:${p.port}` :
                                                        p.env.length ? <>Set <b className="text-ink">{p.env[0].join(' + ')}</b></> :
                                                            p.risk ? 'Install the CLI and sign in, then opt in' : 'Built in'}
                                                </span>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            </div>
                        ))}
                    </section>
                )}
            </div>
        </div>
    );
}

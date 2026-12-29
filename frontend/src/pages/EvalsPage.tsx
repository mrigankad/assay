import { Fragment, useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import clsx from 'clsx';
import toast from 'react-hot-toast';
import api from '@/services/api';
import { useDocumentStore } from '@/stores/documentStore';

interface Dataset { name: string; questions: number; needs?: string[] }
interface Run {
    run_id: string; dataset: string; model?: string | null; created_at: string; cases: number; passed?: number | null; failed_to_run?: number;
    hit_rate: number; answer_substring_recall?: number | null; claims_hold_rate?: number | null;
    mistakes_caught?: number | null; good_sentences_passed?: number | null; p50_total_ms: number;
}
interface Result {
    question: string; passed?: boolean | null; checked_sentence?: boolean; should_hold?: boolean; answer?: string | null; error?: string | null;
    looks_for_page?: boolean; hit_at_k?: boolean; answer_substring_recall?: number | null; total_ms: number;
}

const pct = (v?: number | null) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`);
const modelName = (m?: string | null) => (!m ? 'Unknown model' : m.startsWith('claude_code/') ? 'Claude Code' : m.replace(/^ollama_chat\//, ''));
const when = (stamp: string) => {
    const m = stamp.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})/);
    return m ? new Date(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:00Z`).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : stamp;
};

/** What went right or wrong with one question, in words. */
function outcome(r: Result): string {
    if (r.error) return `Did not run: ${r.error}`;
    if (r.checked_sentence) {
        if (r.should_hold) return r.passed ? 'True, and it passed' : `True, but it was flagged: ${r.answer ?? 'no reason given'}`;
        return r.passed ? `Mistake caught: ${r.answer ?? ''}` : 'Mistake missed';
    }
    if (r.passed) return 'Right page, right facts';
    const wrong = [r.looks_for_page && !r.hit_at_k && 'the right page was not read', (r.answer_substring_recall ?? 1) < 1 && 'the answer lacks an expected fact'].filter(Boolean).join(', and ');
    return wrong ? wrong[0].toUpperCase() + wrong.slice(1) : 'Not judged';
}

const COLS = 'grid grid-cols-[1fr_auto] gap-x-4 lg:grid-cols-[minmax(200px,1.5fr)_repeat(5,minmax(80px,1fr))_70px]';

export function EvalsPage() {
    const [datasets, setDatasets] = useState<Dataset[]>([]);
    const [dataset, setDataset] = useState('sample');
    const [runs, setRuns] = useState<Run[] | null>(null);
    const [running, setRunning] = useState(false);
    const [open, setOpen] = useState<string | null>(null);
    const [results, setResults] = useState<Record<string, Result[]>>({});
    const { documents, fetchDocuments } = useDocumentStore();

    const load = useCallback(async () => {
        const [d, r] = await Promise.all([api.get('/evaluations/datasets'), api.get('/evaluations/runs')]);
        const list: Dataset[] = d.data.datasets;
        setDatasets(list);
        setDataset((now) => (list.length && !list.some((x) => x.name === now) ? list[0].name : now));
        setRuns(r.data.runs);
    }, []);
    useEffect(() => { load().catch(() => setRuns([])); fetchDocuments(); }, [load, fetchDocuments]);

    async function show(id: string) {
        setOpen((now) => (now === id ? null : id));
        if (results[id]) return;
        try {
            const r = await api.get(`/evaluations/runs/${id}`);
            setResults((all) => ({ ...all, [id]: r.data.results }));
        } catch {
            toast.error('This run could not be opened');
            setOpen(null);
        }
    }

    async function run() {
        setRunning(true);
        try {
            const r = await api.post('/evaluations/run', { dataset, top_k: 8 }, { timeout: 1800000 });
            await load();
            setResults((all) => ({ ...all, [r.data.run_id]: r.data.results }));
            setOpen(r.data.run_id);
        } catch (e) {
            const s = (e as { response?: { status?: number } }).response?.status;
            toast.error(s === 403 ? 'Only an admin can run the tests' : 'The run did not finish');
        } finally {
            setRunning(false);
        }
    }

    const ds = datasets.find((d) => d.name === dataset);
    const absent = (ds?.needs ?? []).filter((n) => !documents.some((d) => d.filename === n));

    return (
        <div className="h-full overflow-y-auto bg-paper">
            <div className="mx-auto flex max-w-[1180px] flex-col px-[18px] py-9 sm:px-10">
                <header className="flex flex-wrap items-center justify-between gap-4">
                    <h1 className="font-display text-[28px] font-semibold leading-9 sm:text-[34px] sm:leading-10">Does this setup get it right?</h1>
                    <button type="button" onClick={run} disabled={running || !ds || absent.length > 0}
                        className="h-9 rounded-lg bg-ink px-4 text-sm font-semibold text-white disabled:bg-rule disabled:text-body">
                        {running ? `Running ${ds?.questions ?? ''} tests` : 'Run the tests'}
                    </button>
                </header>
                <p className="mt-3 max-w-[640px] text-[15px] leading-6 text-body">
                    Each run asks questions with known answers, and checks sentences with mistakes planted in them. Change a model, run it again and compare.
                </p>
                {datasets.length > 1 && (
                    <div className="mt-5 flex flex-wrap gap-5 text-sm" role="tablist" aria-label="Question set">
                        {datasets.map((d) => (
                            <button key={d.name} type="button" role="tab" aria-selected={d.name === dataset} onClick={() => setDataset(d.name)}
                                className={clsx('border-b-2 pb-1.5', d.name === dataset ? 'border-ink font-semibold' : 'border-transparent text-body hover:text-ink')}>
                                {d.name} ({d.questions})
                            </button>
                        ))}
                    </div>
                )}
                {absent.length > 0 && (
                    <p className="mt-5 max-w-[640px] rounded-lg bg-over-wash px-4 py-3 text-sm leading-[21px]">
                        These tests are about {absent.join(' and ')}. Add {absent.length > 1 ? 'them' : 'it'} from the <b>samples</b> folder on the <Link to="/documents" className="font-semibold underline underline-offset-2">Documents</Link> page first.
                    </p>
                )}
                {running && (
                    <div className="mt-6 flex items-center gap-3 text-sm" role="status">
                        <span className="h-2 w-20 overflow-hidden rounded-[2px] bg-rule"><span className="working block h-full w-1/3 bg-lime" /></span>
                        <span className="font-semibold">Asking and checking, four at a time</span>
                    </div>
                )}

                <div className="mt-8 text-sm">
                    <div className={clsx(COLS, 'border-b border-ink pb-2.5 text-[13px] font-semibold')}>
                        <span>Run</span><span className="text-right lg:hidden">Passed</span>
                        {['Passed', 'Right page read', 'Expected facts', 'Mistakes caught', 'True ones passed'].map((h) => <span key={h} className="hidden lg:block">{h}</span>)}
                        <span className="hidden text-right lg:block">Typical</span>
                    </div>
                    {runs?.length === 0 && <p className="border-b border-rule py-4 text-body">No runs yet.</p>}
                    {runs?.map((r) => (
                        <Fragment key={r.run_id}>
                            <button type="button" onClick={() => show(r.run_id)} aria-expanded={open === r.run_id}
                                className={clsx(COLS, 'w-full items-center border-b border-rule py-3 text-left hover:bg-desk')}>
                                <span className="min-w-0"><b className="block truncate font-semibold">{modelName(r.model)}</b>
                                    <span className="text-[13px] text-body">{when(r.created_at)}, {r.dataset}</span></span>
                                <span className="text-right font-semibold lg:text-left">{r.passed ?? '–'} of {r.cases}</span>
                                {[r.hit_rate, r.answer_substring_recall, r.mistakes_caught, r.good_sentences_passed].map((v, i) => <span key={i} className="hidden lg:block">{pct(v)}</span>)}
                                <span className="hidden text-right text-body lg:block">{(r.p50_total_ms / 1000).toFixed(0)} s</span>
                            </button>
                            {open === r.run_id && (
                                <ul className="border-b border-rule bg-desk px-3 py-2 sm:px-5">
                                    {!results[r.run_id] && <li className="py-2 text-body">Opening</li>}
                                    {results[r.run_id]?.map((x, i) => (
                                        <li key={i} className="grid gap-x-6 gap-y-0.5 border-b border-rule py-2.5 last:border-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                                            <span className="font-prose text-[17px] leading-6">{x.question}</span>
                                            <span className={clsx('text-[13px] leading-6', x.passed ? 'text-assay' : 'text-wrong')}>{outcome(x)}</span>
                                        </li>
                                    ))}
                                </ul>
                            )}
                        </Fragment>
                    ))}
                </div>
                <p className="mt-5 text-[13px] leading-5 text-body">Question sets are JSON files in <b className="font-semibold">evals/datasets</b>. Add your own next to the sample.</p>
            </div>
        </div>
    );
}

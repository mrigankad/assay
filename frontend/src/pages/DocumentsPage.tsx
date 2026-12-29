import { useCallback, useEffect, useMemo, useState } from 'react';
import { useDropzone } from 'react-dropzone';
import clsx from 'clsx';
import { useDocumentStore } from '@/stores/documentStore';
import type { Document } from '@/types';

const ACCEPT = {
    'application/pdf': ['.pdf'],
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': ['.pptx'],
    'text/html': ['.html', '.htm'],
    'text/markdown': ['.md'],
    'text/csv': ['.csv'],
    'text/plain': ['.txt'],
};

/** 3, 4, 5, 9 -> "3 to 5 and 9" */
function ranges(pages: number[]) {
    const out: string[] = [];
    for (let i = 0; i < pages.length; i++) {
        const from = pages[i];
        while (pages[i + 1] === pages[i] + 1) i++;
        out.push(from === pages[i] ? `${from}` : `${from} to ${pages[i]}`);
    }
    return out.length > 4 ? `${out.slice(0, 3).join(', ')} and ${out.length - 3} more` : out.join(', ').replace(/, ([^,]*)$/, ' and $1');
}

function Readable({ doc }: { doc: Document }) {
    if (doc.status === 'failed') return <span className="font-medium text-wrong">{/no chunks|no text/i.test(doc.error_message ?? '') ? 'No text could be read. It may be a scan.' : 'Could not be read. Remove it and add it again.'}</span>;
    if (doc.status !== 'completed') return <span className="font-medium" role="status">Reading now</span>;
    const bad = doc.metadata?.unreadable_pages ?? [];
    const { hidden_sheets: hidden = [], cut_sheets: cut = [] } = doc.metadata ?? {};
    if (cut.length) return <span className="font-medium text-over">Only the first 20,000 rows of {cut.join(', ')}</span>;
    if (hidden.length) return <span className="text-body">Yes, without the hidden {hidden.length === 1 ? 'sheet' : 'sheets'} {hidden.join(', ')}</span>;
    if (!bad.length) return <span className="text-body">{doc.total_pages && doc.total_pages > 1 ? 'All pages' : 'Yes'}</span>;
    return <span className="font-medium text-over">{bad.length === 1 ? `Page ${bad[0]} is a picture and is not searched` : `Pages ${ranges(bad)} are pictures and are not searched`}</span>;
}

export function DocumentsPage() {
    const { documents, isLoading, isUploading, fetchDocuments, uploadDocuments, deleteDocument } = useDocumentStore();
    const [query, setQuery] = useState('');
    const [confirming, setConfirming] = useState<string | null>(null);

    useEffect(() => { fetchDocuments(); }, [fetchDocuments]);
    useEffect(() => {
        if (!documents.some((d) => d.status !== 'completed' && d.status !== 'failed')) return;
        const t = setInterval(fetchDocuments, 3000);
        return () => clearInterval(t);
    }, [documents, fetchDocuments]);

    const onDrop = useCallback((files: File[]) => { if (files.length) uploadDocuments(files); }, [uploadDocuments]);
    const { getRootProps, getInputProps, isDragActive, open } = useDropzone({ onDrop, accept: ACCEPT, multiple: true, noClick: true, noKeyboard: true });
    const shown = useMemo(() => documents.filter((d) => d.filename.toLowerCase().includes(query.toLowerCase())), [documents, query]);
    const pages = documents.reduce((a, d) => a + (d.total_pages ?? 0), 0);

    return (
        <div {...getRootProps()} className="h-full overflow-y-auto bg-paper outline-none">
            <input {...getInputProps()} />
            <div className="mx-auto flex max-w-[1328px] flex-col px-[18px] pb-16 pt-8 sm:px-10 sm:pt-9 lg:px-14">
                <header className="mb-5 flex flex-wrap items-center gap-3">
                    <h1 className="font-display text-[28px] font-semibold leading-[38px] tracking-[-0.02em] sm:text-[32px]">Documents</h1>
                    {documents.length > 0 && <p className="flex-1 text-sm text-body sm:pt-2">{documents.length} {documents.length === 1 ? 'file' : 'files'}, {pages.toLocaleString()} pages</p>}
                    <div className="flex w-full gap-2 sm:ml-auto sm:w-auto">
                        {documents.length > 7 && <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a file" aria-label="Find a file"
                            className="h-9 min-w-0 flex-1 rounded-[9px] border border-[#C9D0C4] px-3 text-sm placeholder:text-muted focus:border-ink sm:w-[220px]" />}
                        <button type="button" onClick={open} disabled={isUploading} className="h-9 rounded-[9px] bg-ink px-3.5 text-sm font-medium text-white disabled:opacity-60">{isUploading ? 'Sending' : 'Add files'}</button>
                    </div>
                </header>

                {documents.length > 0 && (
                    <div className="mb-7 text-sm" role="table" aria-label="Documents">
                        <div role="row" className="hidden h-8 items-center border-b border-ink text-[13px] font-semibold text-body md:flex">
                            <span role="columnheader" className="flex-1">File</span>
                            <span role="columnheader" className="w-[110px]">Pages</span>
                            <span role="columnheader" className="w-[380px]">Can it be read?</span>
                            <span role="columnheader" className="w-[130px]"><span className="sr-only">Remove</span></span>
                        </div>
                        {shown.map((d) => (
                            <div key={d.id} role="row" className="flex min-h-10 flex-wrap items-center gap-y-0.5 border-b border-rule py-2 md:flex-nowrap md:py-0">
                                <span role="cell" className="min-w-0 flex-1 basis-[70%] truncate font-medium md:basis-0" title={d.filename}>{d.filename}</span>
                                <span role="cell" className="order-3 w-auto pr-3 text-body md:order-none md:w-[110px]">{d.total_pages ? <>{d.total_pages.toLocaleString()}<span className="md:hidden"> {d.total_pages === 1 ? 'page' : 'pages'}</span></> : ''}</span>
                                <span role="cell" className="order-4 min-w-0 flex-1 md:order-none md:w-[380px] md:flex-none md:pr-4"><Readable doc={d} /></span>
                                <span role="cell" className="flex justify-end gap-3 text-[13px] md:w-[130px]">
                                    {confirming === d.id ? (
                                        <>
                                            <button type="button" onClick={() => { deleteDocument(d.id, d.filename); setConfirming(null); }} className="h-8 font-semibold text-wrong">Remove</button>
                                            <button type="button" onClick={() => setConfirming(null)} className="h-8 text-body">Keep</button>
                                        </>
                                    ) : <button type="button" onClick={() => setConfirming(d.id)} aria-label={`Remove ${d.filename}`} className="h-8 text-body hover:text-wrong">Remove</button>}
                                </span>
                            </div>
                        ))}
                        {!shown.length && <p className="py-6 text-body">No file is called "{query}".</p>}
                    </div>
                )}

                <button type="button" onClick={open} className={clsx('rounded-xl px-6 text-left', documents.length ? 'py-6' : 'py-14', isDragActive ? 'bg-lime' : 'bg-desk hover:bg-[#E9ECE4]')}>
                    <span className={clsx('block font-semibold', documents.length ? 'text-[15px]' : 'font-display text-[24px]')}>
                        {isDragActive ? 'Let go to add them' : isLoading && !documents.length ? 'Loading your files' : documents.length ? 'Drop files anywhere on this page' : 'Drop your first files here, or click to choose them'}
                    </span>
                    <span className="mt-1 block text-sm leading-[21px] text-body">PDF, Word, Excel, PowerPoint, web pages, Markdown, CSV and text.</span>
                </button>
            </div>
        </div>
    );
}

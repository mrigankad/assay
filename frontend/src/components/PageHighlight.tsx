import { useEffect, useRef, useState } from 'react';
import api from '@/services/api';

/** A real PDF page. `find` is a list of texts to look for, best first; the first one found is marked. */
export function PageHighlight({ documentId, page, find, onMissing }: { documentId: string; page: number; find: string[]; onMissing?: (missing: boolean) => void }) {
    const [src, setSrc] = useState<string | null>(null);
    const [rects, setRects] = useState<number[][]>([]);
    const [failed, setFailed] = useState(false);
    const box = useRef<HTMLDivElement>(null);
    const key = find.join('\u0000');

    useEffect(() => {
        let url: string | null = null, live = true;
        setSrc(null); setFailed(false);
        api.get(`/documents/${documentId}/pages/${page}.png`, { responseType: 'blob', params: { scale: 2 } }).then((r) => {
            if (!live) return;
            url = URL.createObjectURL(r.data);
            setSrc(url);
        }).catch(() => { if (live) { setFailed(true); onMissing?.(true); } });
        return () => { live = false; if (url) URL.revokeObjectURL(url); };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [documentId, page]);

    useEffect(() => {
        let live = true;
        setRects([]);
        (async () => {
            for (const text of key ? key.split('\u0000') : []) {
                if (text.length < 3) continue;
                const r = await api.post(`/documents/${documentId}/pages/${page}/locate`, { text: text.slice(0, 8000) }).catch(() => null);
                if (!live) return;
                if (r?.data.rects?.length) { setRects(r.data.rects); onMissing?.(false); return; }
            }
            if (key) onMissing?.(true);
        })();
        return () => { live = false; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [documentId, page, key]);

    useEffect(() => {
        if (src && rects.length) box.current?.querySelector('[data-hit]')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }, [src, rects]);

    if (failed) return <p className="bg-paper p-6 text-sm text-body">This page could not be shown.</p>;
    if (!src) return <div className="aspect-[612/792] w-full animate-pulse bg-paper motion-reduce:animate-none" />;
    return (
        <div ref={box} className="relative w-full bg-paper shadow-[0_1px_2px_rgba(14,21,16,0.08),0_8px_24px_rgba(14,21,16,0.06)]">
            <img src={src} alt={`Page ${page}`} className="block h-auto w-full max-w-none" />
            {rects.map(([x0, y0, x1, y1], i) => (
                <span key={i} data-hit className="absolute bg-lime mix-blend-multiply"
                    style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }} />
            ))}
        </div>
    );
}

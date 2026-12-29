/**
 * Finding checked sentences inside an answer, and marking them.
 *
 * The server checks sentences with the markdown and the [n] numbers taken out, so a sentence is
 * found again by its letters and digits alone. Invisible delimiters are put around it before the
 * markdown is rendered, and a small rehype step turns them into <mark> elements, even when a
 * sentence runs through bold text or across table cells.
 */
import type { Claim, ClaimStatus } from '@/types';

const OPEN = '\uE000', CLOSE = '\uE001', FIRST = 0xe100, MAX = 0xff;
const CITE = /\[\d{1,3}\]/g;
const isWord = (ch: string) => /[\p{L}\p{N}]/u.test(ch);

export interface Span { start: number; end: number }

/** Where each claim sits in the answer text; null when it cannot be found. Claims come in reading order. */
export function locate(text: string, sentences: string[]): (Span | null)[] {
    const skip = new Set<number>();
    for (const m of text.matchAll(CITE)) for (let i = 0; i < m[0].length; i++) skip.add(m.index! + i);
    let flat = '';
    const at: number[] = [];
    for (let i = 0; i < text.length; i++) {
        if (skip.has(i) || !isWord(text[i])) continue;
        const low = text[i].toLowerCase();
        for (const c of low) { flat += c; at.push(i); }
    }
    let from = 0;
    return sentences.map((s) => {
        const key = [...s.toLowerCase()].filter(isWord).join('');
        const k = key ? flat.indexOf(key, from) : -1;
        if (k < 0) return null;
        from = k + key.length;
        let start = at[k], end = at[from - 1] + 1;
        while (start > 0 && /["'“‘($€£₹-]/.test(text[start - 1])) start--;
        while (end < text.length && /[.!?%"'”’)]/.test(text[end])) end++;
        return { start, end };
    });
}

export function withMarks(text: string, sentences: string[]): string {
    const spans = locate(text, sentences);
    let out = text;
    for (let i = Math.min(spans.length, MAX) - 1; i >= 0; i--) {
        const s = spans[i];
        if (!s) continue;
        out = out.slice(0, s.start) + OPEN + String.fromCharCode(FIRST + i) + out.slice(s.start, s.end) + CLOSE + out.slice(s.end);
    }
    return out;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
const SPLIT = /(\uE000[\uE100-\uE1FF]|\uE001|\[\d{1,3}\])/;

export function rehypeMarks() {
    return (tree: any) => {
        let open: number | null = null, last: number | null = null;
        const walk = (node: any, code: boolean) => {
            if (!node.children) return;
            const next: any[] = [];
            for (const child of node.children) {
                if (child.type !== 'text') {
                    walk(child, code || child.tagName === 'code');
                    next.push(child);
                    continue;
                }
                for (const part of (child.value as string).split(SPLIT)) {
                    if (!part) continue;
                    if (part[0] === OPEN) { open = last = part.charCodeAt(1) - FIRST; continue; }
                    if (part === CLOSE) { open = null; continue; }
                    const text = { type: 'text', value: part };
                    if (!code && /^\[\d{1,3}\]$/.test(part)) {
                        next.push({ type: 'element', tagName: 'cite', properties: { dataN: part.slice(1, -1), dataClaim: last === null ? '' : String(last) }, children: [text] });
                    } else if (open !== null && part.trim()) {
                        next.push({ type: 'element', tagName: 'mark', properties: { dataClaim: String(open) }, children: [text] });
                    } else {
                        if (part.trim()) last = null;
                        next.push(text);
                    }
                }
            }
            node.children = next;
        };
        walk(tree, false);
    };
}

// ── What each status means to a reader ─────────────────────────────────

export type Tone = 'good' | 'look' | 'over' | 'wrong';
export const TONE: Record<ClaimStatus, Tone> = {
    supported: 'good', partial: 'look', overstated: 'over', uncited: 'wrong', unsupported: 'wrong', contradicted: 'wrong',
};
export const TITLE: Record<ClaimStatus, string> = {
    supported: 'Holds up', partial: 'Worth a look', overstated: 'Stronger than the source',
    uncited: 'No source given', unsupported: 'Not in the source', contradicted: 'The source says otherwise',
};
export const titleOf = (c: Claim, draft?: boolean) => (draft && c.status === 'unsupported' ? 'Not found in your documents' : TITLE[c.status]);
export const needsFix = (c: Claim) => c.status !== 'supported' && c.status !== 'partial';

/** "3 of 5 sentences hold up", "2 to fix", "1 worth a look" */
export function tally(claims: Claim[]) {
    const n = claims.length;
    const wrong = claims.filter(needsFix).length;
    const look = claims.filter((c) => c.status === 'partial').length;
    const hold = n - wrong - look;
    return {
        n, wrong, look, hold,
        fixed: claims.filter((c) => c.settled === 'corrected').length,
        accepted: claims.filter((c) => c.settled === 'accepted').length,
        line: hold === n ? (n === 1 ? 'The one checked sentence holds up' : `All ${n} sentences hold up`) : `${hold} of ${n} sentences hold up`,
    };
}

/** Swap a sentence for its corrected wording, or take it out together with its [n]. */
export function rewrite(text: string, claims: Claim[], index: number, replacement: string | null): string | null {
    const span = locate(text, claims.map((c) => c.text))[index];
    if (!span) return null;
    const after = text.slice(span.end);
    if (replacement === null) {
        const cites = after.match(/^(?:\s*\[\d{1,3}\])*[.!?]?[ \t]?/)?.[0].length ?? 0;
        return (text.slice(0, span.start) + after.slice(cites)).replace(/^[ \t]*(?:[-*•]|\d{1,2}[.)])[ \t]*$\n?/gm, '').replace(/\n{3,}/g, '\n\n').trim();
    }
    const stopFollows = /^(?:\s*\[\d{1,3}\])+[.!?]/.test(after);
    return text.slice(0, span.start) + (stopFollows ? replacement.replace(/[.!?]$/, '') : replacement) + after;
}

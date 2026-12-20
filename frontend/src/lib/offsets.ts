// The server counts Unicode code points; JavaScript strings and DOM selections count
// UTF-16 code units. Everything that indexes note text goes through these helpers.
import type { AddedSpan, Finding, Range } from "../types.ts";

export const toCodePoints = (text: string): string[] => Array.from(text);

export const sliceCodePoints = (chars: string[], { start, end }: Range): string =>
  chars.slice(start, end).join("");

/** UTF-16 offset to code-point offset. An offset inside a surrogate pair rounds out as asked. */
export function utf16ToCodePoint(chars: string[], offset: number, roundUp = false): number {
  let units = 0;
  for (let i = 0; i < chars.length; i++) {
    if (units >= offset) return i;
    const next = units + chars[i].length;
    if (next > offset) return roundUp ? i + 1 : i;
    units = next;
  }
  return chars.length;
}

/** A UTF-16 selection as a trimmed code-point range, or null if it holds only whitespace. */
export function selectionRange(chars: string[], from: number, to: number): Range | null {
  let start = utf16ToCodePoint(chars, from);
  let end = utf16ToCodePoint(chars, to, true);
  while (start < end && /\s/.test(chars[start])) start++;
  while (end > start && /\s/.test(chars[end - 1])) end--;
  return end > start ? { start, end } : null;
}

export interface Segment extends Range {
  category: string;
  finding?: Finding;
  addedIndex?: number;
  /** Ids of the findings this range covers, including any a marked span absorbed. */
  ids: string[];
}

/** Non-overlapping highlight ranges, merging marked spans the same way the server does. */
export function segments(findings: Finding[], added: AddedSpan[]): Segment[] {
  let current: Segment[] = findings.map((f) => ({
    start: f.start,
    end: f.end,
    category: f.category,
    finding: f,
    ids: [f.id],
  }));
  const ordered = added.map((a, index) => ({ ...a, index })).sort((a, b) => a.start - b.start);
  for (const a of ordered) {
    const overlapping: Segment[] = [];
    const rest: Segment[] = [];
    for (const s of current) (s.start < a.end && a.start < s.end ? overlapping : rest).push(s);
    rest.push({
      start: Math.min(a.start, ...overlapping.map((s) => s.start)),
      end: Math.max(a.end, ...overlapping.map((s) => s.end)),
      category: a.category,
      addedIndex: a.index,
      ids: overlapping.flatMap((s) => s.ids),
    });
    current = rest;
  }
  return current.sort((a, b) => a.start - b.start);
}

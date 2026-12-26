/**
 * In-memory reversible redaction and reply restoration helpers.
 * Mirrors veil/reversible.py so tokens ([NAME_1], [ID_1], etc.) stay
 * strictly inside browser memory and never leave the device.
 */
import type { Finding } from "../types.ts";

export interface ReversibleBundle {
  redacted: string;
  tokenMap: Record<string, string>;
}

export function buildReversible(text: string, findings: Finding[]): ReversibleBundle {
  const chars = Array.from(text);
  const ordered = [...findings].sort((a, b) => a.start - b.start);
  const seen = new Map<string, string>();
  const counts = new Map<string, number>();
  const tokenMap: Record<string, string> = {};
  const replacements: Array<{ start: number; end: number; token: string }> = [];

  for (const f of ordered) {
    const raw = chars.slice(f.start, f.end).join("");
    const norm = raw.trim().toLowerCase().replace(/\s+/g, " ");
    const key = `${f.category}::${norm}`;
    let token = seen.get(key);
    if (!token) {
      const next = (counts.get(f.category) ?? 0) + 1;
      counts.set(f.category, next);
      token = `[${f.category}_${next}]`;
      seen.set(key, token);
      tokenMap[token] = raw;
    }
    replacements.push({ start: f.start, end: f.end, token });
  }

  const out = [...chars];
  for (let i = replacements.length - 1; i >= 0; i--) {
    const r = replacements[i];
    out.splice(r.start, r.end - r.start, r.token);
  }
  return { redacted: out.join(""), tokenMap };
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function restoreReply(
  replyText: string,
  tokenMap: Record<string, string>,
): { restored: string; replacedCount: number } {
  const keys = Object.keys(tokenMap).sort((a, b) => b.length - a.length);
  if (!replyText || keys.length === 0) {
    return { restored: replyText, replacedCount: 0 };
  }
  const re = new RegExp(keys.map(escapeRegExp).join("|"), "g");
  let replacedCount = 0;
  const restored = replyText.replace(re, (match) => {
    replacedCount += 1;
    return tokenMap[match];
  });
  return { restored, replacedCount };
}

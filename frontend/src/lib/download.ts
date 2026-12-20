import type { AddedSpan, Analysis, Decisions } from "../types.ts";

export function download(name: string, content: string, type: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type: `${type};charset=utf-8` }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** A record of the review: hashes, positions, kinds and decisions. Never any note text. */
export async function auditRecord(analysis: Analysis, decisions: Decisions, added: AddedSpan[], output: string) {
  const counts: Record<string, number> = {};
  for (const f of analysis.findings) counts[f.category] = (counts[f.category] ?? 0) + 1;
  return {
    tool: "veil",
    created_at: new Date().toISOString(),
    rule_set: analysis.profile,
    label: analysis.label,
    offsets: "unicode code points, [start, end)",
    input: { sha256: await sha256(analysis.text), characters: analysis.chars.length },
    output: { sha256: await sha256(output), characters: Array.from(output).length },
    findings_total: analysis.findings.length,
    counts_by_category: counts,
    reviewed: analysis.findings
      .filter((f) => f.needs_review)
      .map((f) => ({ start: f.start, end: f.end, category: f.category, decision: decisions[f.id] })),
    added: added.map(({ start, end, category }) => ({ start, end, category })),
  };
}

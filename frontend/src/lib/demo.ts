/**
 * Client-side preview engine used only in static GitHub Pages builds
 * (VITE_DEMO_MODE=true). Runs entirely in the browser with pattern rules
 * and Veil's US/EU rewrite policies; the local Python app adds Presidio,
 * spaCy, and the 33M-parameter clinical NER model.
 */
import type { AddedSpan, Decisions, Finding, Profile } from "../types.ts";

const LABELS: Record<Profile, string> = {
  us: "Safe Harbor identifiers removed where detected",
  eu: "De-identified, still treat as personal data",
};

const US_KEPT = new Set(["OCCUPATION", "SENSITIVE_TRAIT"]);
const OLDEST_SHOWN_AGE = 89;
const YEAR_RE = /(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)/;
const NUM_RE = /\d{1,3}/;
const PLAIN_AGE_RE = /^\s*\d{1,3}(?:[\s-]*(?:years?|yrs?)(?:[\s-]*old)?|\s*y\/?o)?\s*$/i;

const EPONYM_FOLLOWERS = /\s+(?:disease|syndrome|lymphoma|chorea|palsy|anemia)\b/i;

interface RawHit {
  start: number; // UTF-16 index
  end: number; // UTF-16 index
  category: string;
  needs_review: boolean;
  reason: string;
}

const RULES: Array<{
  re: RegExp;
  category: string;
  needs_review: boolean;
  reason: string;
  skipIf?: (text: string, start: number, end: number) => boolean;
  group?: number;
}> = [
  { re: /\b[\w.+-]+@[\w-]+\.[\w.-]+\b/g, category: "EMAIL", needs_review: false, reason: "rule" },
  { re: /(?:\+?1[-.\s]?)?\(\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}\b|\b\d{3}[-.]\d{3}[-.]\d{4}\b/g, category: "PHONE", needs_review: false, reason: "rule" },
  { re: /\b\d{3}-\d{2}-\d{4}\b/g, category: "SSN", needs_review: false, reason: "rule" },
  { re: /\bDOB\s*:\s*(\d{1,2}[/-]\d{1,2}[/-](?:19|20)\d{2})\b/gi, category: "DOB", needs_review: false, reason: "rule", group: 1 },
  { re: /\b(?:MRN|ID|Health\s+plan\s+ID)\s*:?\s*([A-Z]{0,3}-?\d{4,}(?:-\d+)?)\b/gi, category: "ID", needs_review: false, reason: "rule", group: 1 },
  { re: /\b\d{1,2}\/\d{1,2}\/(?:19|20)\d{2}\b/g, category: "DATE", needs_review: false, reason: "rule" },
  {
    re: /\b(\d{1,3})\s*(?:years?|yrs?)\s*old\b/gi,
    category: "AGE",
    needs_review: false,
    reason: "rule",
  },
  {
    re: /\b\d{1,5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:Row|St|Street|Ave|Avenue|Rd|Road|Blvd|Ln|Lane|Dr|Drive|Way|Ct|Court)\b(?:,\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)?(?:,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?)?/g,
    category: "ADDRESS",
    needs_review: false,
    reason: "rule",
  },
  { re: /\b\d{5}(?:-\d{4})?\b/g, category: "ZIP", needs_review: false, reason: "rule" },
  {
    re: /\bPatient\s*:\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+(?:-[A-Z][a-z]+)*)+)/g,
    category: "NAME",
    needs_review: false,
    reason: "rule",
    group: 1,
  },
  {
    re: /\bDr\.\s*([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b/g,
    category: "NAME",
    needs_review: true,
    reason: "Title prefix — check if clinician name or eponym",
    group: 1,
    skipIf: (text, _start, end) => EPONYM_FOLLOWERS.test(text.slice(end, end + 20)),
  },
  {
    re: /\b(?:Daughter|Son|Wife|Husband|Sister|Brother|Mother|Father)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b/g,
    category: "NAME",
    needs_review: true,
    reason: "Relative mention — confirm before removing",
    group: 1,
  },
  {
    re: /\b(?:at|from|to)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:Hospital|Clinic|Medical\s+Center|Health|Pharmacy))\b/g,
    category: "ORG",
    needs_review: false,
    reason: "rule",
    group: 1,
  },
  {
    re: /\b(?:retired\s+)?(teacher|nurse|engineer|driver|accountant|attorney|lawyer|mechanic|chef|carpenter)\b/gi,
    category: "OCCUPATION",
    needs_review: false,
    reason: "rule",
  },
  {
    re: /\b\d{5,}\b/g,
    category: "ID",
    needs_review: true,
    reason: "Unmatched numeric sequence (5+ digits)",
  },
];

function utf16ToCodePointMap(text: string): number[] {
  const map: number[] = new Array(text.length + 1);
  let cp = 0;
  let i = 0;
  while (i < text.length) {
    map[i] = cp;
    const code = text.codePointAt(i)!;
    const step = code > 0xffff ? 2 : 1;
    if (step === 2) map[i + 1] = cp;
    i += step;
    cp += 1;
  }
  map[text.length] = cp;
  return map;
}

function detectFindings(text: string): Finding[] {
  const raw: RawHit[] = [];
  for (const rule of RULES) {
    const re = new RegExp(rule.re.source, rule.re.flags);
    let m: RegExpExecArray | null;
    while ((m = re.exec(text)) !== null) {
      let start = m.index;
      let end = m.index + m[0].length;
      if (rule.group && m[rule.group]) {
        const idx = m[0].indexOf(m[rule.group]);
        if (idx >= 0) {
          start = m.index + idx;
          end = start + m[rule.group].length;
        }
      }
      if (rule.skipIf?.(text, start, end)) continue;
      raw.push({
        start,
        end,
        category: rule.category,
        needs_review: rule.needs_review,
        reason: rule.reason,
      });
    }
  }

  // Sort longer spans first, then earlier start, keeping non-overlapping winners.
  raw.sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start);
  const chosen: RawHit[] = [];
  for (const hit of raw) {
    if (chosen.some((c) => hit.start < c.end && c.start < hit.end)) continue;
    chosen.push(hit);
  }
  chosen.sort((a, b) => a.start - b.start);

  const cpMap = utf16ToCodePointMap(text);
  return chosen.map((h, i) => ({
    id: `demo-${i}`,
    start: cpMap[h.start],
    end: cpMap[h.end],
    category: h.category,
    needs_review: h.needs_review,
    reason: h.reason,
  }));
}

function rewriteValue(value: string, category: string, profile: Profile): string {
  const currentYear = new Date().getFullYear();
  if (category === "DATE" || category === "DOB") {
    const year = YEAR_RE.exec(value);
    if (!year) return "[DATE]";
    if (category === "DOB" && currentYear - Number(year[0]) > OLDEST_SHOWN_AGE) return "[DATE]";
    return year[0];
  }
  if (category === "AGE") {
    const num = NUM_RE.exec(value);
    if (!num) return "[AGE]";
    const age = Number(num[0]);
    if (age > OLDEST_SHOWN_AGE) return "90+";
    if (profile === "us") return PLAIN_AGE_RE.test(value) ? value : "[AGE]";
    const low = Math.floor(age / 10) * 10;
    return `${low}-${low + 9}`;
  }
  if (profile === "us" && US_KEPT.has(category)) return value;
  return `[${category}]`;
}

function applyPolicy(
  text: string,
  findings: Finding[],
  profile: Profile,
  forced: Set<string>,
): string {
  const chars = Array.from(text);
  const ordered = [...findings].sort((a, b) => a.start - b.start);
  const nameTags = new Map<string, string>();
  if (profile === "eu") {
    const seen = new Map<string, number>();
    for (const f of ordered) {
      if (f.category !== "NAME") continue;
      const key = chars.slice(f.start, f.end).join("").trim().toLowerCase().replace(/\s+/g, " ");
      if (!seen.has(key)) seen.set(key, seen.size + 1);
      nameTags.set(f.id, `[NAME_${seen.get(key)}]`);
    }
  }
  const out = [...chars];
  for (let i = ordered.length - 1; i >= 0; i--) {
    const f = ordered[i];
    const value = chars.slice(f.start, f.end).join("");
    let replacement = nameTags.get(f.id) ?? rewriteValue(value, f.category, profile);
    if (forced.has(f.id) && replacement === value) replacement = `[${f.category}]`;
    out.splice(f.start, f.end - f.start, replacement);
  }
  return out.join("");
}

export function demoRedact(text: string, profile: Profile) {
  const findings = detectFindings(text);
  const output = applyPolicy(text, findings, profile, new Set());
  return { findings, output, label: LABELS[profile] };
}

export function demoExport(text: string, profile: Profile, decisions: Decisions, added: AddedSpan[]) {
  const base = detectFindings(text);
  const kept = base.filter((f) => !(f.needs_review && decisions[f.id] === "keep"));
  const forced = new Set(base.filter((f) => f.needs_review && decisions[f.id] === "remove").map((f) => f.id));
  const merged: Finding[] = [...kept];
  added.forEach((span, idx) => {
    const overlaps = merged.some((f) => span.start < f.end && f.start < span.end);
    if (!overlaps) {
      const id = `added-${idx}`;
      forced.add(id);
      merged.push({ ...span, id, needs_review: false, reason: "manual" });
    }
  });
  const output = applyPolicy(text, merged, profile, forced);
  return { output, label: LABELS[profile] };
}

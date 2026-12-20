import { useEffect, type ReactNode, type Ref } from "react";
import type { Analysis, Decisions } from "../types.ts";
import { sliceCodePoints, type Segment } from "../lib/offsets.ts";
import { categoryFamily, categoryLabel, staysUnderRules } from "../lib/categories.ts";

interface Props {
  analysis: Analysis;
  segments: Segment[];
  decisions: Decisions;
  activeId: string | null;
  onPick: (id: string) => void;
  ref: Ref<HTMLPreElement>;
}

function state(s: Segment, analysis: Analysis, decisions: Decisions): [string, string] {
  if (s.addedIndex !== undefined) return ["added", "marked by you"];
  const f = s.finding!;
  if (f.needs_review) {
    const choice = decisions[f.id];
    if (!choice) return ["review", "needs your decision"];
    return choice === "keep" ? ["kept", "kept"] : ["removed", "will be removed"];
  }
  return staysUnderRules(f.category, analysis.profile)
    ? ["kept", "stays under US rules"]
    : ["removed", "will be removed"];
}

export function NoteView({ analysis, segments, decisions, activeId, onPick, ref }: Props) {
  useEffect(() => {
    if (activeId) document.getElementById(`mark-${activeId}`)?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  // Only note text may appear as text inside the <pre>: selection offsets are measured over it.
  const parts: ReactNode[] = [];
  let pos = 0;
  for (const s of segments) {
    parts.push(sliceCodePoints(analysis.chars, { start: pos, end: s.start }));
    const [cls, words] = state(s, analysis, decisions);
    const active = activeId !== null && s.ids.includes(activeId);
    parts.push(
      <mark
        key={`${s.start}-${s.end}`}
        id={s.finding ? `mark-${s.finding.id}` : undefined}
        className={`${cls} ${categoryFamily(s.category)}${active ? " active" : ""}`}
        data-tag={categoryLabel(s.category)}
        title={`${categoryLabel(s.category)}: ${words}`}
        onClick={() => {
          if (s.ids[0] && window.getSelection()?.isCollapsed) onPick(s.ids[0]);
        }}
      >
        {sliceCodePoints(analysis.chars, s)}
      </mark>,
    );
    pos = s.end;
  }
  parts.push(sliceCodePoints(analysis.chars, { start: pos, end: analysis.chars.length }));

  return (
    <pre ref={ref} className="note" tabIndex={0} aria-label="Note with findings highlighted">
      {parts}
    </pre>
  );
}

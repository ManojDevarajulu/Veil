import { memo, useEffect, useRef } from "react";
import type { AddedSpan, Analysis, Choice, Decisions, Finding } from "../types.ts";
import { sliceCodePoints } from "../lib/offsets.ts";
import { categoryFamily, categoryLabel, staysUnderRules } from "../lib/categories.ts";
import { Icon } from "./Icons.tsx";

function Chip({ category }: { category: string }) {
  return <span className={`chip ${categoryFamily(category)}`}>{categoryLabel(category)}</span>;
}

interface RowProps {
  finding: Finding;
  value: string;
  choice: Choice | undefined;
  active: boolean;
  onPick: (id: string) => void;
  onDecide: (id: string, choice: Choice) => void;
}

const ReviewRow = memo(function ReviewRow({ finding, value, choice, active, onPick, onDecide }: RowProps) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (active) ref.current?.scrollIntoView({ block: "nearest" });
  }, [active]);

  return (
    <li
      ref={ref}
      id={`row-${finding.id}`}
      className={`row${active ? " active" : ""}${choice ? "" : " open"}`}
      tabIndex={active ? 0 : -1}
      aria-current={active || undefined}
      onClick={() => onPick(finding.id)}
      onFocus={() => onPick(finding.id)}
    >
      <div className="row-top">
        <Chip category={finding.category} />
        <span className="state">{choice === "remove" ? "Removing" : choice === "keep" ? "Keeping" : "Undecided"}</span>
      </div>
      <div className="value">{value}</div>
      <p className="why">{finding.reason}</p>
      <div className="choices">
        {(["remove", "keep"] as const).map((c) => (
          <button
            key={c}
            type="button"
            className="choice"
            tabIndex={active ? 0 : -1}
            aria-pressed={choice === c}
            aria-label={`${c === "remove" ? "Remove" : "Keep"}: ${value}`}
            onClick={() => onDecide(finding.id, c)}
          >
            <Icon name={c === "remove" ? "check" : "keep"} />
            {c === "remove" ? "Remove" : "Keep"}
            <kbd aria-hidden="true">{c === "remove" ? "R" : "I"}</kbd>
          </button>
        ))}
      </div>
    </li>
  );
});

interface Props {
  analysis: Analysis;
  decisions: Decisions;
  added: AddedSpan[];
  activeId: string | null;
  onPick: (id: string) => void;
  onDecide: (id: string, choice: Choice) => void;
  onDecideAll: () => void;
  onClear: () => void;
  onUndo: (index: number) => void;
}

export function FindingsRail(props: Props) {
  const { analysis, decisions, added, activeId } = props;
  const review = analysis.findings.filter((f) => f.needs_review);
  const automatic = analysis.findings.filter((f) => !f.needs_review);
  const value = (r: { start: number; end: number }) => sliceCodePoints(analysis.chars, r);

  return (
    <div className="rail-scroll">
      <section aria-labelledby="review-title">
        <div className="section-head">
          <h2 id="review-title">Needs your decision ({review.length})</h2>
          {review.length > 0 && (
            <div className="bulk">
              <button type="button" className="quiet" onClick={props.onDecideAll}>
                Remove all
              </button>
              <button type="button" className="quiet" onClick={props.onClear} disabled={Object.keys(decisions).length === 0}>
                Clear
              </button>
            </div>
          )}
        </div>
        {review.length === 0 ? (
          <p className="empty">Nothing was flagged as doubtful. Still read the output for anything missed.</p>
        ) : (
          <ul className="rows">
            {review.map((f) => (
              <ReviewRow
                key={f.id}
                finding={f}
                value={value(f)}
                choice={decisions[f.id]}
                active={activeId === f.id}
                onPick={props.onPick}
                onDecide={props.onDecide}
              />
            ))}
          </ul>
        )}
      </section>

      {added.length > 0 && (
        <section aria-labelledby="added-title">
          <div className="section-head">
            <h2 id="added-title">Marked by you ({added.length})</h2>
          </div>
          <ul className="compact">
            {added.map((a, i) => (
              <li key={`${a.start}-${a.end}-${i}`}>
                <Chip category={a.category} />
                <span className="value">{value(a)}</span>
                <button type="button" className="quiet" onClick={() => props.onUndo(i)} aria-label={`Undo mark: ${value(a)}`}>
                  <Icon name="undo" /> Undo
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {automatic.length > 0 && (
        <details>
          <summary>Covered automatically ({automatic.length})</summary>
          <ul className="compact">
            {automatic.map((f) => (
              <li key={f.id}>
                <Chip category={f.category} />
                <button type="button" className="value link" onClick={() => props.onPick(f.id)}>
                  {value(f)}
                </button>
                {staysUnderRules(f.category, analysis.profile) && <span className="state">Stays under US rules</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

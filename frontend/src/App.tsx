import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ApiError, exportNote, health, redact, type ExportReply, type Health } from "./api.ts";
import type { AddedSpan, Analysis, Choice, Decisions, Profile } from "./types.ts";
import { segments, selectionRange, toCodePoints } from "./lib/offsets.ts";
import { CATEGORIES } from "./lib/categories.ts";
import { auditRecord, download } from "./lib/download.ts";
import { buildReversible, restoreReply } from "./lib/reidentify.ts";
import { SAMPLE } from "./lib/sample.ts";
import { NoteView } from "./components/NoteView.tsx";
import { FindingsRail } from "./components/FindingsRail.tsx";
import { Icon } from "./components/Icons.tsx";

const MAX_CHARS = 100_000;
type Tab = "note" | "output";

const HEALTH_TEXT: Record<Health, string> = {
  checking: "Checking detectors",
  ready: "Rules + local model",
  demo: "Browser preview · rules only",
  "no-model": "Local model missing: checks will fail",
  unreachable: "Local server not reachable",
};

const errorMessage = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Retry.");

export function App() {
  const [detectors, setDetectors] = useState<Health>("checking");
  const [text, setText] = useState("");
  const [profile, setProfile] = useState<Profile>("us");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [decisions, setDecisions] = useState<Decisions>({});
  const [added, setAdded] = useState<AddedSpan[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("note");
  const [markAs, setMarkAs] = useState("NAME");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error?: boolean }>({ text: "" });
  const [exported, setExported] = useState<{ decisions: Decisions; added: AddedSpan[]; reply: ExportReply } | null>(null);
  const [exportError, setExportError] = useState("");
  const [retry, setRetry] = useState(0);
  const [replyDraft, setReplyDraft] = useState("");
  // Only the reply to the latest request may change what is on screen.
  const runSeq = useRef(0);
  const refreshSeq = useRef(0);
  const noteRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    void health().then(setDetectors);
  }, []);

  const length = useMemo(() => toCodePoints(text).length, [text]);
  const review = useMemo(() => analysis?.findings.filter((f) => f.needs_review) ?? [], [analysis]);
  const marks = useMemo(() => (analysis ? segments(analysis.findings, added) : []), [analysis, added]);
  const left = review.filter((f) => !decisions[f.id]).length;
  const needsExport = analysis !== null && left === 0 && (review.length > 0 || added.length > 0);
  const current = exported && exported.decisions === decisions && exported.added === added ? exported.reply : null;
  // The text that may leave the app: null until every review item is decided.
  const final = analysis === null || left > 0 ? null : needsExport ? (current?.output ?? null) : analysis.output;
  const reversible = useMemo(() => {
    if (!analysis || left > 0) return null;
    const kept = analysis.findings.filter((f) => !(f.needs_review && decisions[f.id] === "keep"));
    const merged = [...kept];
    added.forEach((span, idx) => {
      if (!merged.some((f) => span.start < f.end && f.start < span.end)) {
        merged.push({ ...span, id: `added-${idx}`, needs_review: false, reason: "manual" });
      }
    });
    return buildReversible(analysis.text, merged);
  }, [analysis, left, decisions, added]);
  const restored = useMemo(
    () => (reversible ? restoreReply(replyDraft, reversible.tokenMap) : { restored: "", replacedCount: 0 }),
    [reversible, replyDraft],
  );

  useEffect(() => {
    const seq = ++refreshSeq.current;
    setExportError("");
    if (!analysis || !needsExport) return;
    exportNote(analysis.text, analysis.profile, decisions, added).then(
      (reply) => {
        if (seq === refreshSeq.current) setExported({ decisions, added, reply });
      },
      (e: unknown) => {
        if (seq === refreshSeq.current) setExportError(errorMessage(e));
      },
    );
  }, [analysis, needsExport, decisions, added, retry]);

  // A new result removes the control that had focus. Put it on the first open item so the
  // review shortcuts work at once, but never take it from a control that still has it.
  useEffect(() => {
    const first = analysis?.findings.find((f) => f.needs_review);
    if (first && document.activeElement === document.body) document.getElementById(`row-${first.id}`)?.focus();
  }, [analysis]);

  function discard() {
    runSeq.current++;
    refreshSeq.current++;
    setAnalysis(null);
    setDecisions({});
    setAdded([]);
    setActiveId(null);
    setExported(null);
    setExportError("");
    setReplyDraft("");
    setBusy(false);
    setTab("note");
  }

  async function run(withProfile: Profile) {
    if (!text.trim()) return setNotice({ text: "The note is empty. Paste a note or load the sample.", error: true });
    if (length > MAX_CHARS) return setNotice({ text: "The note is over 100,000 characters. Shorten it.", error: true });
    discard();
    const seq = runSeq.current;
    setBusy(true);
    setNotice({ text: "Checking the note on this machine…" });
    try {
      const reply = await redact(text, withProfile);
      if (seq !== runSeq.current) return;
      const first = reply.findings.find((f) => f.needs_review);
      const doubtful = reply.findings.filter((f) => f.needs_review).length;
      setAnalysis({ ...reply, text, chars: toCodePoints(text), profile: withProfile });
      setActiveId(first?.id ?? null);
      const n = reply.findings.length;
      setNotice({ text: `${n} finding${n === 1 ? "" : "s"}, ${doubtful} for review.` });
    } catch (e) {
      if (seq !== runSeq.current) return;
      setNotice({ text: errorMessage(e), error: true });
      void health().then(setDetectors);
    } finally {
      if (seq === runSeq.current) setBusy(false);
    }
  }

  function changeProfile(next: Profile) {
    setProfile(next);
    if (analysis || busy) void run(next);
  }

  function edit(next: string, message = "") {
    setText(next);
    discard();
    setNotice({ text: message });
  }

  const decide = useCallback((id: string, choice: Choice) => {
    setDecisions((d) => ({ ...d, [id]: choice }));
    setActiveId(id);
  }, []);

  function move(step: 1 | -1, onlyOpen = false, justDecided?: string) {
    const count = review.length;
    const at = review.findIndex((f) => f.id === activeId);
    const from = at >= 0 ? at : step > 0 ? -1 : 0;
    for (let i = 1; i <= count; i++) {
      const f = review[(((from + step * i) % count) + count) % count];
      if (onlyOpen && (decisions[f.id] || f.id === justDecided)) continue;
      setActiveId(f.id);
      document.getElementById(`row-${f.id}`)?.focus();
      return;
    }
  }

  function markSelection() {
    if (!analysis) return;
    const pane = noteRef.current;
    const sel = window.getSelection();
    if (!pane || !sel || sel.rangeCount === 0 || sel.isCollapsed) {
      return setNotice({ text: "Select text in the annotated note first.", error: true });
    }
    const range = sel.getRangeAt(0);
    if (!pane.contains(range.startContainer) || !pane.contains(range.endContainer)) {
      return setNotice({ text: "Select text inside the annotated note only.", error: true });
    }
    const offset = (node: Node, off: number) => {
      const before = document.createRange();
      before.setStart(pane, 0);
      before.setEnd(node, off);
      return before.toString().length;
    };
    const span = selectionRange(
      analysis.chars,
      offset(range.startContainer, range.startOffset),
      offset(range.endContainer, range.endOffset),
    );
    if (!span) return setNotice({ text: "The selection is only whitespace.", error: true });
    setAdded((a) => [...a, { ...span, category: markAs }]);
    sel.removeAllRanges();
    setNotice({ text: "Marked. It will be removed from the output." });
  }

  // Single-letter shortcuts work only while focus is inside the workbench.
  function onKeyDown(e: KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (!analysis || e.ctrlKey || e.metaKey || e.altKey || target.closest("select, input, textarea")) return;
    const key = e.key.toLowerCase();
    const inList = target.closest(".rows") !== null;
    if (key === "j" || (inList && key === "arrowdown")) move(1);
    else if (key === "k" || (inList && key === "arrowup")) move(-1);
    else if (key === "n") move(1, true);
    else if (key === "m" && tab === "note") markSelection();
    else if ((key === "r" || key === "i") && !e.repeat && review.some((f) => f.id === activeId)) {
      decide(activeId!, key === "r" ? "remove" : "keep");
      move(1, true, activeId!);
    } else return;
    e.preventDefault();
  }

  async function copy() {
    if (final === null) return;
    try {
      await navigator.clipboard.writeText(final);
      setNotice({ text: "Output copied. Read it before you share it." });
    } catch {
      setNotice({ text: "Copy failed. Select the output text and copy it by hand.", error: true });
    }
  }

  async function saveAudit() {
    if (!analysis || final === null) return;
    try {
      const record = await auditRecord(analysis, decisions, added, final);
      download("veil-audit.json", JSON.stringify(record, null, 2), "application/json");
    } catch {
      setNotice({ text: "Could not build the audit file. Open Veil at 127.0.0.1 and retry.", error: true });
    }
  }

  function tabKeys(e: KeyboardEvent) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const next: Tab = tab === "note" ? "output" : "note";
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
    e.preventDefault();
  }

  return (
    <div className="app">
      <header className="bar">
        <h1>
          <Icon name="shield" /> Veil <span>clinical note de-identification</span>
        </h1>
        <p className={`badge ${detectors}`} role="status">
          {HEALTH_TEXT[detectors]}
        </p>
        <p className="framing">Runs locally on this machine · review every finding before sharing</p>
      </header>

      <div className="controls">
        <fieldset>
          <legend>Jurisdiction and mode</legend>
          {(
            [
              ["us", "US · Safe Harbor"],
              ["eu", "EU · GDPR"],
            ] as const
          ).map(([value, label]) => (
            <label key={value} className="segment">
              <input type="radio" name="profile" checked={profile === value} onChange={() => changeProfile(value)} />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
        <p className="mode-help">
          {profile === "us"
            ? "Removes Safe Harbor identifiers where detected. Occupation and sensitive traits stay."
            : "Also removes occupation and sensitive traits, bands ages and numbers repeated names."}
        </p>
        <p className={notice.error ? "notice error" : "notice"} role="status" aria-live="polite">
          {notice.text}
        </p>
      </div>

      <main className="workbench" onKeyDown={onKeyDown}>
        <section className="document" aria-label="Note">
          {analysis === null ? (
            <>
              <div className="doc-head">
                <label htmlFor="note-input">Clinical note (English)</label>
                <button type="button" onClick={() => edit(SAMPLE, "Made-up sample loaded.")}>
                  Load sample note
                </button>
              </div>
              <textarea
                id="note-input"
                className="note"
                spellCheck={false}
                value={text}
                placeholder="Paste a clinical note here, or load the made-up sample."
                onChange={(e) => edit(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !busy) void run(profile);
                }}
              />
              <div className="doc-foot">
                <span className={length > MAX_CHARS ? "count error" : "count"}>
                  {length.toLocaleString("en-US")} / 100,000 characters
                </span>
                <button type="button" className="primary" onClick={() => void run(profile)} disabled={busy}>
                  {busy ? "Checking…" : "Find identifiers"} <kbd aria-hidden="true">Ctrl Enter</kbd>
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="doc-head">
                <div role="tablist" aria-label="Document view" onKeyDown={tabKeys}>
                  {(
                    [
                      ["note", "Annotated note"],
                      ["output", "De-identified output"],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      id={`tab-${id}`}
                      type="button"
                      role="tab"
                      aria-selected={tab === id}
                      aria-controls="doc-panel"
                      tabIndex={tab === id ? 0 : -1}
                      onClick={() => setTab(id)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <button type="button" onClick={() => edit(text)}>
                  Edit note
                </button>
              </div>

              <div id="doc-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="panel">
                {tab === "note" ? (
                  <NoteView
                    ref={noteRef}
                    analysis={analysis}
                    segments={marks}
                    decisions={decisions}
                    activeId={activeId}
                    onPick={setActiveId}
                  />
                ) : (
                  <>
                    <pre className="note" tabIndex={0} aria-label="De-identified output">
                      {final ?? analysis.output}
                    </pre>
                    {reversible && (
                      <section className="reidentify-panel" aria-label="Restore AI reply">
                        <div className="reidentify-head">
                          <strong>Reversible tokens &amp; reply restore (stays in memory)</strong>
                          <button
                            type="button"
                            onClick={() => void navigator.clipboard.writeText(reversible.redacted)}
                          >
                            Copy tokenized copy
                          </button>
                        </div>
                        <textarea
                          className="reidentify-input"
                          rows={4}
                          value={replyDraft}
                          onChange={(e) => setReplyDraft(e.target.value)}
                          placeholder="Paste an AI reply containing tokens like [NAME_1], [ID_1], [PHONE_1] to restore original values locally…"
                        />
                        {replyDraft && (
                          <div className="reidentify-out">
                            <span className="count">
                              Restored {restored.replacedCount} token{restored.replacedCount === 1 ? "" : "s"} locally
                              (never sent anywhere).
                            </span>
                            <pre className="note" aria-label="Restored reply">
                              {restored.restored}
                            </pre>
                          </div>
                        )}
                      </section>
                    )}
                  </>
                )}
              </div>

              {tab === "note" ? (
                <div className="doc-foot">
                  <span className="legend">
                    <mark className="review">undecided</mark>
                    <mark className="removed">removing</mark>
                    <mark className="kept">kept</mark>
                    <mark className="added">marked by you</mark>
                  </span>
                  <span className="marker">
                    <label htmlFor="mark-as">Mark selected text as</label>
                    <select id="mark-as" value={markAs} onChange={(e) => setMarkAs(e.target.value)}>
                      {Object.entries(CATEGORIES).map(([value, [label]]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <button type="button" onClick={markSelection}>
                      Mark <kbd aria-hidden="true">M</kbd>
                    </button>
                  </span>
                </div>
              ) : (
                <div className="doc-foot">
                  <span className="count">
                    {final !== null
                      ? `${analysis.label}. This is what will be exported.`
                      : left > 0
                        ? "Preview with every finding removed. Your Keep choices and marked text apply once all items are decided."
                        : "This preview does not yet include your latest choices."}
                  </span>
                </div>
              )}
            </>
          )}
        </section>

        <aside className="rail" aria-label="Findings">
          {analysis === null ? (
            <div className="rail-scroll intro">
              <h2>{busy ? "Checking the note" : "How a review works"}</h2>
              {busy ? (
                <div className="skeleton" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </div>
              ) : (
                <>
                  <ol>
                    <li>Two local detectors highlight possible identifiers.</li>
                    <li>You remove or keep each doubtful one, and mark anything missed.</li>
                    <li>Copy and download unlock when nothing is left undecided.</li>
                  </ol>
                  <p>Detection can miss identifiers. Read the whole output before you use it.</p>
                </>
              )}
            </div>
          ) : (
            <>
              <FindingsRail
                analysis={analysis}
                decisions={decisions}
                added={added}
                activeId={activeId}
                onPick={setActiveId}
                onDecide={decide}
                onDecideAll={() => setDecisions(Object.fromEntries(review.map((f) => [f.id, "remove" as const])))}
                onClear={() => setDecisions({})}
                onUndo={(index) => setAdded((a) => a.filter((_, i) => i !== index))}
              />
              <div className="export">
                <p className={left > 0 || exportError ? "progress open" : "progress"} role="status">
                  <Icon name={left > 0 || exportError ? "alert" : "check"} />
                  {exportError ||
                    (left > 0
                      ? `${left} of ${review.length} still need a decision`
                      : final === null
                        ? "Updating the output…"
                        : "Ready. Read the output before sharing.")}
                </p>
                {exportError && (
                  <button type="button" onClick={() => setRetry((n) => n + 1)}>
                    Retry
                  </button>
                )}
                <div className="actions">
                  <button type="button" className="primary" disabled={final === null} onClick={() => void copy()}>
                    <Icon name="copy" /> Copy output
                  </button>
                  <button
                    type="button"
                    disabled={final === null}
                    onClick={() => final !== null && download("veil-safe-copy.txt", final, "text/plain")}
                  >
                    <Icon name="download" /> Text .txt
                  </button>
                  <button type="button" disabled={final === null} onClick={() => void saveAudit()}>
                    <Icon name="download" /> Audit .json
                  </button>
                </div>
                <p className="keys">
                  <kbd>J</kbd> <kbd>K</kbd> move <kbd>R</kbd> remove <kbd>I</kbd> keep <kbd>N</kbd> next open
                </p>
              </div>
            </>
          )}
        </aside>
      </main>

      <footer>
        Output is de-identified to the rule set&apos;s list of identifier kinds, where they were detected. It does not
        guarantee that a person cannot be identified.
      </footer>
    </div>
  );
}

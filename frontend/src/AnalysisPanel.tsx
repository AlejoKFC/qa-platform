import { useEffect, useRef, useState } from "react";
import { Alert, ApiError, Evaluation, submitReview } from "./api";
import { scoreClass, STATUS_LABEL } from "./hooks";
import { isSubmitKey, isTyping } from "./shortcuts";
import { activeSeconds, clearActiveSeconds } from "./reviewTimer";
import { clearDraft, loadDraft, saveDraft } from "./session";

const SEVERITY: Record<Alert["severity"], string> = { high: "High", medium: "Medium", low: "Low" };
const SEVERITY_ORDER: Alert["severity"][] = ["high", "medium", "low"];

const readable = (type: string) => {
  const text = type.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** Most serious first, so the alert that put the case at the top of the queue is the first one read. */
const bySeverity = (alerts: Alert[]) =>
  [...alerts].sort((a, b) => SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity));

type Props = {
  token: string;
  interactionId: number;
  contentLength: number;
  evaluation: Evaluation;
  focusId: string | null;
  onShowInConversation: (criterionId: string) => void;
  /** On narrow screens the panel may be behind the Conversation tab: bring it forward. */
  onReveal: () => void;
  onChange: (evaluation: Evaluation) => void;
  /** Someone else decided this case first: reload it to show their decision. */
  onStale: (message: string) => void;
  onError: (error: unknown) => void;
};

export default function AnalysisPanel({ token, interactionId, contentLength, evaluation, focusId, onShowInConversation, onReveal, onChange, onStale, onError }: Props) {
  const applicable = evaluation.criteria.filter((c) => c.applicable);
  const aiHasScores = applicable.every((c) => c.score !== null);
  const aiValues = Object.fromEntries(applicable.map((c) => [c.id, c.score === null ? "" : String(c.score)]));
  const [draft] = useState(() => loadDraft(interactionId));
  const [values, setValues] = useState<Record<string, string>>(() => draft?.values ?? aiValues);
  const [note, setNote] = useState(
    draft?.note ?? (evaluation.status === "on_hold" ? (evaluation.review_note ?? "") : ""),
  );
  useEffect(() => {
    const open = evaluation.status === "pending" || evaluation.status === "on_hold";
    const edited = note.trim() !== "" || applicable.some((c) => (values[c.id] ?? "") !== aiValues[c.id]);
    if (open && edited) saveDraft(interactionId, { values, note });
    else clearDraft(interactionId);
  }, [values, note]);
  const [busy, setBusy] = useState(false);
  const [holdError, setHoldError] = useState<string | null>(null);
  const [noteOpen, setNoteOpen] = useState(note !== "" || evaluation.status === "on_hold");
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  const openNote = () => {
    onReveal();
    setNoteOpen(true);
    requestAnimationFrame(() => noteRef.current?.focus());
  };

  // "Show in conversation" and clicks on a highlight land on the criterion they belong to.
  useEffect(() => {
    if (!focusId) return;
    const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    panelRef.current
      ?.querySelector(`#crit-${CSS.escape(focusId)}`)
      ?.scrollIntoView({ block: "center", behavior: smooth ? "smooth" : "auto" });
  }, [focusId]);

  const open = evaluation.status === "pending" || evaluation.status === "on_hold";
  const parsed = applicable.map((c) => ({ id: c.id, value: values[c.id] === "" ? NaN : Number(values[c.id]) }));
  const valid = parsed.every((p) => Number.isInteger(p.value) && p.value >= 0 && p.value <= 100);
  const changed = !aiHasScores || applicable.some((c) => Number(values[c.id]) !== c.score);
  const total = evaluation.final_total ?? evaluation.ai_total;

  const send = async (action: "approve" | "correct" | "hold") => {
    setBusy(true);
    setHoldError(null);
    try {
      const timing = { active_seconds: activeSeconds(interactionId) };
      const body =
        action === "correct"
          ? { action, scores: Object.fromEntries(parsed.map((p) => [p.id, p.value])), note, ...timing }
          : { action, note, ...timing };
      const updated = await submitReview(token, interactionId, body);
      clearActiveSeconds(interactionId); // this session's time is now stored on the server
      clearDraft(interactionId);
      onChange(updated);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) onStale(err.message);
      else onError(err);
    } finally {
      setBusy(false);
    }
  };

  const hold = () => {
    if (note.trim().length < 3) {
      setHoldError("Add a note explaining why this analysis stays in review.");
      openNote();
      return;
    }
    send("hold");
  };
  const primary = () => send(changed ? "correct" : "approve");

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!open || busy) return;
      if ((event.target as HTMLElement | null)?.closest?.(".list-pane")) return; // typing a search
      if (isSubmitKey(event)) {
        event.preventDefault();
        if (valid) primary();
      } else if (!isTyping(event) && event.key.toLowerCase() === "h") {
        event.preventDefault();
        openNote();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <section className="analysis" aria-label="AI analysis" ref={panelRef}>
      <header className="analysis-head">
        <div>
          <h3>AI analysis</h3>
          <p className="meta">
            <span className={`state ${evaluation.status}`}>{STATUS_LABEL[evaluation.status]}</span> · generated by {evaluation.provider} · rubric v{evaluation.rubric_version}
            {evaluation.rubric_source_filename ? ` (${evaluation.rubric_source_filename})` : ""}
          </p>
        </div>
        {total !== null && (
          <p className={`eval-total score ${scoreClass(total)}`}>
            {total} / 100
            {evaluation.final_total !== null && evaluation.ai_total !== evaluation.final_total && (
              <span className="was"> (AI proposed {evaluation.ai_total ?? "no score"})</span>
            )}
          </p>
        )}
      </header>
      {evaluation.topic && (
        <p className="meta topic-line">
          Contact reason: <span className="topic-tag">{evaluation.topic}</span>
        </p>
      )}
      {evaluation.analyzed_chars !== null && (
        <p className="notice" role="note">
          <strong>Partial analysis.</strong> This conversation is long, so the AI read the beginning and the end (
          {evaluation.analyzed_chars.toLocaleString("en-US")} of {contentLength.toLocaleString("en-US")} characters).
          Check the middle part yourself before approving.
        </p>
      )}
      <details className="how">
        <summary>How the total works</summary>
        <p className="meta">
          The total is the weighted average of the criteria that apply. A critical criterion that fails raises an alert
          instead of being averaged away.
        </p>
      </details>

      {evaluation.status === "on_hold" && (
        <p className="notice" role="note">
          Kept in review{evaluation.review_note ? `: ${evaluation.review_note}` : "."}
        </p>
      )}

      {evaluation.alerts.length > 0 && (
        <section className="alerts" aria-label="Alerts">
          <p className="alerts-summary">
            Alerts
            {SEVERITY_ORDER.map((severity) => {
              const count = evaluation.alerts.filter((a) => a.severity === severity).length;
              return count > 0 ? <span key={severity} className={`sev-count ${severity}`}>{count} {severity}</span> : null;
            })}
          </p>
          <ul className="alert-list">
            {bySeverity(evaluation.alerts).map((a, i) => (
              <li key={i} className={a.severity}>
                <span className={`sev ${a.severity}`}>{SEVERITY[a.severity]}</span>
                <span className="alert-type">{readable(a.type)}</span>
                <span className="alert-evidence">{a.evidence}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <ul className="criteria">
        {evaluation.criteria.map((c) => {
          const shown = c.final_score ?? c.score;
          return (
            <li key={c.id} id={`crit-${c.id}`} className={focusId === c.id ? "focus" : ""}>
              <div className="head">
                <span className="crit-name">
                  {c.name}
                  {c.critical && <span className="crit-flag">Critical</span>}
                </span>
                {!c.applicable ? (
                  <span className="meta">Does not apply</span>
                ) : open ? (
                  <input
                    className="score-input"
                    type="number"
                    min={0}
                    max={100}
                    inputMode="numeric"
                    aria-label={`Score for ${c.name}`}
                    value={values[c.id]}
                    onChange={(e) => setValues({ ...values, [c.id]: e.target.value })}
                  />
                ) : (
                  <span className={`score ${scoreClass(shown ?? 0)}`}>
                    {c.final_score}
                    {c.final_score !== c.score && <span className="was"> (AI: {c.score})</span>}
                  </span>
                )}
              </div>
              {c.applicable && shown !== null && (
                <span className={`bar static ${scoreClass(shown)}`} aria-hidden="true">
                  <i style={{ width: `${shown}%` }} />
                </span>
              )}
              {c.applicable && (
                <>
                  <p className="why"><strong>Why this score: </strong>{c.evidence || "No explanation was provided."}</p>
                  {c.quotes.length > 0 ? (
                    <div className="evidence">
                      <span className="meta">Evidence in the conversation</span>
                      {c.quotes.map((q, i) => (
                        <blockquote key={i} className={(shown ?? 100) < 70 ? "fail" : "ok"}>{q}</blockquote>
                      ))}
                      <button type="button" className="text-link" onClick={() => onShowInConversation(c.id)}>
                        Show in conversation →
                      </button>
                    </div>
                  ) : (
                    (shown ?? 100) < 70 && (
                      <p className="meta">The issue is something missing from the conversation, so there is nothing to highlight.</p>
                    )
                  )}
                </>
              )}
              <figure className="citation">
                <figcaption>
                  Rubric{c.source_ref ? ` · ${c.source_ref.toLowerCase()}` : ""} · weight {c.weight}
                  {c.critical ? " · critical" : ""}
                </figcaption>
                <blockquote>{c.description}</blockquote>
                {c.source && (
                  <details className="source">
                    <summary>Original text in {evaluation.rubric_source_filename ?? "the company rubric"} (v{evaluation.rubric_version})</summary>
                    <code>{c.source}</code>
                  </details>
                )}
              </figure>
            </li>
          );
        })}
      </ul>

      {open ? (
        <div className="review-actions">
          {draft && <p className="meta" role="status">Restored the unsaved changes you made earlier.</p>}
          {!valid && <p className="error">Each score must be a whole number between 0 and 100.</p>}
          {holdError && <p className="error" role="alert">{holdError}</p>}
          {noteOpen && (
            <label className="note-field">
              Note {evaluation.status === "on_hold" ? "(required to keep it in review)" : "(useful for coaching; required to keep it in review)"}
              <textarea ref={noteRef} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={2} />
            </label>
          )}
          <div className="action-row">
            <button type="button" className="primary" onClick={primary} disabled={busy || !valid}>
              {busy ? "Saving…" : changed ? "Save my correction" : "Approve AI score"}
              <kbd className="on-dark">Ctrl ↵</kbd>
            </button>
            <button type="button" className="secondary" onClick={hold} disabled={busy}>
              Keep in review <kbd>H</kbd>
            </button>
            {!noteOpen && (
              <button type="button" className="text-link" onClick={openNote}>Add note</button>
            )}
          </div>
        </div>
      ) : (
        <p className="meta closed-review">
          {evaluation.review_seconds !== null ? `Reviewed in ${evaluation.review_seconds} s. ` : ""}
          {evaluation.review_note ? `Note: ${evaluation.review_note}` : ""}
        </p>
      )}
    </section>
  );
}

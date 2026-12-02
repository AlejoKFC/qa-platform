import { CSSProperties, useState } from "react";
import { Alert, Evaluation, submitReview } from "./api";
import { CountUp, scoreClass } from "./hooks";

const SEVERITY_LABEL: Record<Alert["severity"], string> = { high: "Alta", medium: "Media", low: "Baja" };
const STATUS_LABEL = { pending: "Pendiente de tu revisión", approved: "Aprobada", corrected: "Corregida" } as const;

type Props = {
  token: string;
  interactionId: number;
  evaluation: Evaluation;
  onChange: (evaluation: Evaluation) => void;
  onError: (error: unknown) => void;
};

export default function ReviewPanel({ token, interactionId, evaluation, onChange, onError }: Props) {
  const applicable = evaluation.criteria.filter((c) => c.applicable);
  const aiHasScores = applicable.every((c) => c.score !== null);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(applicable.map((c) => [c.id, c.score === null ? "" : String(c.score)])),
  );
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const pending = evaluation.status === "pending";
  const parsed = applicable.map((c) => ({ id: c.id, value: values[c.id] === "" ? NaN : Number(values[c.id]) }));
  const valid = parsed.every((p) => Number.isInteger(p.value) && p.value >= 0 && p.value <= 100);
  const changed = !aiHasScores || applicable.some((c) => Number(values[c.id]) !== c.score);

  const submit = async () => {
    setBusy(true);
    try {
      const body =
        changed || !aiHasScores
          ? {
              action: "correct" as const,
              scores: Object.fromEntries(parsed.map((p) => [p.id, p.value])),
              note,
            }
          : { action: "approve" as const, note };
      onChange(await submitReview(token, interactionId, body));
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  };

  const total = evaluation.final_total ?? evaluation.ai_total;
  return (
    <section className="evaluation" aria-label="Evaluación de la IA">
      <h3>Evaluación de la IA (rúbrica v{evaluation.rubric_version})</h3>
      <p className="meta">
        {STATUS_LABEL[evaluation.status]} · generada por {evaluation.provider}
      </p>
      {total !== null && (
        <p className={`eval-total score ${scoreClass(total)}`}>
          <CountUp value={total} /> / 100
          {evaluation.final_total !== null && evaluation.ai_total !== evaluation.final_total && (
            <span className="was"> (la IA propuso {evaluation.ai_total ?? "sin puntaje"})</span>
          )}
        </p>
      )}

      <ul className="criteria">
        {evaluation.criteria.map((c, index) => (
          <li key={c.id}>
            <div className="head">
              <span>{c.description}</span>
              {!c.applicable ? (
                <span className="meta">No aplica</span>
              ) : pending ? (
                <input
                  className="score-input"
                  type="number"
                  min={0}
                  max={100}
                  inputMode="numeric"
                  aria-label={`Puntaje para: ${c.description}`}
                  value={values[c.id]}
                  onChange={(e) => setValues({ ...values, [c.id]: e.target.value })}
                />
              ) : (
                <span>
                  {c.final_score}
                  {c.final_score !== c.score && <span className="was"> (IA: {c.score})</span>}
                </span>
              )}
            </div>
            {c.applicable && (c.final_score ?? c.score) !== null && (
              <span className={`bar ${scoreClass((c.final_score ?? c.score) as number)}`} aria-hidden="true">
                <i style={{ "--w": `${c.final_score ?? c.score}%`, "--d": `${index * 70}ms` } as CSSProperties} />
              </span>
            )}
            <div className="meta">
              Peso {c.weight}
              {c.critical ? " · Criterio crítico" : ""}
              {pending && c.score !== null && c.applicable ? ` · IA propuso ${c.score}` : ""}
            </div>
            {c.evidence && <div className="meta">{c.evidence}</div>}
          </li>
        ))}
      </ul>

      {evaluation.alerts.length > 0 && (
        <ul className="alert-list">
          {evaluation.alerts.map((a, i) => (
            <li key={i}>
              <span className={`sev ${a.severity}`}>Severidad {SEVERITY_LABEL[a.severity]}</span>
              {" · "}
              {a.type.replace(/_/g, " ")}
              <div className="meta">{a.evidence}</div>
            </li>
          ))}
        </ul>
      )}

      {pending ? (
        <div className="review-actions">
          <label>
            Nota para el coaching (opcional)
            <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={2} />
          </label>
          {!valid && <p className="error">Cada puntaje debe ser un entero entre 0 y 100.</p>}
          <button type="button" className="primary" onClick={submit} disabled={busy || !valid}>
            {busy ? "Guardando…" : changed ? "Guardar mi corrección" : "Aprobar puntaje de la IA"}
          </button>
        </div>
      ) : (
        <p className="meta">
          {evaluation.review_seconds !== null ? `Revisada en ${evaluation.review_seconds} s. ` : ""}
          {evaluation.review_note ? `Nota: ${evaluation.review_note}` : ""}
        </p>
      )}
    </section>
  );
}

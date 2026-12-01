import { useEffect, useState } from "react";
import {
  Alert,
  ApiError,
  getInteraction,
  InteractionDetail,
  InteractionSummary,
  listInteractions,
  Me,
} from "./api";

const formatDate = (iso: string) =>
  new Date(iso).toLocaleString("es-CO", { dateStyle: "medium", timeStyle: "short" });

const CHANNEL_LABEL = { chat: "Chat", email: "Email" } as const;
const SEVERITY_LABEL: Record<Alert["severity"], string> = { high: "Alta", medium: "Media", low: "Baja" };

// Umbrales provisionales: se validan con analistas reales antes de usarse para decisiones.
const scoreClass = (score: number) => (score >= 80 ? "good" : score >= 60 ? "warn" : "bad");

type Props = { token: string; me: Me; onSignOut: () => void };

export default function Workspace({ token, me, onSignOut }: Props) {
  const [items, setItems] = useState<InteractionSummary[] | null>(null);
  const [selected, setSelected] = useState<InteractionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handle = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) onSignOut();
    else setError(err instanceof Error ? err.message : "Error inesperado");
  };

  useEffect(() => {
    listInteractions(token).then(setItems).catch(handle);
  }, [token]);

  const open = (id: number) => {
    setError(null);
    getInteraction(token, id).then(setSelected).catch(handle);
  };

  return (
    <div className="workspace">
      <header className="campaign-bar">
        <div className="brand-line">
          <img
            className="brand-logo"
            src="/logo-horatio-white.svg"
            alt="Horatio"
            onError={(e) => (e.currentTarget.style.display = "none")}
          />
          <span className="campaign-swatch" aria-hidden="true" />
          <h1>{me.campaign.name}</h1>
        </div>
        <div className="session">
          <span>{me.username}</span>
          <button type="button" className="link" onClick={onSignOut}>
            Salir
          </button>
        </div>
      </header>

      {error && (
        <p className="error banner" role="alert">
          {error}
        </p>
      )}

      <div className="panes">
        <section aria-label="Interacciones" className="list-pane">
          <h2>Interacciones</h2>
          {items === null ? (
            <p className="status">Cargando…</p>
          ) : items.length === 0 ? (
            <p className="status">
              Aún no hay interacciones en esta campaña. Pide al equipo de desarrollo que las cargue.
            </p>
          ) : (
            <ul>
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className="row"
                    aria-current={selected?.id === item.id}
                    onClick={() => open(item.id)}
                  >
                    <span className="row-top">
                      <span className="row-meta">
                        <span className="channel">{CHANNEL_LABEL[item.channel]}</span>
                        {item.agent_name} · {formatDate(item.occurred_at)}
                      </span>
                      {item.ai_total !== null ? (
                        <span className={`score ${scoreClass(item.ai_total)}`}>{item.ai_total}</span>
                      ) : (
                        <span className="pending-eval">{item.evaluated ? "Sin puntaje" : "Sin evaluar"}</span>
                      )}
                    </span>
                    {item.alert_count > 0 && (
                      <span className="alerts-count">
                        {item.alert_count} {item.alert_count === 1 ? "alerta" : "alertas"}
                      </span>
                    )}
                    <span className="row-preview">{item.preview}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Detalle" className="detail-pane">
          {selected ? (
            <>
              <h2>
                {CHANNEL_LABEL[selected.channel]} de {selected.agent_name}
              </h2>
              <p className="detail-date">{formatDate(selected.occurred_at)}</p>
              <div className="transcript">
                {selected.content.split("\n").map((line, index) => {
                  const [speaker, ...rest] = line.split(": ");
                  const hasSpeaker = rest.length > 0 && speaker.length < 20;
                  return (
                    <p key={index}>
                      {hasSpeaker ? <strong>{speaker}: </strong> : null}
                      {hasSpeaker ? rest.join(": ") : line}
                    </p>
                  );
                })}
              </div>
              {selected.evaluation ? (
                <section className="evaluation" aria-label="Evaluación de la IA">
                  <h3>Evaluación de la IA (rúbrica v{selected.evaluation.rubric_version})</h3>
                  <p className="meta">Pendiente de tu revisión</p>
                  {selected.evaluation.ai_total !== null && (
                    <p className={`eval-total score ${scoreClass(selected.evaluation.ai_total)}`}>
                      {selected.evaluation.ai_total} / 100
                    </p>
                  )}
                  <ul className="criteria">
                    {selected.evaluation.criteria.map((c) => (
                      <li key={c.id}>
                        <div className="head">
                          <span>{c.description}</span>
                          <span>{c.score ?? "—"}</span>
                        </div>
                        <div className="meta">
                          Peso {c.weight}
                          {c.critical ? " · Criterio crítico" : ""}
                        </div>
                        {c.evidence && <div className="meta">{c.evidence}</div>}
                      </li>
                    ))}
                  </ul>
                  {selected.evaluation.alerts.length > 0 && (
                    <ul className="alert-list">
                      {selected.evaluation.alerts.map((a, i) => (
                        <li key={i}>
                          <span className={`sev ${a.severity}`}>Severidad {SEVERITY_LABEL[a.severity]}</span>
                          {" · "}
                          {a.type.replace(/_/g, " ")}
                          <div className="meta">{a.evidence}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              ) : (
                <p className="status">Esta interacción aún no tiene evaluación de la IA.</p>
              )}
            </>
          ) : (
            <p className="status">Elige una interacción de la lista para leerla completa.</p>
          )}
        </section>
      </div>
    </div>
  );
}

import { CSSProperties, useEffect, useState } from "react";
import {
  AgentSummary,
  ApiError,
  Channel,
  getInteraction,
  InteractionDetail,
  InteractionSummary,
  listInteractions,
  startReview,
} from "./api";
import AgentSearch from "./AgentSearch";
import { CHANNEL_LABEL, formatDate, scoreClass } from "./hooks";
import ReviewPanel from "./ReviewPanel";

export type AgentRef = { id: number; name: string };

type Props = {
  token: string;
  channel: Channel;
  agent: AgentRef | null;
  openId: number | null;
  onFilterAgent: (agent: AgentRef | null) => void;
  onOpenAgent: (id: number) => void;
  onError: (error: unknown) => void;
};

const STATUS_LABEL = { pending: "Por revisar", approved: "Aprobada", corrected: "Corregida" } as const;

export default function InteractionsPage({ token, channel, agent, openId, onFilterAgent, onOpenAgent, onError }: Props) {
  const [items, setItems] = useState<InteractionSummary[] | null>(null);
  const [selected, setSelected] = useState<InteractionDetail | null>(null);
  const [loadingId, setLoadingId] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let stale = false;
    setItems(null);
    listInteractions(token, { channel, agentId: agent?.id })
      .then((rows) => !stale && setItems(rows))
      .catch((err: unknown) => !stale && onError(err));
    return () => {
      stale = true;
    };
  }, [token, channel, agent?.id, refresh]);

  const open = (id: number) => {
    setLoadingId(id);
    getInteraction(token, id)
      .then((detail) => {
        setSelected(detail);
        // El tiempo de revisión empieza cuando el analista abre una evaluación pendiente.
        if (detail.evaluation?.status === "pending") startReview(token, id).catch(onError);
      })
      .catch((err: unknown) => {
        if (!(err instanceof ApiError && err.status === 404)) onError(err);
      })
      .finally(() => setLoadingId((current) => (current === id ? null : current)));
  };

  useEffect(() => {
    if (openId !== null) open(openId);
    else setSelected(null);
  }, [openId, channel, agent?.id]);

  const title = channel === "chat" ? "Chats" : "Tickets";
  return (
    <div className="page">
      <div className="filter-bar">
        <AgentSearch
          token={token}
          label="Filtrar por agente (nombre completo)"
          onSelect={(a: AgentSummary) => onFilterAgent({ id: a.id, name: a.full_name })}
        />
        {agent && (
          <div className="chip-row">
            <span className="chip">
              Agente: {agent.name}
              <button type="button" aria-label="Quitar filtro de agente" onClick={() => onFilterAgent(null)}>×</button>
            </span>
            <button type="button" className="text-link" onClick={() => onOpenAgent(agent.id)}>Ver perfil completo →</button>
          </div>
        )}
      </div>

      <div className="panes">
        <section aria-label={title} className="list-pane">
          <h2>{title}{items ? ` (${items.length})` : ""}</h2>
          {items === null ? (
            <div aria-busy="true">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton-row" style={{ "--i": i } as CSSProperties} />)}</div>
          ) : items.length === 0 ? (
            <p className="status">
              {agent ? `${agent.name} no tiene ${title.toLowerCase()} en esta campaña.` : `Aún no hay ${title.toLowerCase()} en esta campaña.`}
            </p>
          ) : (
            <ul key={`${channel}-${agent?.id ?? "all"}`}>
              {items.map((item, index) => (
                <li key={item.id} style={{ "--i": Math.min(index, 12) } as CSSProperties}>
                  <button type="button" className="row" aria-current={selected?.id === item.id} onClick={() => open(item.id)}>
                    <span className="row-top">
                      <span className="row-meta">
                        <span className="channel">{CHANNEL_LABEL[item.channel]}</span>
                        {item.agent_name} · {formatDate(item.occurred_at)}
                      </span>
                      {item.total !== null ? (
                        <span className={`score ${scoreClass(item.total)}`}>{item.total}</span>
                      ) : (
                        <span className="pending-eval">{item.evaluated ? "Sin puntaje" : "Sin evaluar"}</span>
                      )}
                    </span>
                    <span className="row-sub">
                      {item.status && <span className={`state ${item.status}`}>{STATUS_LABEL[item.status]}</span>}
                      {item.alert_count > 0 && (
                        <span className="alerts-count">{item.alert_count} {item.alert_count === 1 ? "alerta" : "alertas"}</span>
                      )}
                    </span>
                    <span className="row-preview">{item.preview}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Detalle" className="detail-pane" aria-busy={loadingId !== null}>
          {loadingId !== null ? (
            <div className="detail-skeleton">
              <div className="skeleton-line w40" /><div className="skeleton-line w20" />
              <div className="skeleton-line" /><div className="skeleton-line w80" /><div className="skeleton-line w60" />
            </div>
          ) : selected ? (
            <div key={selected.id} className="detail-enter">
              <h2>
                {CHANNEL_LABEL[selected.channel]} de{" "}
                <button type="button" className="text-link" onClick={() => onOpenAgent(selected.agent_id)}>{selected.agent_name}</button>
              </h2>
              <p className="detail-date">{formatDate(selected.occurred_at)}</p>
              <div className="transcript">
                {selected.content.split("\n").map((line, index) => {
                  const [speaker, ...rest] = line.split(": ");
                  const hasSpeaker = rest.length > 0 && speaker.length < 20;
                  return (
                    <p key={index} className={speaker === "Agent" ? "agent-line" : ""} style={{ "--i": index } as CSSProperties}>
                      {hasSpeaker ? <strong>{speaker}: </strong> : null}
                      {hasSpeaker ? rest.join(": ") : line}
                    </p>
                  );
                })}
              </div>
              {selected.evaluation ? (
                <ReviewPanel
                  key={selected.id}
                  token={token}
                  interactionId={selected.id}
                  evaluation={selected.evaluation}
                  onChange={(evaluation) => {
                    setSelected({ ...selected, evaluation });
                    setRefresh((n) => n + 1);
                  }}
                  onError={onError}
                />
              ) : (
                <p className="status">Esta interacción aún no tiene evaluación de la IA.</p>
              )}
            </div>
          ) : (
            <p className="status">Elige una conversación de la lista para leerla completa.</p>
          )}
        </section>
      </div>
    </div>
  );
}

import { CSSProperties, useEffect, useMemo, useState } from "react";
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
import AnalysisPanel from "./AnalysisPanel";
import { CHANNEL_LABEL, formatDate, scoreClass, STATUS_LABEL } from "./hooks";
import Transcript, { Mark } from "./Transcript";
import { useActiveReviewTimer } from "./reviewTimer";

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

type DetailTab = "conversation" | "analysis";

export default function InteractionsPage({ token, channel, agent, openId, onFilterAgent, onOpenAgent, onError }: Props) {
  const [items, setItems] = useState<InteractionSummary[] | null>(null);
  const [selected, setSelected] = useState<InteractionDetail | null>(null);
  const [loadingId, setLoadingId] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [tab, setTab] = useState<DetailTab>("conversation");
  const [showMarks, setShowMarks] = useState(true);
  const [focusId, setFocusId] = useState<string | null>(null);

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
    setTab("conversation");
    setFocusId(null);
    getInteraction(token, id)
      .then((detail) => {
        setSelected(detail);
        // Review time starts when the analyst opens an analysis that still needs a decision.
        const status = detail.evaluation?.status;
        if (status === "pending" || status === "on_hold") startReview(token, id).catch(onError);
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

  const reviewOpen = selected?.evaluation?.status === "pending" || selected?.evaluation?.status === "on_hold";
  useActiveReviewTimer(selected?.id ?? null, reviewOpen);
  const [notice, setNotice] = useState<string | null>(null);

  const marks: Mark[] = useMemo(
    () =>
      selected?.evaluation?.criteria.flatMap((c) =>
        c.applicable
          ? c.quotes.map((quote) => ({
              quote,
              tone: ((c.final_score ?? c.score ?? 100) < 70 ? "fail" : "ok") as Mark["tone"],
              criterionId: c.id,
              criterionName: c.name,
            }))
          : [],
      ) ?? [],
    [selected],
  );
  const failing = selected?.evaluation?.criteria.filter((c) => c.applicable && (c.final_score ?? c.score ?? 100) < 70).length ?? 0;

  const title = channel === "chat" ? "Chats" : "Tickets";
  const noun = channel === "chat" ? "chats" : "tickets";
  return (
    <div className="page">
      <div className="filter-bar">
        <AgentSearch token={token} label="Filter by agent (full name)" onSelect={(a: AgentSummary) => onFilterAgent({ id: a.id, name: a.full_name })} />
        {agent && (
          <div className="chip-row">
            <span className="chip">
              Agent: {agent.name}
              <button type="button" aria-label="Remove agent filter" onClick={() => onFilterAgent(null)}>×</button>
            </span>
            <button type="button" className="text-link" onClick={() => onOpenAgent(agent.id)}>View full profile →</button>
          </div>
        )}
      </div>

      <div className="panes">
        <section aria-label={title} className="list-pane">
          <h2>{title}{items ? ` (${items.length})` : ""}</h2>
          {items === null ? (
            <div aria-busy="true">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton-row" style={{ "--i": i } as CSSProperties} />)}</div>
          ) : items.length === 0 ? (
            <p className="status">{agent ? `${agent.name} has no ${noun} in this campaign.` : `There are no ${noun} in this campaign yet.`}</p>
          ) : (
            <ul key={`${channel}-${agent?.id ?? "all"}`}>
              {items.map((item, index) => (
                <li key={item.id} style={{ "--i": Math.min(index, 12) } as CSSProperties}>
                  <button
                    type="button"
                    className="row"
                    aria-current={selected?.id === item.id}
                    onClick={() => {
                      setNotice(null);
                      open(item.id);
                    }}
                  >
                    <span className="row-top">
                      <span className="row-meta">
                        <span className="channel">{CHANNEL_LABEL[item.channel]}</span>
                        {item.agent_name} · {formatDate(item.occurred_at)}
                      </span>
                      {item.total !== null ? (
                        <span className={`score ${scoreClass(item.total)}`}>{item.total}</span>
                      ) : (
                        <span className="pending-eval">{item.evaluated ? "No score" : "Not analyzed"}</span>
                      )}
                    </span>
                    <span className="row-sub">
                      {item.status && <span className={`state ${item.status}`}>{STATUS_LABEL[item.status]}</span>}
                      {item.alert_count > 0 && <span className="alerts-count">{item.alert_count} {item.alert_count === 1 ? "alert" : "alerts"}</span>}
                    </span>
                    <span className="row-preview">{item.preview}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Details" className="detail-pane" aria-busy={loadingId !== null}>
          {loadingId !== null ? (
            <div className="detail-skeleton">
              <div className="skeleton-line w40" /><div className="skeleton-line w20" />
              <div className="skeleton-line" /><div className="skeleton-line w80" /><div className="skeleton-line w60" />
            </div>
          ) : selected ? (
            <div key={selected.id} className="detail-enter">
              <h2>
                {CHANNEL_LABEL[selected.channel]} with{" "}
                <button type="button" className="text-link" onClick={() => onOpenAgent(selected.agent_id)}>{selected.agent_name}</button>
              </h2>
              <p className="detail-date">{formatDate(selected.occurred_at)}</p>
              {notice && <p className="notice" role="status">{notice}. Showing the saved decision.</p>}

              <div className="subtabs" role="tablist">
                <button type="button" role="tab" aria-selected={tab === "conversation"} className={tab === "conversation" ? "on" : ""} onClick={() => setTab("conversation")}>
                  Conversation
                </button>
                <button type="button" role="tab" aria-selected={tab === "analysis"} className={tab === "analysis" ? "on" : ""} onClick={() => setTab("analysis")}>
                  AI analysis
                  {failing > 0 && <span className="tab-badge" title="Criteria with problems">{failing}</span>}
                </button>
              </div>

              {tab === "conversation" ? (
                <div key="conversation" className="tab-body">
                  {marks.length > 0 && (
                    <div className="legend">
                      <label><input type="checkbox" checked={showMarks} onChange={(e) => setShowMarks(e.target.checked)} /> Show AI highlights</label>
                      <span><mark className="mark fail">Problem found</mark> <mark className="mark ok">Supports a good score</mark></span>
                    </div>
                  )}
                  <Transcript
                    content={selected.content}
                    marks={marks}
                    showMarks={showMarks}
                    focusId={focusId}
                    onMarkClick={(id) => {
                      setFocusId(id);
                      setTab("analysis");
                    }}
                  />
                  {!selected.evaluation && <p className="status">This interaction has not been analyzed by the AI yet.</p>}
                </div>
              ) : selected.evaluation ? (
                <div key="analysis" className="tab-body">
                  <AnalysisPanel
                    key={selected.id}
                    token={token}
                    interactionId={selected.id}
                    contentLength={selected.content.length}
                    evaluation={selected.evaluation}
                    focusId={focusId}
                    onShowInConversation={(id) => {
                      setFocusId(id);
                      setTab("conversation");
                    }}
                    onChange={(evaluation) => {
                      setNotice(null);
                      setSelected({ ...selected, evaluation });
                      setRefresh((n) => n + 1);
                    }}
                    onStale={(message) => {
                      setNotice(message);
                      open(selected.id);
                      setRefresh((n) => n + 1);
                    }}
                    onError={onError}
                  />
                </div>
              ) : (
                <p className="status">This interaction has not been analyzed by the AI yet.</p>
              )}
            </div>
          ) : (
            <p className="status">Pick a conversation from the list to read it.</p>
          )}
        </section>
      </div>
    </div>
  );
}

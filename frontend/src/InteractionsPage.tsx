import { CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import {
  AgentSummary,
  ApiError,
  Channel,
  Evaluation,
  getInteraction,
  getTopics,
  InteractionDetail,
  InteractionSummary,
  listInteractions,
  ListView,
  startReview,
  StatusFilter,
} from "./api";
import AgentSearch from "./AgentSearch";
import AnalysisPanel from "./AnalysisPanel";
import { CHANNEL_LABEL, formatDate, formatShort, scoreClass, STATUS_LABEL } from "./hooks";
import { isTyping, ShortcutsHelp } from "./shortcuts";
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

/** Below 1440 px the conversation and the analysis share the space and switch with tabs. */
type DetailTab = "conversation" | "analysis";

const PAGE_SIZE = 25;
const STATUS_OPTIONS: { value: StatusFilter | ""; label: string }[] = [
  { value: "", label: "Any status" },
  { value: "open", label: "Needs a decision" },
  { value: "pending", label: "Pending" },
  { value: "on_hold", label: "On hold" },
  { value: "reviewed", label: "Reviewed" },
  { value: "not_analyzed", label: "Not analyzed" },
];
const DECIDED = new Set<Evaluation["status"]>(["approved", "corrected"]);
const SAVED_LABEL: Record<Evaluation["status"], string> = {
  approved: "Approved",
  corrected: "Correction saved",
  on_hold: "Kept in review",
  pending: "Saved",
};

export default function InteractionsPage({ token, channel, agent, openId, onFilterAgent, onOpenAgent, onError }: Props) {
  const [items, setItems] = useState<InteractionSummary[] | null>(null);
  const [total, setTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [view, setView] = useState<ListView>("queue");
  const [status, setStatus] = useState<StatusFilter | "">("");
  const [alerts, setAlerts] = useState<"" | "any" | "high">("");
  const [scoreBelow, setScoreBelow] = useState<number | "">("");
  const [topic, setTopic] = useState("");
  const [topicOptions, setTopicOptions] = useState<string[]>([]);
  const [selected, setSelected] = useState<InteractionDetail | null>(null);
  const [loadingId, setLoadingId] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [tab, setTab] = useState<DetailTab>("conversation");
  const [showMarks, setShowMarks] = useState(true);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [showHelp, setShowHelp] = useState(false);
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    getTopics(token)
      .then((summary) => setTopicOptions(summary.available))
      .catch(() => setTopicOptions([])); // the filter is optional: no topics, no menu
  }, [token]);

  const filter = {
    channel,
    agentId: agent?.id,
    view,
    status: view === "all" && status ? status : undefined,
    alerts: alerts || undefined,
    scoreBelow: scoreBelow === "" ? undefined : scoreBelow,
    topic: topic || undefined,
    limit: PAGE_SIZE,
  };

  useEffect(() => {
    let stale = false;
    setItems(null);
    listInteractions(token, filter)
      .then((page) => {
        if (stale) return;
        setItems(page.items);
        setTotal(page.total);
      })
      .catch((err: unknown) => !stale && onError(err));
    return () => {
      stale = true;
    };
  }, [token, channel, agent?.id, view, status, alerts, scoreBelow, topic, refresh]);

  const loadMore = () => {
    if (!items) return;
    setLoadingMore(true);
    listInteractions(token, { ...filter, offset: items.length })
      .then((page) => {
        setItems([...items, ...page.items.filter((row) => !items.some((have) => have.id === row.id))]);
        setTotal(page.total);
      })
      .catch(onError)
      .finally(() => setLoadingMore(false));
  };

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

  const pick = (id: number) => {
    setNotice(null);
    setSaved(null);
    open(id);
  };

  useEffect(() => {
    if (openId !== null) open(openId);
    else setSelected(null);
  }, [openId, channel, agent?.id]);

  // Keep the open case visible in the list when it changes from the keyboard or after a decision.
  useEffect(() => {
    listRef.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
  }, [selected?.id]);

  /** After a decision: update the list where it is and go straight to the next case. */
  const afterDecision = (current: InteractionDetail, evaluation: Evaluation) => {
    setNotice(null);
    setSelected({ ...current, evaluation });
    if (!items) return;
    const index = items.findIndex((row) => row.id === current.id);
    const leavesQueue = view === "queue" && DECIDED.has(evaluation.status);
    const updated = leavesQueue
      ? items.filter((row) => row.id !== current.id)
      : items.map((row) =>
          row.id === current.id ? { ...row, status: evaluation.status, total: evaluation.final_total ?? row.total } : row,
        );
    setItems(updated);
    if (leavesQueue) setTotal((n) => Math.max(n - 1, 0));
    if (view !== "queue") return; // browsing the history: stay on the case
    const next = updated[leavesQueue ? index : index + 1] ?? null;
    if (next) {
      setSaved(`${SAVED_LABEL[evaluation.status]}. This is the next case in the queue.`);
      open(next.id);
    } else {
      setSaved(`${SAVED_LABEL[evaluation.status]}. ${updated.length ? "That was the last case loaded." : "The queue is empty."}`);
    }
  };

  // Shortcuts for the list. Deciding (Ctrl+Enter) lives in the analysis panel.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (showHelp) {
        if (event.key === "Escape" || event.key === "?") setShowHelp(false);
        return; // the dialog is on top: nothing underneath reacts
      }
      if (isTyping(event)) return;
      const index = items && selected ? items.findIndex((row) => row.id === selected.id) : -1;
      const move = (step: number) => {
        if (!items?.length) return;
        const target = items[index < 0 ? 0 : Math.min(Math.max(index + step, 0), items.length - 1)];
        if (!target || target.id === selected?.id) return;
        // A tab or button clicked earlier would keep its focus ring while moving with the keyboard.
        if (document.activeElement instanceof HTMLButtonElement) document.activeElement.blur();
        pick(target.id);
      };
      const actions: Record<string, () => void> = {
        j: () => move(1),
        k: () => move(-1),
        "1": () => setTab("conversation"),
        "2": () => setTab("analysis"),
        "/": () => document.querySelector<HTMLInputElement>(".list-pane .agent-search input")?.focus(),
        "?": () => setShowHelp((shown) => !shown),
      };
      const action = actions[event.key.toLowerCase()];
      if (!action) return;
      event.preventDefault();
      action();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, selected, showHelp]);

  const reviewOpen = selected?.evaluation?.status === "pending" || selected?.evaluation?.status === "on_hold";
  useActiveReviewTimer(selected?.id ?? null, reviewOpen);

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
    <div className="page list-page">
      <div className="panes">
        <section aria-label={title} className="list-pane">
          <div className="list-top">
            <div className="list-head">
              <h2>{title}</h2>
              <div className="subtabs view-switch" role="tablist" aria-label="List view">
                <button type="button" role="tab" aria-selected={view === "queue"} className={view === "queue" ? "on" : ""} onClick={() => setView("queue")}>
                  Review queue
                </button>
                <button type="button" role="tab" aria-selected={view === "all"} className={view === "all" ? "on" : ""} onClick={() => setView("all")}>
                  All
                </button>
              </div>
            </div>
            <p className="meta list-hint">
              {view === "queue"
                ? "Waiting for a decision: high-severity alerts first, then the lowest scores, then the oldest."
                : "Every interaction, newest first."}
            </p>
            {agent ? (
              <div className="chip-row">
                <span className="chip">
                  {agent.name}
                  <button type="button" aria-label="Remove agent filter" onClick={() => onFilterAgent(null)}>×</button>
                </span>
                <button type="button" className="text-link" onClick={() => onOpenAgent(agent.id)}>Profile →</button>
              </div>
            ) : (
              <AgentSearch
                token={token}
                compact
                label="Filter by agent (full name)"
                onSelect={(a: AgentSummary) => onFilterAgent({ id: a.id, name: a.full_name })}
              />
            )}
            <div className="list-filters">
              {view === "all" && (
                <label>
                  <span className="sr-only">Status</span>
                  <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter | "")}>
                    {STATUS_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </select>
                </label>
              )}
              <label>
                <span className="sr-only">Alerts</span>
                <select value={alerts} onChange={(e) => setAlerts(e.target.value as "" | "any" | "high")}>
                  <option value="">Any alerts</option>
                  <option value="any">With alerts</option>
                  <option value="high">High-severity only</option>
                </select>
              </label>
              <label>
                <span className="sr-only">Score</span>
                <select value={scoreBelow} onChange={(e) => setScoreBelow(e.target.value === "" ? "" : Number(e.target.value))}>
                  <option value="">Any score</option>
                  <option value={60}>Score below 60</option>
                  <option value={70}>Score below 70</option>
                  <option value={80}>Score below 80</option>
                </select>
              </label>
              {topicOptions.length > 0 && (
                <label>
                  <span className="sr-only">Topic</span>
                  <select value={topic} onChange={(e) => setTopic(e.target.value)}>
                    <option value="">Any topic</option>
                    {topicOptions.map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                </label>
              )}
            </div>
            <div className="list-count-row">
              {items !== null && <p className="meta list-count" aria-live="polite">Showing {items.length} of {total}</p>}
              <button type="button" className="text-link quiet" onClick={() => setShowHelp(true)} aria-haspopup="dialog">
                Shortcuts <kbd>?</kbd>
              </button>
            </div>
          </div>

          <div className="list-scroll">
            {items === null ? (
              <div aria-busy="true">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton-row" style={{ "--i": i } as CSSProperties} />)}</div>
            ) : items.length === 0 ? (
              <p className="status">
                {view === "queue" && !alerts && scoreBelow === "" && !topic
                  ? `Nothing waiting for a decision${agent ? ` for ${agent.name}` : ""}. 🎉`
                  : agent
                    ? `${agent.name} has no ${noun} matching these filters.`
                    : `No ${noun} match these filters.`}
              </p>
            ) : (
              <>
                <ul ref={listRef} key={`${channel}-${agent?.id ?? "all"}-${view}`}>
                  {items.map((item) => (
                    <li key={item.id}>
                      <button type="button" className="row" aria-current={selected?.id === item.id} onClick={() => pick(item.id)}>
                        <span className="row-top">
                          <span className="row-agent">{item.agent_name}</span>
                          {item.total !== null ? (
                            <span className={`score ${scoreClass(item.total)}`}>{item.total}</span>
                          ) : (
                            <span className="pending-eval">{item.evaluated ? "No score" : "Not analyzed"}</span>
                          )}
                        </span>
                        <span className="row-sub">
                          <span className="row-date">{formatShort(item.occurred_at)}</span>
                          <RowFlags item={item} view={view} />
                          {item.topic && <span className="row-topic">{item.topic}</span>}
                        </span>
                        <span className="row-preview">{item.preview}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                {items.length < total && (
                  <button type="button" className="secondary load-more" disabled={loadingMore} onClick={loadMore}>
                    {loadingMore ? "Loading…" : `Load ${Math.min(PAGE_SIZE, total - items.length)} more`}
                  </button>
                )}
              </>
            )}
          </div>
        </section>

        <section aria-label="Details" className="detail-pane" aria-busy={loadingId !== null}>
          {loadingId !== null && !selected ? (
            <div className="detail-skeleton">
              <div className="skeleton-line w40" /><div className="skeleton-line w20" />
              <div className="skeleton-line" /><div className="skeleton-line w80" /><div className="skeleton-line w60" />
            </div>
          ) : selected ? (
            <>
              <header className="detail-head">
                <div className="detail-title">
                  <h2>
                    {CHANNEL_LABEL[selected.channel]} with{" "}
                    <button type="button" className="text-link" onClick={() => onOpenAgent(selected.agent_id)}>{selected.agent_name}</button>
                  </h2>
                  <p className="detail-date">{formatDate(selected.occurred_at)}</p>
                </div>
                <div className="subtabs detail-tabs" role="tablist">
                  <button type="button" role="tab" aria-selected={tab === "conversation"} className={tab === "conversation" ? "on" : ""} onClick={() => setTab("conversation")}>
                    Conversation
                  </button>
                  <button type="button" role="tab" aria-selected={tab === "analysis"} className={tab === "analysis" ? "on" : ""} onClick={() => setTab("analysis")}>
                    AI analysis
                    {failing > 0 && <span className="tab-badge" title="Criteria with problems">{failing}</span>}
                  </button>
                </div>
              </header>
              {saved && <p className="saved-line" role="status">{saved}</p>}
              {notice && <p className="notice detail-notice" role="status">{notice}. Showing the saved decision.</p>}

              <div key={selected.id} className={`detail-body show-${tab}${loadingId !== null ? " is-loading" : ""}`}>
                <div className="col col-conversation">
                  <p className="col-title">Conversation</p>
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
                </div>
                <div className="col col-analysis">
                  {selected.evaluation ? (
                    <AnalysisPanel
                      key={selected.id}
                      token={token}
                      interactionId={selected.id}
                      contentLength={selected.content.length}
                      evaluation={selected.evaluation}
                      focusId={focusId}
                      onShowInConversation={(id) => {
                        setShowMarks(true);
                        setFocusId(id);
                        setTab("conversation");
                      }}
                      onChange={(evaluation) => afterDecision(selected, evaluation)}
                      onReveal={() => setTab("analysis")}
                      onStale={(message) => {
                        setNotice(message);
                        open(selected.id);
                        setRefresh((n) => n + 1);
                      }}
                      onError={onError}
                    />
                  ) : (
                    <p className="status">This interaction has not been analyzed by the AI yet.</p>
                  )}
                </div>
              </div>
            </>
          ) : (
            <p className="status detail-empty">Pick a conversation from the list to read it. Press <kbd>J</kbd> to open the first one.</p>
          )}
        </section>
      </div>
      {showHelp && <ShortcutsHelp onClose={() => setShowHelp(false)} />}
    </div>
  );
}

/** One signal per row: the most serious alert, and the status only when it is news in that view. */
function RowFlags({ item, view }: { item: InteractionSummary; view: ListView }) {
  const others = item.alert_count - 1;
  const showStatus = item.status !== null && (view === "all" || item.status === "on_hold");
  return (
    <>
      {item.has_high_alert ? (
        <span className="flag-high" title={`${item.alert_count} ${item.alert_count === 1 ? "alert" : "alerts"}`}>
          High alert{others > 0 ? ` +${others}` : ""}
        </span>
      ) : (
        item.alert_count > 0 && (
          <span className="flag-warn">{item.alert_count} {item.alert_count === 1 ? "alert" : "alerts"}</span>
        )
      )}
      {showStatus && item.status && <span className={`state ${item.status}`}>{STATUS_LABEL[item.status]}</span>}
    </>
  );
}

import { CSSProperties, useEffect, useState } from "react";
import { AgentProfile as Profile, ApiError, CriterionAverage, getAgent, HistoryItem } from "./api";
import { CHANNEL_LABEL, CountUp, formatDate, scoreClass, STATUS_LABEL } from "./hooks";

type Props = {
  token: string;
  agentId: number;
  onBack: () => void;
  onOpenInteraction: (item: HistoryItem, agent: { id: number; name: string }) => void;
  onError: (error: unknown) => void;
};

export default function AgentProfile({ token, agentId, onBack, onOpenInteraction, onError }: Props) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    setProfile(null);
    getAgent(token, agentId)
      .then(setProfile)
      .catch((err: unknown) => (err instanceof ApiError && err.status === 404 ? setMissing(true) : onError(err)));
  }, [token, agentId]);

  if (missing) return <div className="page"><p className="status">We could not find that agent in this campaign.</p></div>;
  if (!profile) return <div className="page" aria-busy="true"><div className="skeleton-block tall" /></div>;

  return (
    <div className="page profile">
      <button type="button" className="back" onClick={onBack}>← Back</button>
      <header className="profile-head">
        <h2>{profile.full_name}</h2>
        <p className={`qa-big score ${profile.qa_avg === null ? "" : scoreClass(profile.qa_avg)}`}>
          <CountUp value={profile.qa_avg} suffix="%" />
          <span className="meta"> average QA</span>
        </p>
      </header>

      {profile.small_sample && (
        <p className="notice" role="note">
          Small sample: this agent has fewer than {profile.min_sample} analyses, so the percentages are only a
          reference and the agent does not qualify for the ranking.
        </p>
      )}

      <section className="stat-row" aria-label="Summary">
        <div className="stat"><span className="stat-value"><CountUp value={profile.interactions_total} /></span><span className="meta">Interactions</span></div>
        <div className="stat"><span className="stat-value"><CountUp value={profile.evaluated} /></span><span className="meta">Analyzed</span></div>
        <div className="stat"><span className="stat-value"><CountUp value={profile.reviewed} /></span><span className="meta">Reviewed by an analyst</span></div>
        <div className="stat"><span className="stat-value"><CountUp value={profile.alerts_total} /></span><span className="meta">Alerts</span></div>
      </section>

      <div className="home-grid">
        <Criteria title="Where they stand out" empty="No criterion averages 80 or more yet." items={profile.strengths} tone="good" />
        <Criteria title="Areas to improve" empty="No criterion averages below 70." items={profile.improvements} tone="bad" />
      </div>

      <section className="card" aria-label="History">
        <h2>Interaction history</h2>
        <ul className="history">
          {profile.history.map((item, index) => (
            <li key={item.interaction_id} style={{ "--i": Math.min(index, 12) } as CSSProperties}>
              <button type="button" onClick={() => onOpenInteraction(item, { id: profile.id, name: profile.full_name })}>
                <span className="row-meta">
                  <span className="channel">{CHANNEL_LABEL[item.channel]}</span>
                  {formatDate(item.occurred_at)}
                  {item.status && ` · ${STATUS_LABEL[item.status]}`}
                  {item.alert_count > 0 && <span className="alerts-count"> · {item.alert_count} {item.alert_count === 1 ? "alert" : "alerts"}</span>}
                </span>
                <span className="row-preview">{item.preview}</span>
                {item.total !== null && <span className={`score ${scoreClass(item.total)}`}>{item.total}</span>}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Criteria({ title, empty, items, tone }: { title: string; empty: string; items: CriterionAverage[]; tone: "good" | "bad" }) {
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {items.length === 0 ? (
        <p className="status">{empty}</p>
      ) : (
        <ul className="criteria-avg">
          {items.map((c, index) => (
            <li key={c.id} style={{ "--i": index } as CSSProperties}>
              <div className="head"><span>{c.description}</span><span className={`score ${tone}`}>{c.average}</span></div>
              <span className={`bar ${tone}`} aria-hidden="true"><i style={{ "--w": `${c.average}%` } as CSSProperties} /></span>
              <span className="meta">Average over {c.samples} {c.samples === 1 ? "analysis" : "analyses"}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

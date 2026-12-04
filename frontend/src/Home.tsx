import { CSSProperties, useEffect, useState } from "react";
import { AgentSummary, getMetrics, getRanking, getTopics, Ranking, ReviewMetrics, TopicsSummary } from "./api";
import AgentSearch from "./AgentSearch";
import { CountUp } from "./hooks";

type Props = { token: string; onOpenAgent: (id: number) => void; onError: (error: unknown) => void };

export default function Home({ token, onOpenAgent, onError }: Props) {
  const [ranking, setRanking] = useState<Ranking | null>(null);
  const [metrics, setMetrics] = useState<ReviewMetrics | null>(null);

  const [topics, setTopics] = useState<TopicsSummary | null>(null);
  useEffect(() => {
    getRanking(token).then(setRanking).catch(onError);
    getMetrics(token).then(setMetrics).catch(onError);
    getTopics(token).then(setTopics).catch(onError);
  }, [token]);

  return (
    <div className="page home">
      <section className="stat-row" aria-label="Review summary">
        <Stat label="AI analyses" value={metrics?.evaluated ?? null} />
        <Stat label="Reviewed by analysts" value={metrics?.reviewed ?? null} />
        <Stat label="Kept in review" value={metrics?.on_hold ?? null} />
        <Stat label="AI–analyst agreement" value={metrics?.concordance ?? null} suffix="%" hint="Criteria where both scores are within 10 points" />
        <Stat label="Average review time" value={metrics?.avg_review_seconds ?? null} suffix=" s" />
      </section>

      <div className="home-grid">
        <section aria-label="Ranking" className="card">
          <h2>Top agents in this campaign</h2>
          <p className="meta">Top 5 by average QA. Agents need at least {ranking?.min_sample ?? 3} analyses to qualify.</p>
          {ranking === null ? (
            <div className="skeleton-block" aria-busy="true" />
          ) : ranking.entries.length === 0 ? (
            <p className="status">No agent has enough analyses for the ranking yet.</p>
          ) : (
            <ol className="ranking">
              {ranking.entries.map((entry, index) => (
                <li key={entry.agent_id} style={{ "--i": index } as CSSProperties}>
                  <button type="button" onClick={() => onOpenAgent(entry.agent_id)}>
                    <span className={`rank rank-${entry.rank}`}>{entry.rank}</span>
                    <span className="rank-name">{entry.full_name}</span>
                    <span className="rank-score">{entry.qa_avg}%</span>
                    <span className="bar wide" aria-hidden="true">
                      <i style={{ "--w": `${entry.qa_avg}%` } as CSSProperties} />
                    </span>
                    <span className="meta rank-n">{entry.evaluated} analyses</span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section aria-label="Recurring topics" className="card">
          <h2>Recurring topics</h2>
          <p className="meta">Why customers contacted the campaign in the last {topics?.days ?? 30} days, according to the AI.</p>
          {topics === null ? (
            <div className="skeleton-block" aria-busy="true" />
          ) : topics.topics.length === 0 ? (
            <p className="status">No classified interactions in this period yet.</p>
          ) : (
            <ul className="topics">
              {topics.topics.slice(0, 6).map((t) => {
                const change = t.count - t.previous_count;
                return (
                  <li key={t.topic}>
                    <div className="topic-head">
                      <span className="topic-name">{t.topic}</span>
                      <span className="meta">
                        {t.count} · {t.share}%
                        {t.previous_count > 0 ? ( // no trend without data for the previous period
                          <span className={`trend ${change > 0 ? "up" : change < 0 ? "down" : ""}`} title="Change vs the previous period">
                            {change > 0 ? `▲ ${change}` : change < 0 ? `▼ ${-change}` : "＝"}
                          </span>
                        ) : null}
                      </span>
                    </div>
                    <span className="bar" aria-hidden="true">
                      <i style={{ "--w": `${t.share}%` } as CSSProperties} />
                    </span>
                    <span className="meta">
                      Avg score {t.average_score ?? "—"}
                      {t.high_alerts > 0 && <span className="topic-alerts"> · {t.high_alerts} high {t.high_alerts === 1 ? "alert" : "alerts"}</span>}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section aria-label="Find an agent" className="card">
          <h2>Agent profile</h2>
          <p className="meta">Search by full name to see their history, QA score, strengths and areas to improve.</p>
          <AgentSearch token={token} onSelect={(agent: AgentSummary) => onOpenAgent(agent.id)} />
        </section>
      </div>
    </div>
  );
}

function Stat({ label, value, suffix = "", hint }: { label: string; value: number | null; suffix?: string; hint?: string }) {
  return (
    <div className="stat" title={hint}>
      <span className="stat-value">{value === null ? "—" : <CountUp value={value} suffix={suffix} />}</span>
      <span className="meta">{label}</span>
    </div>
  );
}

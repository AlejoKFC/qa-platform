import { CSSProperties, useEffect, useState } from "react";
import { AgentSummary, getMetrics, getRanking, Ranking, ReviewMetrics } from "./api";
import AgentSearch from "./AgentSearch";
import { CountUp } from "./hooks";

type Props = {
  token: string;
  onOpenAgent: (id: number) => void;
  onError: (error: unknown) => void;
};

export default function Home({ token, onOpenAgent, onError }: Props) {
  const [ranking, setRanking] = useState<Ranking | null>(null);
  const [metrics, setMetrics] = useState<ReviewMetrics | null>(null);

  useEffect(() => {
    getRanking(token).then(setRanking).catch(onError);
    getMetrics(token).then(setMetrics).catch(onError);
  }, [token]);

  return (
    <div className="page home">
      <section className="stat-row" aria-label="Resumen de revisión">
        <Stat label="Evaluaciones de la IA" value={metrics?.evaluated ?? null} />
        <Stat label="Revisadas por analistas" value={metrics?.reviewed ?? null} />
        <Stat label="Concordancia IA–analista" value={metrics?.concordance ?? null} suffix="%" hint="Criterios donde coinciden a ±10 puntos" />
        <Stat label="Revisión media" value={metrics?.avg_review_seconds ?? null} suffix=" s" />
      </section>

      <div className="home-grid">
        <section aria-label="Ranking" className="card">
          <h2>Mejores agentes de la campaña</h2>
          <p className="meta">
            Top 5 por QA promedio. Entran quienes tienen al menos {ranking?.min_sample ?? 3} evaluaciones.
          </p>
          {ranking === null ? (
            <div className="skeleton-block" aria-busy="true" />
          ) : ranking.entries.length === 0 ? (
            <p className="status">Aún no hay agentes con suficientes evaluaciones para el ranking.</p>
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
                    <span className="meta rank-n">{entry.evaluated} evaluaciones</span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section aria-label="Buscar agente" className="card">
          <h2>Perfil de un agente</h2>
          <p className="meta">Busca por nombre completo para ver su historial, su QA y dónde destaca o puede mejorar.</p>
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

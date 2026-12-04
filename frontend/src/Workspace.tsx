import { useState } from "react";
import AgentProfile from "./AgentProfile";
import { ApiError, Channel, Me } from "./api";
import Home from "./Home";
import InteractionsPage, { AgentRef } from "./InteractionsPage";

type View =
  | { name: "home" }
  | { name: "list"; channel: Channel; agent: AgentRef | null; openId: number | null }
  | { name: "agent"; agentId: number; from: View };

type Props = { token: string; me: Me; onSignOut: () => void };

export default function Workspace({ token, me, onSignOut }: Props) {
  const [view, setView] = useState<View>({ name: "home" });
  const [error, setError] = useState<string | null>(null);
  const channels = me.campaign.channels;

  const handle = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) onSignOut();
    else setError(err instanceof Error ? err.message : "Unexpected error");
  };

  const go = (next: View) => {
    setError(null);
    setView(next);
  };
  // Al cambiar entre Chats y Tickets se conserva el agente filtrado.
  const goList = (channel: Channel) =>
    go({ name: "list", channel, agent: view.name === "list" ? view.agent : null, openId: null });

  const tabs: { id: string; label: string; active: boolean; onClick: () => void }[] = [
    { id: "home", label: "Home", active: view.name === "home", onClick: () => go({ name: "home" }) },
    ...(channels.includes("chat")
      ? [{ id: "chat", label: "Chats", active: view.name === "list" && view.channel === "chat", onClick: () => goList("chat") }]
      : []),
    ...(channels.includes("ticket")
      ? [{ id: "ticket", label: "Tickets", active: view.name === "list" && view.channel === "ticket", onClick: () => goList("ticket") }]
      : []),
  ];

  const pageKey = view.name === "list" ? `list-${view.channel}` : view.name === "agent" ? `agent-${view.agentId}` : "home";

  return (
    <div className={view.name === "list" ? "workspace fill" : "workspace"}>
      <header className="campaign-bar">
        <div className="brand-line">
          <img className="brand-logo" src="/logo-horatio-white.svg" alt="Horatio" onError={(e) => (e.currentTarget.style.display = "none")} />
          <span className="campaign-swatch" aria-hidden="true" />
          <h1>{me.campaign.name}</h1>
        </div>
        <div className="session">
          <span>{me.username}</span>
          <button type="button" className="link" onClick={onSignOut}>Sign out</button>
        </div>
      </header>

      <nav className="tabs" aria-label="Sections">
        {tabs.map((tab) => (
          <button key={tab.id} type="button" className={tab.active ? "tab on" : "tab"} aria-current={tab.active ? "page" : undefined} onClick={tab.onClick}>
            {tab.label}
          </button>
        ))}
      </nav>

      {error && <p className="error banner" role="alert">{error}</p>}

      <main key={pageKey}>
        {view.name === "home" && (
          <Home token={token} onError={handle} onOpenAgent={(id) => go({ name: "agent", agentId: id, from: view })} />
        )}
        {view.name === "list" && (
          <InteractionsPage
            token={token}
            channel={view.channel}
            agent={view.agent}
            openId={view.openId}
            onError={handle}
            onFilterAgent={(agent) => go({ ...view, agent, openId: null })}
            onOpenAgent={(id) => go({ name: "agent", agentId: id, from: view })}
          />
        )}
        {view.name === "agent" && (
          <AgentProfile
            token={token}
            agentId={view.agentId}
            onError={handle}
            onBack={() => go(view.from)}
            onOpenInteraction={(item, agent) =>
              go({ name: "list", channel: item.channel, agent: { id: agent.id, name: agent.name }, openId: item.interaction_id })
            }
          />
        )}
      </main>
    </div>
  );
}

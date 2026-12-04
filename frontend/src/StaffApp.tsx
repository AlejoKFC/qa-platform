import { useEffect, useState } from "react";
import { ApiError } from "./api";
import SessionBanner from "./SessionBanner";
import CampaignDetail from "./CampaignDetail";
import CampaignsMenu from "./CampaignsMenu";
import CampaignWizard from "./CampaignWizard";
import { listCampaigns, refreshStaffSession, staffMe, StaffMe } from "./staffApi";
import StaffLogin from "./StaffLogin";

const TOKEN_KEY = "qa_staff_token";

type View =
  | { name: "menu" }
  | { name: "approvals" }
  | { name: "campaign"; id: number; from: "menu" | "approvals" }
  | { name: "wizard"; id: number | null };

function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export default function StaffApp() {
  const [token, setToken] = useState<string | null>(readToken);
  const [me, setMe] = useState<StaffMe | null>(null);
  const [view, setView] = useState<View>({ name: "menu" });
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(0);
  const [version, setVersion] = useState(0);

  const signOut = () => {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
    } catch {
      /* no storage available */
    }
    setToken(null);
    setMe(null);
    setView({ name: "menu" });
  };
  const signIn = (value: string) => {
    try {
      sessionStorage.setItem(TOKEN_KEY, value);
    } catch {
      /* the session lasts while this tab stays open */
    }
    setToken(value);
  };
  const handle = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) signOut();
    else setError(err instanceof Error ? err.message : "Unexpected error");
  };

  useEffect(() => {
    if (!token) return;
    staffMe(token).then(setMe).catch(handle);
  }, [token]);

  useEffect(() => {
    if (!token || me?.role !== "manager") return;
    listCampaigns(token).then((rows) => setPending(rows.filter((c) => c.status === "pending_approval").length)).catch(handle);
  }, [token, me, version]);

  if (!token) return <div className="app"><StaffLogin onSignedIn={signIn} /></div>;
  if (!me) return <div className="app"><p className="status" role="status">{error ?? "Loading…"}</p></div>;

  const go = (next: View) => {
    setError(null);
    setView(next);
  };
  const tabs = [
    { id: "menu", label: "Campaigns", on: view.name === "menu" || view.name === "wizard" || (view.name === "campaign" && view.from === "menu") },
    ...(me.role === "manager"
      ? [{ id: "approvals", label: "Approvals", on: view.name === "approvals" || (view.name === "campaign" && view.from === "approvals") }]
      : []),
  ];
  const pageKey = view.name === "campaign" ? `c-${view.id}` : view.name === "wizard" ? `w-${view.id}` : view.name;

  return (
    <div className="app staff">
      <header className="campaign-bar">
        <div className="brand-line">
          <img className="brand-logo" src="/logo-horatio-white.svg" alt="Horatio" onError={(e) => (e.currentTarget.style.display = "none")} />
          <h1>Campaign setup</h1>
        </div>
        <div className="session">
          <span>{me.display_name} <span className="role-chip">{me.role}</span></span>
          <button type="button" className="link" onClick={signOut}>Sign out</button>
        </div>
      </header>
      <SessionBanner token={token} renew={refreshStaffSession} onRenewed={signIn} onExpired={signOut} />

      <nav className="tabs" aria-label="Sections">
        {tabs.map((t) => (
          <button key={t.id} type="button" className={t.on ? "tab on" : "tab"} aria-current={t.on ? "page" : undefined} onClick={() => go({ name: t.id as "menu" | "approvals" })}>
            {t.label}
            {t.id === "approvals" && pending > 0 && <span className="tab-badge">{pending}</span>}
          </button>
        ))}
      </nav>

      {error && <p className="error banner" role="alert">{error}</p>}

      <main key={pageKey}>
        {(view.name === "menu" || view.name === "approvals") && (
          <CampaignsMenu
            token={token}
            role={me.role}
            mode={view.name === "approvals" ? "approvals" : "all"}
            onError={handle}
            onNew={() => go({ name: "wizard", id: null })}
            onOpen={(c) => go({ name: "campaign", id: c.id, from: view.name === "approvals" ? "approvals" : "menu" })}
          />
        )}
        {view.name === "campaign" && (
          <CampaignDetail
            token={token}
            id={view.id}
            role={me.role}
            onBack={() => go({ name: view.from })}
            onContinueSetup={(id) => go({ name: "wizard", id })}
            onChanged={() => setVersion((n) => n + 1)}
          />
        )}
        {view.name === "wizard" && (
          <CampaignWizard
            token={token}
            campaignId={view.id}
            onExit={() => {
              setVersion((n) => n + 1);
              go({ name: "menu" });
            }}
          />
        )}
      </main>
    </div>
  );
}

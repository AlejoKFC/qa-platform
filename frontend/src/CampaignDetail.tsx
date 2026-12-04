import { FormEvent, ReactNode, useEffect, useState } from "react";
import {
  addAnalyst,
  approveCampaign,
  CampaignDetail as Detail,
  deleteCampaign,
  getCampaign,
  rejectCampaign,
  Role,
} from "./staffApi";
import { formatDate } from "./hooks";
import { CriteriaTable, StatusChip } from "./StaffCommon";
import ImportCard from "./ImportCard";
import ReportsCard from "./ReportsCard";
import SlackCard from "./SlackCard";
import TopicsCard from "./TopicsCard";

type Props = {
  token: string;
  id: number;
  role: Role;
  onBack: () => void;
  onContinueSetup: (id: number) => void;
  onChanged: () => void;
};

type Section = "overview" | "import" | "notifications" | "topics" | "rubric" | "analysts";

export default function CampaignDetail({ token, id, role, onBack, onContinueSetup, onChanged }: Props) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [analyst, setAnalyst] = useState({ username: "", password: "" });
  const [section, setSection] = useState<Section>("overview");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const fail = (err: unknown) => setError(err instanceof Error ? err.message : "Unexpected error");

  useEffect(() => {
    setDetail(null);
    setSection("overview");
    getCampaign(token, id).then(setDetail).catch(fail);
  }, [token, id]);

  const run = async (action: () => Promise<Detail>) => {
    setBusy(true);
    setError(null);
    try {
      setDetail(await action());
      onChanged();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  if (!detail) {
    return <div className="page" aria-busy="true">{error ? <p className="error" role="alert">{error}</p> : <div className="skeleton-block tall" />}</div>;
  }

  const active = detail.status === "active";
  const criteria = detail.active_rubric?.criteria ?? detail.latest_upload?.criteria ?? null;
  const filename = detail.active_rubric?.source_filename ?? detail.latest_upload?.filename ?? null;
  const editable = detail.status === "draft" || detail.status === "rejected";

  const addNewAnalyst = (event: FormEvent) => {
    event.preventDefault();
    run(() => addAnalyst(token, id, analyst.username.trim(), analyst.password)).then(() => setAnalyst({ username: "", password: "" }));
  };

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteCampaign(token, id);
      onChanged();
      onBack();
    } catch (err) {
      fail(err);
      setBusy(false);
    }
  };

  const sections: { id: Section; label: string; hint?: string; show: boolean }[] = [
    { id: "overview", label: "Overview", show: true },
    { id: "import", label: "Data import", show: active },
    { id: "notifications", label: "Notifications", hint: detail.overview?.slack_connected ? "Slack on" : undefined, show: active },
    { id: "topics", label: "Contact topics", show: true },
    { id: "rubric", label: "Rubric", hint: detail.active_rubric ? `v${detail.active_rubric.version}` : undefined, show: true },
    { id: "analysts", label: "Analysts", hint: String(detail.analysts.length), show: true },
  ];

  return (
    <div className="page campaign-detail">
      <button type="button" className="back" onClick={onBack}>← Back to campaigns</button>
      <header className="profile-head">
        <div>
          <h2>{detail.name}</h2>
          <p className="meta">{detail.department ?? "No department"} · {detail.channels.map((c) => (c === "chat" ? "Chat" : "Ticket")).join(" + ")} · {detail.language === "en" ? "English" : "Spanish"}</p>
        </div>
        <StatusChip status={detail.status} />
      </header>
      {error && <p className="error banner" role="alert">{error}</p>}

      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Campaign sections">
          {sections.filter((s) => s.show).map((s) => (
            <button key={s.id} type="button" aria-current={section === s.id ? "page" : undefined} onClick={() => setSection(s.id)}>
              {s.label}
              {s.hint && <span className="nav-hint">{s.hint}</span>}
            </button>
          ))}
        </nav>

        <div className="settings-body" key={section}>
          {section === "overview" && (
            <>
              {detail.description && <p className="campaign-description">{detail.description}</p>}
              {detail.status === "rejected" && (
                <p className="notice" role="note">
                  <strong>Changes requested{detail.review.reviewed_by ? ` by ${detail.review.reviewed_by}` : ""}:</strong> {detail.review.review_note}
                </p>
              )}
              {detail.status === "pending_approval" && (
                <p className="notice" role="note">
                  Request sent{detail.review.requested_by ? ` by ${detail.review.requested_by}` : ""}
                  {detail.review.requested_at ? ` on ${formatDate(detail.review.requested_at)}` : ""}. Waiting for a manager's approval.
                </p>
              )}
              {role === "developer" && editable && (
                <div className="action-row">
                  <button type="button" className="primary" onClick={() => onContinueSetup(detail.id)}>Continue setup</button>
                </div>
              )}

              {role === "manager" && detail.status === "pending_approval" && (
                <section className="card approval" aria-label="Decision">
                  <h3>Your decision</h3>
                  <p className="meta">
                    Check the criteria in <button type="button" className="text-link" onClick={() => setSection("rubric")}>Rubric</button> first.
                    You cannot approve a request you sent yourself.
                  </p>
                  <label className="field">
                    Note for the developer (required to request changes)
                    <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
                  </label>
                  <div className="action-row">
                    <button type="button" className="primary" disabled={busy} onClick={() => run(() => approveCampaign(token, id))}>Approve campaign</button>
                    <button type="button" className="secondary" disabled={busy} onClick={() => run(() => rejectCampaign(token, id, note))}>Request changes</button>
                  </div>
                </section>
              )}

              {detail.overview && (
                <>
                  <div className="stat-row overview-stats">
                    <Stat value={detail.overview.interactions} label="Interactions" />
                    <Stat value={detail.overview.awaiting_decision} label="Awaiting a decision" />
                    <Stat value={detail.overview.reviewed} label="Reviewed by analysts" />
                    <Stat value={detail.analysts.length} label="Analysts" />
                  </div>
                  <section className="card" aria-label="Setup">
                    <h3>Setup</h3>
                    <ul className="checklist">
                      <Check ok={detail.active_rubric !== null} label="Rubric" onOpen={() => setSection("rubric")}>
                        {detail.active_rubric ? `Version ${detail.active_rubric.version} active · ${detail.active_rubric.source_filename ?? "company file"}` : "No active rubric"}
                      </Check>
                      <Check ok={detail.overview.last_import_at !== null} label="Data" onOpen={() => setSection("import")}>
                        {detail.overview.last_import_at
                          ? `Last import ${formatDate(detail.overview.last_import_at)} by ${detail.overview.last_import_by}`
                          : "No imports yet: only demo data"}
                      </Check>
                      <Check ok={detail.overview.report_recipients > 0} label="Daily email report" onOpen={() => setSection("notifications")}>
                        {detail.overview.report_recipients > 0
                          ? `${detail.overview.report_recipients} ${detail.overview.report_recipients === 1 ? "recipient" : "recipients"}`
                          : "No recipients yet"}
                      </Check>
                      <Check ok={detail.overview.slack_connected} label="Slack alerts" onOpen={() => setSection("notifications")}>
                        {detail.overview.slack_connected ? "Connected" : "Not connected"}
                      </Check>
                      <Check ok={detail.analysts.length > 0} label="Analysts" onOpen={() => setSection("analysts")}>
                        {detail.analysts.length > 0 ? `${detail.analysts.length} ${detail.analysts.length === 1 ? "account" : "accounts"}` : "No analyst accounts yet"}
                      </Check>
                    </ul>
                  </section>
                </>
              )}
              {active && detail.review.reviewed_by && (
                <p className="meta">Approved by {detail.review.reviewed_by}{detail.review.reviewed_at ? ` on ${formatDate(detail.review.reviewed_at)}` : ""}.</p>
              )}

              {role === "developer" && editable && (
                <section className="card danger-zone" aria-label="Delete draft">
                  <h3>Delete this draft</h3>
                  <p className="meta">It has never been active: deleting it removes the draft and its rubric uploads. This cannot be undone.</p>
                  {confirmDelete ? (
                    <div className="action-row">
                      <button type="button" className="danger" disabled={busy} onClick={remove}>{busy ? "Deleting…" : `Delete “${detail.name}”`}</button>
                      <button type="button" className="secondary" disabled={busy} onClick={() => setConfirmDelete(false)}>Cancel</button>
                    </div>
                  ) : (
                    <div className="action-row">
                      <button type="button" className="secondary danger-outline" onClick={() => setConfirmDelete(true)}>Delete draft…</button>
                    </div>
                  )}
                </section>
              )}
            </>
          )}

          {section === "import" && active && <ImportCard token={token} campaignId={detail.id} role={role} />}
          {section === "notifications" && active && (
            <>
              <ReportsCard token={token} campaignId={detail.id} />
              <SlackCard token={token} campaignId={detail.id} />
            </>
          )}
          {section === "topics" && <TopicsCard token={token} campaignId={detail.id} />}

          {section === "rubric" && (
            <section className="card" aria-label="Rubric">
              <h3>Rubric</h3>
              {criteria ? (
                <>
                  <p className="meta">
                    {filename} · {detail.active_rubric ? `version ${detail.active_rubric.version}, active` : "from the latest upload"}
                    {" · "}read as {(detail.active_rubric?.analysis_method ?? detail.latest_upload?.analysis_method) ?? "unknown"}
                  </p>
                  <CriteriaTable criteria={criteria} filename={filename} />
                  {!detail.active_rubric && detail.latest_upload?.warnings.map((w) => <p key={w} className="meta warn-line">⚠ {w}</p>)}
                </>
              ) : (
                <p className="status">No rubric has been analyzed for this campaign yet.</p>
              )}
            </section>
          )}

          {section === "analysts" && (
            <section className="card" aria-label="Analysts">
              <h3>Analysts ({detail.analysts.length})</h3>
              {detail.analysts.length === 0 ? (
                <p className="status">{active ? "No analyst accounts yet." : "Analyst accounts can be added once the campaign is active."}</p>
              ) : (
                <ul className="plain-list">
                  {detail.analysts.map((a) => (
                    <li key={a.username}><strong>{a.username}</strong> <span className="meta">· added {formatDate(a.created_at)}{a.is_active ? "" : " · disabled"}</span></li>
                  ))}
                </ul>
              )}
              {role === "developer" && active && (
                <form className="inline-form" onSubmit={addNewAnalyst}>
                  <label>Username<input value={analyst.username} onChange={(e) => setAnalyst({ ...analyst, username: e.target.value })} required minLength={3} autoComplete="off" /></label>
                  <label>Temporary password<input type="password" value={analyst.password} onChange={(e) => setAnalyst({ ...analyst, password: e.target.value })} required minLength={8} autoComplete="new-password" /></label>
                  <button type="submit" className="primary" disabled={busy}>Add analyst</button>
                </form>
              )}
              <p className="meta">Staff accounts can configure campaigns but never see customer conversations.</p>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div className="stat">
      <span className="stat-value">{value.toLocaleString("en-US")}</span>
      <span className="meta">{label}</span>
    </div>
  );
}

function Check({ ok, label, onOpen, children }: { ok: boolean; label: string; onOpen: () => void; children: ReactNode }) {
  return (
    <li className={ok ? "ok" : "todo"}>
      <span className="check-dot" aria-hidden="true">{ok ? "✓" : ""}</span>
      <span className="sr-only">{ok ? "Done:" : "To do:"}</span>
      <span className="check-label">{label}</span>
      <span className="meta">{children}</span>
      <button type="button" className="text-link" onClick={onOpen} aria-label={`Open ${label}`}>Open</button>
    </li>
  );
}

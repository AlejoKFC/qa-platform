import { FormEvent, useEffect, useState } from "react";
import { addAnalyst, approveCampaign, CampaignDetail as Detail, getCampaign, rejectCampaign, Role } from "./staffApi";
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

export default function CampaignDetail({ token, id, role, onBack, onContinueSetup, onChanged }: Props) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [analyst, setAnalyst] = useState({ username: "", password: "" });

  const fail = (err: unknown) => setError(err instanceof Error ? err.message : "Unexpected error");

  useEffect(() => {
    setDetail(null);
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

  const criteria = detail.active_rubric?.criteria ?? detail.latest_upload?.criteria ?? null;
  const filename = detail.active_rubric?.source_filename ?? detail.latest_upload?.filename ?? null;
  const editable = detail.status === "draft" || detail.status === "rejected";

  const addNewAnalyst = (event: FormEvent) => {
    event.preventDefault();
    run(() => addAnalyst(token, id, analyst.username.trim(), analyst.password)).then(() => setAnalyst({ username: "", password: "" }));
  };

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
      {detail.description && <p>{detail.description}</p>}
      {error && <p className="error banner" role="alert">{error}</p>}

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
      {detail.status === "active" && detail.review.reviewed_by && (
        <p className="meta">Approved by {detail.review.reviewed_by}{detail.review.reviewed_at ? ` on ${formatDate(detail.review.reviewed_at)}` : ""}.</p>
      )}

      {role === "developer" && editable && (
        <button type="button" className="primary" onClick={() => onContinueSetup(detail.id)}>Continue setup</button>
      )}

      {role === "manager" && detail.status === "pending_approval" && (
        <section className="card approval" aria-label="Decision">
          <h3>Your decision</h3>
          <p className="meta">Review the criteria below. You cannot approve a request you sent yourself.</p>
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

      {detail.status === "active" && <ImportCard token={token} campaignId={detail.id} role={role} />}
      {detail.status === "active" && <ReportsCard token={token} campaignId={detail.id} />}
      {detail.status === "active" && <SlackCard token={token} campaignId={detail.id} />}
      <TopicsCard token={token} campaignId={detail.id} />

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

      <section className="card" aria-label="Analysts">
        <h3>Analysts ({detail.analysts.length})</h3>
        {detail.analysts.length === 0 ? (
          <p className="status">{detail.status === "active" ? "No analyst accounts yet." : "Analyst accounts can be added once the campaign is active."}</p>
        ) : (
          <ul className="plain-list">
            {detail.analysts.map((a) => (
              <li key={a.username}><strong>{a.username}</strong> <span className="meta">· added {formatDate(a.created_at)}{a.is_active ? "" : " · disabled"}</span></li>
            ))}
          </ul>
        )}
        {role === "developer" && detail.status === "active" && (
          <form className="inline-form" onSubmit={addNewAnalyst}>
            <label>Username<input value={analyst.username} onChange={(e) => setAnalyst({ ...analyst, username: e.target.value })} required minLength={3} autoComplete="off" /></label>
            <label>Temporary password<input type="password" value={analyst.password} onChange={(e) => setAnalyst({ ...analyst, password: e.target.value })} required minLength={8} autoComplete="new-password" /></label>
            <button type="submit" className="primary" disabled={busy}>Add analyst</button>
          </form>
        )}
        <p className="meta">Staff accounts can configure campaigns but never see customer conversations.</p>
      </section>
    </div>
  );
}

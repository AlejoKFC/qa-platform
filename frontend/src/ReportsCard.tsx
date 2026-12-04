import { FormEvent, useEffect, useState } from "react";
import { getReportSettings, previewReport, ReportPreview, ReportSettings, saveRecipients, sendReport } from "./staffApi";
import { formatDate } from "./hooks";

type Props = { token: string; campaignId: number };

const formatDay = (isoDate: string) =>
  new Date(`${isoDate}T12:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });

/** Daily email report: recipients, preview and manual send. Only shown for active campaigns. */
export default function ReportsCard({ token, campaignId }: Props) {
  const [settings, setSettings] = useState<ReportSettings | null>(null);
  const [newEmail, setNewEmail] = useState("");
  const [day, setDay] = useState("");
  const [preview, setPreview] = useState<ReportPreview | null>(null);
  const [busy, setBusy] = useState<"save" | "preview" | "send" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = () =>
    getReportSettings(token, campaignId)
      .then((data) => {
        setSettings(data);
        setDay((current) => current || data.default_date);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load the report settings"));

  useEffect(() => {
    load();
  }, [token, campaignId]);

  const act = async (kind: "save" | "preview" | "send", action: () => Promise<void>) => {
    setBusy(kind);
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(null);
    }
  };

  if (!settings) {
    return (
      <section className="card" aria-label="Daily email report">
        <h3>Daily email report</h3>
        {error ? <p className="error" role="alert">{error}</p> : <div className="skeleton-line w60" />}
      </section>
    );
  }

  const updateRecipients = (next: string[]) =>
    act("save", async () => {
      const saved = await saveRecipients(token, campaignId, next);
      setSettings({ ...settings, recipients: saved });
      await load(); // refresh who changed it and when
      setNewEmail("");
    });

  const addRecipient = (event: FormEvent) => {
    event.preventDefault();
    if (newEmail.trim()) updateRecipients([...settings.recipients, newEmail.trim()]);
  };

  const showPreview = () =>
    act("preview", async () => {
      setPreview(await previewReport(token, campaignId, day));
    });

  const sendNow = () =>
    act("send", async () => {
      const run = await sendReport(token, campaignId, day);
      if (run.status === "sent") setMessage(`Report for ${formatDay(run.report_date)} sent to ${run.recipients.length} recipient(s).`);
      else setError(run.error ?? "The report could not be sent");
      await load();
    });

  return (
    <section className="card reports-card" aria-label="Daily email report">
      <div className="card-head">
        <div>
          <h3>Daily email report</h3>
          <p className="meta">
            Sent every day at {settings.send_time} ({settings.timezone}) with the previous day's results: coverage, average score,
            alerts, cases that need attention and agents to coach. It contains no conversation text.
          </p>
        </div>
      </div>

      {!settings.email_configured && (
        <p className="notice" role="note">Email delivery is not configured on the server (SMTP_HOST). You can still preview the report.</p>
      )}

      <h4 className="mini-title">Recipients</h4>
      <p className="meta">
        {settings.allowed_domains.length > 0
          ? `Only addresses from ${settings.allowed_domains.map((d) => `@${d}`).join(", ")} are accepted.`
          : "Any email domain is accepted (set REPORT_ALLOWED_DOMAINS to restrict it)."}
        {settings.recipients_changed_by &&
          ` Last changed by ${settings.recipients_changed_by}${
            settings.recipients_changed_at ? ` on ${formatDate(settings.recipients_changed_at)}` : ""
          }.`}
      </p>
      <div className="chip-row recipients">
        {settings.recipients.length === 0 && <span className="meta">No recipients yet: the report is not sent until you add one.</span>}
        {settings.recipients.map((email) => (
          <span className="chip" key={email}>
            {email}
            <button
              type="button"
              aria-label={`Remove ${email}`}
              disabled={busy !== null}
              onClick={() => updateRecipients(settings.recipients.filter((r) => r !== email))}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <form className="inline-form" onSubmit={addRecipient}>
        <label>
          Add recipient
          <input type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} placeholder="qa.lead@company.com" autoComplete="off" />
        </label>
        <button type="submit" className="secondary" disabled={busy !== null || !newEmail.trim()}>
          {busy === "save" ? "Saving…" : "Add"}
        </button>
      </form>

      <h4 className="mini-title">Send or preview a day</h4>
      <div className="inline-form">
        <label>
          Report day
          <input type="date" value={day} max={settings.default_date} onChange={(e) => setDay(e.target.value)} />
        </label>
        <button type="button" className="secondary" disabled={busy !== null || !day} onClick={showPreview}>
          {busy === "preview" ? "Loading…" : "Preview"}
        </button>
        <button
          type="button"
          className="primary"
          disabled={busy !== null || !day || settings.recipients.length === 0 || !settings.email_configured}
          onClick={sendNow}
        >
          {busy === "send" ? "Sending…" : "Send now"}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {message && <p className="success" role="status">{message}</p>}

      {preview && (
        <figure className="email-preview">
          <figcaption>
            <span className="meta">Subject</span> {preview.subject}
            <button type="button" className="text-link" onClick={() => setPreview(null)}>Close preview</button>
          </figcaption>
          {/* sandbox: the email HTML runs with no scripts and no access to this page */}
          <iframe title="Email preview" sandbox="" srcDoc={preview.html} />
        </figure>
      )}

      <h4 className="mini-title">Recent sends</h4>
      {settings.runs.length === 0 ? (
        <p className="status">Nothing sent yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="criteria-table runs-table">
            <thead>
              <tr><th>Report day</th><th>How</th><th>Result</th><th className="num">Recipients</th><th>When</th></tr>
            </thead>
            <tbody>
              {settings.runs.map((run) => (
                <tr key={run.id}>
                  <td>{formatDay(run.report_date)}</td>
                  <td>{run.trigger === "scheduled" ? "Automatic" : "Manual"}</td>
                  <td>
                    <span className={`state ${run.status === "sent" ? "approved" : "failed"}`}>{run.status === "sent" ? "Sent" : "Failed"}</span>
                    {run.error && <div className="meta">{run.error}</div>}
                  </td>
                  <td className="num">{run.recipients.length}</td>
                  <td className="meta">{formatDate(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

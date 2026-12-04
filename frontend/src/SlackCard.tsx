import { FormEvent, useEffect, useState } from "react";
import { formatDate } from "./hooks";
import { connectSlack, disconnectSlack, getSlack, SlackStatus, testSlack } from "./staffApi";

type Props = { token: string; campaignId: number };

/** Immediate Slack alerts for high-severity cases. The webhook is a secret: it is never shown back. */
export default function SlackCard({ token, campaignId }: Props) {
  const [status, setStatus] = useState<SlackStatus | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<"connect" | "test" | "disconnect" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    getSlack(token, campaignId)
      .then(setStatus)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load Slack settings"));
  }, [token, campaignId]);

  const act = async (kind: "connect" | "test" | "disconnect", action: () => Promise<void>) => {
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

  const connect = (event: FormEvent) => {
    event.preventDefault();
    act("connect", async () => {
      setStatus(await connectSlack(token, campaignId, url.trim()));
      setUrl("");
      setMessage("Connected. Use “Send test message” to check the channel.");
    });
  };

  return (
    <section className="card" aria-label="Slack alerts">
      <h3>Slack alerts</h3>
      <p className="meta">
        Posts new high-severity cases to a Slack channel within a minute of the analysis, grouped in one message. It only shares
        the case reference, agent, score and alert type: never conversation text.
      </p>
      {status === null ? (
        error ? <p className="error" role="alert">{error}</p> : <div className="skeleton-line w60" />
      ) : status.configured ? (
        <>
          <p>
            <span className="state approved">Connected</span> <span className="meta">webhook {status.hint}</span>
          </p>
          <p className="meta">
            {status.last_sent_at ? `Last alert sent ${formatDate(status.last_sent_at)}.` : "No alerts sent yet."}
          </p>
          {status.last_error && <p className="error">Last attempt failed: {status.last_error}</p>}
          <div className="action-row">
            <button
              type="button"
              className="secondary"
              disabled={busy !== null}
              onClick={() => act("test", async () => {
                await testSlack(token, campaignId);
                setMessage("Test message sent. Check the Slack channel.");
              })}
            >
              {busy === "test" ? "Sending…" : "Send test message"}
            </button>
            <button
              type="button"
              className="text-link"
              disabled={busy !== null}
              onClick={() => act("disconnect", async () => {
                await disconnectSlack(token, campaignId);
                setStatus({ configured: false, hint: null, connected_at: null, last_sent_at: null, last_error: null });
              })}
            >
              Disconnect
            </button>
          </div>
        </>
      ) : (
        <form className="inline-form" onSubmit={connect}>
          <label>
            Incoming Webhook URL
            <input
              type="password"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://hooks.slack.com/services/…"
              autoComplete="off"
            />
          </label>
          <button type="submit" className="primary" disabled={busy !== null || !url.trim()}>
            {busy === "connect" ? "Connecting…" : "Connect"}
          </button>
        </form>
      )}
      {error && status !== null && <p className="error" role="alert">{error}</p>}
      {message && <p className="success" role="status">{message}</p>}
    </section>
  );
}

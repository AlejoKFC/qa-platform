import { useEffect, useState } from "react";
import { useSecondsLeft } from "./session";

const WARN_SECONDS = 5 * 60;

type Props = {
  token: string;
  /** Asks the server for a new token (keeps the original sign-in time). */
  renew: (token: string) => Promise<{ access_token: string }>;
  onRenewed: (token: string) => void;
  onExpired: () => void;
  /** Analysts: their unsaved corrections survive an expired session as a draft. */
  keepsDrafts?: boolean;
};

/** Warns 5 minutes before the session ends and lets the person extend it without losing work. */
export default function SessionBanner({ token, renew, onRenewed, onExpired, keepsDrafts = false }: Props) {
  const left = useSecondsLeft(token);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (left !== null && left <= 0) onExpired();
  }, [left]);

  if (left === null || left > WARN_SECONDS) return null;
  const minutes = Math.max(1, Math.ceil(left / 60));

  const stay = async () => {
    setBusy(true);
    setError(null);
    try {
      onRenewed((await renew(token)).access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not extend the session");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="session-banner" role="alert">
      <span>
        Your session ends in {minutes} {minutes === 1 ? "minute" : "minutes"}.
        {keepsDrafts && " Unsaved corrections are kept as a draft."}
      </span>
      <button type="button" className="primary" disabled={busy} onClick={stay}>
        {busy ? "Extending…" : "Stay signed in"}
      </button>
      {error && <span className="error">{error}</span>}
    </div>
  );
}

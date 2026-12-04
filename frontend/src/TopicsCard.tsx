import { useEffect, useState } from "react";
import { getCampaignTopics, saveCampaignTopics } from "./staffApi";

type Props = { token: string; campaignId: number };

/** The campaign's closed list of contact reasons, one per line. "Other" is always added. */
export default function TopicsCard({ token, campaignId }: Props) {
  const [text, setText] = useState<string | null>(null);
  const [custom, setCustom] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getCampaignTopics(token, campaignId)
      .then((data) => {
        setText(data.topics.filter((t) => t !== "Other").join("\n"));
        setCustom(data.custom);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load the topics"));
  }, [token, campaignId]);

  const save = async () => {
    if (text === null) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const data = await saveCampaignTopics(token, campaignId, text.split("\n"));
      setText(data.topics.filter((t) => t !== "Other").join("\n"));
      setCustom(true);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the topics");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-label="Contact topics">
      <h3>Contact topics</h3>
      <p className="meta">
        The AI files every interaction under one of these reasons ("Other" is always added), so the Home page can show
        what customers contact about. {custom ? "This campaign uses its own list." : "This campaign uses the default list."} Changes
        apply to new analyses.
      </p>
      {text === null ? (
        error ? <p className="error" role="alert">{error}</p> : <div className="skeleton-line w60" />
      ) : (
        <>
          <label className="field wide">
            One topic per line
            <textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <div className="action-row">
            <button type="button" className="secondary" disabled={busy} onClick={save}>
              {busy ? "Saving…" : "Save topics"}
            </button>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          {saved && <p className="success" role="status">Topics saved.</p>}
        </>
      )}
    </section>
  );
}

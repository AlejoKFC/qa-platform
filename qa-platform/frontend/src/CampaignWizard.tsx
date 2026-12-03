import { ChangeEvent, CSSProperties, FormEvent, useEffect, useState } from "react";
import {
  Basics,
  CampaignDetail,
  createCampaign,
  getCampaign,
  retryRubric,
  submitCampaign,
  updateCampaign,
  Upload,
  uploadRubric,
} from "./staffApi";
import { CriteriaTable } from "./StaffCommon";

type Props = { token: string; campaignId: number | null; onExit: () => void };
type Step = 1 | 2 | 3 | 4;

const STEPS = ["Basics", "Rubric", "Review and send"];
// Curated accent colors: the brand palette first, then distinct hues that stay readable on white.
const PRESET_COLORS = ["#419ebd", "#063f5c", "#f7ad1a", "#2a9d8f", "#6c63d9", "#e76f51", "#3d8b5f", "#5b6f7c"];
const DEFAULT_COLOR = PRESET_COLORS[0];
const EMPTY: Basics = { name: "", department: "", description: "", channels: ["chat"], language: "en", primary_color: DEFAULT_COLOR };
const ACCEPT = ".csv,.xlsx,.json,.txt,.md,.docx,.pdf";

export default function CampaignWizard({ token, campaignId, onExit }: Props) {
  const [step, setStep] = useState<Step>(1);
  const [id, setId] = useState<number | null>(campaignId);
  const [basics, setBasics] = useState<Basics>(EMPTY);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(campaignId === null);

  const fail = (err: unknown) => setError(err instanceof Error ? err.message : "Unexpected error");

  // Drafts live on the server, so a developer can leave and resume later.
  useEffect(() => {
    if (campaignId === null) return;
    getCampaign(token, campaignId)
      .then((d: CampaignDetail) => {
        setBasics({
          name: d.name, department: d.department ?? "", description: d.description ?? "",
          channels: d.channels, language: d.language === "es" ? "es" : "en", primary_color: d.primary_color,
        });
        setUpload(d.latest_upload);
        setStep(d.status === "pending_approval" ? 4 : d.latest_upload?.analysis_status === "succeeded" ? 3 : d.latest_upload ? 2 : 2);
        setLoaded(true);
      })
      .catch(fail);
  }, [campaignId, token]);

  const saveBasics = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const saved = id === null ? await createCampaign(token, basics) : await updateCampaign(token, id, basics);
      setId(saved.id);
      setStep(2);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const analyze = async () => {
    if (id === null || !file) return;
    setBusy(true);
    setError(null);
    try {
      setUpload(await uploadRubric(token, id, file));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const retry = async () => {
    if (id === null) return;
    setBusy(true);
    setError(null);
    try {
      setUpload(await retryRubric(token, id));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    if (id === null) return;
    setBusy(true);
    setError(null);
    try {
      await submitCampaign(token, id);
      setStep(4);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const toggleChannel = (channel: string) =>
    setBasics((b) => ({ ...b, channels: b.channels.includes(channel) ? b.channels.filter((c) => c !== channel) : [...b.channels, channel] }));
  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    setFile(e.target.files?.[0] ?? null);
    setUpload((u) => (u && u.analysis_status === "failed" ? u : u));
  };

  if (!loaded) return <div className="page" aria-busy="true"><div className="skeleton-block tall" /></div>;
  const succeeded = upload?.analysis_status === "succeeded";

  return (
    <div className="page wizard">
      <button type="button" className="back" onClick={onExit}>← Back to campaigns</button>
      <h2 className="page-title">{id === null ? "New campaign" : basics.name || "Campaign setup"}</h2>

      <ol className="stepper" aria-label="Setup progress">
        {STEPS.map((label, index) => {
          const number = (index + 1) as Step;
          const state = step === 4 || number < step ? "done" : number === step ? "now" : "todo";
          const reachable = step !== 4 && id !== null && number < step;
          return (
            <li key={label} className={state}>
              <button type="button" disabled={!reachable} onClick={() => setStep(number)}>
                <span className="step-dot">{state === "done" ? "✓" : number}</span>
                <span>{label}</span>
              </button>
            </li>
          );
        })}
      </ol>

      {error && <p className="error banner" role="alert">{error}</p>}

      {step === 1 && (
        <form key="s1" className="card step-card" onSubmit={saveBasics}>
          <h3>Campaign basics</h3>
          <div className="form-grid">
            <label className="field">Campaign name<input value={basics.name} onChange={(e) => setBasics({ ...basics, name: e.target.value })} required minLength={3} maxLength={120} placeholder="e.g. Retail Support" /></label>
            <label className="field">Department<input value={basics.department} onChange={(e) => setBasics({ ...basics, department: e.target.value })} required minLength={2} maxLength={120} placeholder="e.g. Customer Support" /></label>
            <label className="field wide">Description (optional)<textarea rows={2} value={basics.description} onChange={(e) => setBasics({ ...basics, description: e.target.value })} maxLength={1000} /></label>
            <fieldset className="field">
              <legend>Channels</legend>
              {(["chat", "ticket"] as const).map((c) => (
                <label key={c} className="check"><input type="checkbox" checked={basics.channels.includes(c)} onChange={() => toggleChannel(c)} /> {c === "chat" ? "Chat" : "Tickets (email)"}</label>
              ))}
            </fieldset>
            <label className="field">Conversation language
              <select value={basics.language} onChange={(e) => setBasics({ ...basics, language: e.target.value as "en" | "es" })}>
                <option value="en">English</option><option value="es">Spanish</option>
              </select>
            </label>
            <ColorPicker value={basics.primary_color ?? DEFAULT_COLOR} onChange={(color) => setBasics({ ...basics, primary_color: color })} />
          </div>
          <div className="action-row">
            <button type="submit" className="primary" disabled={busy || basics.channels.length === 0}>{busy ? "Saving…" : "Save and continue"}</button>
          </div>
        </form>
      )}

      {step === 2 && (
        <section key="s2" className="card step-card">
          <h3>Upload the company rubric</h3>
          <p className="meta">
            Accepted: CSV, XLSX, JSON, TXT, MD, DOCX or PDF (max 2 MB). A table with Criterion, Description, Weight and Critical
            columns works best. The rubric becomes the criteria the AI scores against on every conversation; the AI model itself
            is not retrained, and an analyst reviews every result.
          </p>
          <label className={file ? "dropzone has-file" : "dropzone"}>
            <input type="file" accept={ACCEPT} onChange={pick} />
            <span className="drop-icon" aria-hidden="true">{file ? <CheckIcon /> : <UploadIcon />}</span>
            <strong>{file ? file.name : "Choose a rubric file"}</strong>
            <span className="meta">{file ? `${(file.size / 1024).toFixed(1)} KB` : "or drop it here"}</span>
          </label>
          <div className="action-row">
            <button type="button" className="primary" disabled={busy || !file} onClick={analyze}>{busy ? "Analyzing…" : "Analyze rubric"}</button>
            <button type="button" className="secondary" onClick={() => setStep(1)}>Back</button>
          </div>

          {busy && <p className="analyzing" role="status"><span className="spinner" aria-hidden="true" /> Analyzing the rubric…</p>}

          {!busy && upload?.analysis_status === "failed" && (
            <div className="result fail" role="alert">
              <h4>We couldn't analyze this file</h4>
              <p>{upload.analysis_error}</p>
              {upload.analysis_hints.length > 0 && <ul>{upload.analysis_hints.map((h) => <li key={h}>{h}</li>)}</ul>}
              <p className="meta">Check the file{file ? "" : ` (${upload.filename})`} and choose another one, or retry the analysis.</p>
              <div className="action-row">
                <button type="button" className="secondary" onClick={retry}>Retry analysis</button>
              </div>
            </div>
          )}

          {!busy && succeeded && upload && (
            <div className="result ok" role="status">
              <h4>Rubric analyzed: {upload.criteria?.length} criteria found</h4>
              <p className="meta">{upload.filename} · read as {upload.analysis_method}</p>
              <div className="action-row">
                <button type="button" className="primary" onClick={() => setStep(3)}>Review criteria →</button>
              </div>
            </div>
          )}
        </section>
      )}

      {step === 3 && upload && upload.criteria && (
        <section key="s3" className="card step-card">
          <h3>Review the extracted criteria</h3>
          <p className="meta">Check that the weights, critical flags and citations match the company rubric before sending the request.</p>
          {upload.warnings.length > 0 && (
            <ul className="warn-list" aria-label="Warnings">{upload.warnings.map((w) => <li key={w}>⚠ {w}</li>)}</ul>
          )}
          <CriteriaTable criteria={upload.criteria} filename={upload.filename} />
          <div className="action-row">
            <button type="button" className="primary" disabled={busy} onClick={send}>{busy ? "Sending…" : "Send approval request"}</button>
            <button type="button" className="secondary" onClick={() => setStep(2)}>Use a different file</button>
          </div>
          <p className="meta">The campaign stays pending until a manager approves it. Analyst accounts can be added after approval.</p>
        </section>
      )}

      {step === 4 && (
        <section key="s4" className="card step-card sent">
          <div className="sent-icon" aria-hidden="true">✓</div>
          <h3>Request sent</h3>
          <p>“{basics.name}” is now <strong>pending approval</strong>. A manager will review the criteria and approve it or ask for changes.</p>
          <div className="action-row"><button type="button" className="primary" onClick={onExit}>Back to campaigns</button></div>
        </section>
      )}
    </div>
  );
}

function ColorPicker({ value, onChange }: { value: string; onChange: (color: string) => void }) {
  const current = value.toLowerCase();
  const isPreset = PRESET_COLORS.includes(current);
  return (
    <fieldset className="field wide">
      <legend>Accent color</legend>
      <div className="swatches" role="radiogroup" aria-label="Accent color">
        {PRESET_COLORS.map((color) => (
          <button
            key={color}
            type="button"
            role="radio"
            aria-checked={current === color}
            aria-label={color}
            title={color}
            className="swatch"
            style={{ "--sw": color } as CSSProperties}
            onClick={() => onChange(color)}
          />
        ))}
        <label
          className="swatch custom"
          role="radio"
          aria-checked={!isPreset}
          title="Custom color"
          style={{ "--sw": current } as CSSProperties}
        >
          <span aria-hidden="true">+</span>
          <input type="color" aria-label="Custom color" value={current} onChange={(e) => onChange(e.target.value.toLowerCase())} />
        </label>
        <span className="swatch-value">{current.toUpperCase()}</span>
      </div>
    </fieldset>
  );
}

function UploadIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 16V4" />
      <path d="m6 10 6-6 6 6" />
      <path d="M4 20h16" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
  );
}

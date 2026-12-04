import { ChangeEvent, useEffect, useState } from "react";
import { formatDate } from "./hooks";
import { CheckIcon, UploadIcon } from "./StaffCommon";
import { importInteractions, ImportBatch, ImportResult, listImports, Role } from "./staffApi";

type Props = { token: string; campaignId: number; role: Role };

const TEMPLATE =
  "external_id,channel,agent_name,agent_id,occurred_at,transcript\r\n" +
  'ZD-1001,chat,Jane Example,zd-agent-1,2026-12-03T14:05:00-05:00,"Customer: Hi, where is my order?\nAgent: Hi! Can you confirm the email on the account?"\r\n';

const LABELS: Record<string, [string, string]> = {
  EMAIL: ["email", "emails"],
  PHONE: ["phone number", "phone numbers"],
  CARD: ["card number", "card numbers"],
  SSN: ["SSN", "SSNs"],
  SECRET: ["PIN or code", "PINs or codes"],
  NUMBER: ["other long number", "other long numbers"],
};

function describeRedactions(counts: Record<string, number>): string {
  const known = Object.keys(LABELS);
  const parts = Object.entries(counts)
    .filter(([, count]) => count > 0)
    .sort(([a], [b]) => known.indexOf(a) - known.indexOf(b)) // always the same order
    .map(([label, count]) => {
      const [one, many] = LABELS[label] ?? [label.toLowerCase(), label.toLowerCase()];
      return `${count} ${count === 1 ? one : many}`;
    });
  return parts.length ? parts.join(", ") : "none found";
}

function downloadTemplate() {
  const url = URL.createObjectURL(new Blob([TEMPLATE], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "interactions_template.csv";
  link.click();
  URL.revokeObjectURL(url);
}

/** Loads chats and tickets from a CSV export. Check first (nothing is saved), then import. */
export default function ImportCard({ token, campaignId, role }: Props) {
  const [batches, setBatches] = useState<ImportBatch[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canImport = role === "developer";

  const load = () =>
    listImports(token, campaignId)
      .then(setBatches)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load the imports"));

  useEffect(() => {
    load();
  }, [token, campaignId]);

  const pick = (event: ChangeEvent<HTMLInputElement>) => {
    setFile(event.target.files?.[0] ?? null);
    setResult(null); // a result always belongs to the file it was computed for
    setError(null);
  };

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(dryRun ? "check" : "import");
    setError(null);
    try {
      setResult(await importInteractions(token, campaignId, file, dryRun));
      if (!dryRun) await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(null);
    }
  };

  const readyToImport = result?.dry_run === true && result.imported > 0;

  return (
    <section className="card import-card" aria-label="Import interactions">
      <div className="card-head">
        <div>
          <h3>Import interactions</h3>
          <p className="meta">
            Load chats and tickets from a CSV export. Customer emails, phone numbers, card numbers and other long numbers are
            removed before anything is saved, and cases already loaded are skipped. The AI analyzes new cases in the next
            nightly run.
          </p>
        </div>
      </div>

      {canImport ? (
        <>
          <p className="meta">
            Columns: <code>external_id</code>, <code>channel</code>, <code>agent_name</code>, <code>agent_id</code> (optional),{" "}
            <code>occurred_at</code>, <code>transcript</code> (one <code>Agent:</code> / <code>Customer:</code> line per turn).{" "}
            <button type="button" className="text-link" onClick={downloadTemplate}>Download a template</button>
          </p>
          <label className={file ? "dropzone has-file" : "dropzone"}>
            <input type="file" accept=".csv,text/csv" onChange={pick} />
            <span className="drop-icon" aria-hidden="true">{file ? <CheckIcon /> : <UploadIcon />}</span>
            <strong>{file ? file.name : "Choose a CSV file"}</strong>
            <span className="meta">{file ? `${(file.size / 1024).toFixed(1)} KB` : "UTF-8, up to 5 MB and 5,000 rows"}</span>
          </label>
          <div className="action-row">
            <button type="button" className="secondary" disabled={!file || busy !== null} onClick={() => run(true)}>
              {busy === "check" ? "Checking…" : "Check file"}
            </button>
            <button type="button" className="primary" disabled={!readyToImport || busy !== null} onClick={() => run(false)}>
              {busy === "import"
                ? "Importing…"
                : readyToImport
                  ? `Import ${result.imported} ${result.imported === 1 ? "interaction" : "interactions"}`
                  : "Import"}
            </button>
          </div>
        </>
      ) : (
        <p className="meta">Only developers can import interactions.</p>
      )}

      {error && <p className="error" role="alert">{error}</p>}
      {result && <ImportSummary result={result} />}

      <h4 className="mini-title">Recent imports</h4>
      {batches === null ? (
        <div className="skeleton-line w60" />
      ) : batches.length === 0 ? (
        <p className="status">No imports yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="criteria-table runs-table">
            <thead>
              <tr>
                <th>When</th><th>File</th><th>By</th><th className="num">Imported</th><th className="num">Already loaded</th><th className="num">Errors</th>
              </tr>
            </thead>
            <tbody>
              {batches.map((batch) => (
                <tr key={batch.id}>
                  <td className="meta">{formatDate(batch.created_at)}</td>
                  <td>{batch.filename ?? "—"}</td>
                  <td>{batch.created_by}</td>
                  <td className="num">{batch.imported}</td>
                  <td className="num">{batch.skipped_existing}</td>
                  <td className="num">{batch.errors}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ImportSummary({ result }: { result: ImportResult }) {
  const hidden = result.errors - result.error_messages.length;
  return (
    <div className={`import-summary ${result.dry_run ? "" : "done"}`} role="status">
      <p>
        <strong>{result.dry_run ? "File checked — nothing saved yet." : "Import finished."}</strong>{" "}
        {result.rows} {result.rows === 1 ? "row" : "rows"} read.
      </p>
      <dl className="import-stats">
        <div><dt>{result.dry_run ? "Ready to import" : "Imported"}</dt><dd>{result.imported}</dd></div>
        <div><dt>Already loaded</dt><dd>{result.skipped_existing}</dd></div>
        <div className={result.errors ? "bad" : ""}><dt>With errors</dt><dd>{result.errors}</dd></div>
        <div><dt>New agents</dt><dd>{result.new_agents.length}</dd></div>
      </dl>
      {result.new_agents.length > 0 && <p className="meta">New agents: {result.new_agents.join(", ")}</p>}
      <p className="meta">Personal data removed before saving: {describeRedactions(result.redactions)}.</p>
      {result.error_messages.length > 0 && (
        <>
          <p className="meta">Rows with errors are skipped. Fix them in the file and import it again: loaded rows are not duplicated.</p>
          <ul className="error-list">
            {result.error_messages.map((message) => <li key={message}>{message}</li>)}
          </ul>
          {hidden > 0 && <p className="meta">…and {hidden} more.</p>}
        </>
      )}
    </div>
  );
}

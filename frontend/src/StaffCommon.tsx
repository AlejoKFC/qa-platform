import { CampaignStatus, RubricCriterion } from "./staffApi";

export const STATUS_TEXT: Record<CampaignStatus, string> = {
  active: "Active",
  pending_approval: "Pending approval",
  draft: "Draft",
  rejected: "Changes requested",
};

export function StatusChip({ status }: { status: CampaignStatus }) {
  return <span className={`status-chip ${status}`}>{STATUS_TEXT[status]}</span>;
}

export function CriteriaTable({ criteria, filename }: { criteria: RubricCriterion[]; filename: string | null }) {
  const total = criteria.reduce((sum, c) => sum + c.weight, 0);
  return (
    <div className="table-wrap">
      <table className="criteria-table">
        <thead>
          <tr>
            <th>Criterion</th>
            <th className="num">Weight</th>
            <th>Critical</th>
            <th>Citation from the company rubric</th>
          </tr>
        </thead>
        <tbody>
          {criteria.map((c, index) => (
            <tr key={c.id} style={{ "--i": index } as React.CSSProperties}>
              <td>
                <strong>{c.name || c.id}</strong>
                <div className="meta">{c.description}</div>
              </td>
              <td className="num">{c.weight}</td>
              <td>{c.critical ? <span className="crit-flag">Critical</span> : "—"}</td>
              <td>
                {c.source ? (
                  <>
                    <blockquote className="mini-quote">{c.source}</blockquote>
                    <span className="meta">{filename ?? "Uploaded file"}{c.source_ref ? ` · ${c.source_ref}` : ""}</span>
                  </>
                ) : (
                  <span className="meta">No citation available</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td>Total weight</td>
            <td className="num">{Number.isInteger(total) ? total : total.toFixed(1)}</td>
            <td colSpan={2} />
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

export function UploadIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 16V4" />
      <path d="m6 10 6-6 6 6" />
      <path d="M4 20h16" />
    </svg>
  );
}

export function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
  );
}
